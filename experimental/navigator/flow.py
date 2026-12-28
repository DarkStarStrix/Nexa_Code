"""Python navigation leads. A spelling match never establishes dispatch."""

import ast
import re
from collections import Counter, defaultdict
from functools import cached_property
from itertools import chain

from nexa_code.evidence import result_size
from nexa_code.pairing import local_nodes
from nexa_code.retrieval import is_test_path

from . import global_search
from .partners import discover_partners
from .outcomes import outcomes
from .references import calls
from .related import imports
from .search import QUESTION_FILLER, Location, words


class _Candidates:
    def __init__(self, session):
        self.session = session
        self.catalog = session.catalog
        self.prefix = session.scope + "/" if session.scope else ""

    @cached_property
    def methods(self):
        # Only pay for cross-file lookup on an unresolved receiver. Never use
        # a name's frequency outside this scope as a signal inside the scope.
        methods = defaultdict(list)
        for i, loc in enumerate(self.catalog.nodes):
            if i % 1024 == 0:
                self.session.check_time()
            if (
                loc.path.startswith(self.prefix)
                and loc.path.endswith(".py")
                and loc.name.count(".") == 1
                and not is_test_path(loc.path)
            ):
                methods[loc.name.rsplit(".", 1)[1]].append(loc)
        return methods

    def neighbors(self, origin):
        src = self.session._read(origin)
        if not src.tree:
            return
        local = self.catalog.by_path.get(origin.path, ())
        yield from self.callers(src, origin, local)
        yield from self.callees(src, origin)

    def callers(self, src, origin, local):
        leaf = origin.name.rsplit(".", 1)[-1]
        functions = defaultdict(list)
        for target in local:
            functions[target.name].append(target)
        # The caller may enforce the guard outside the selected function.
        visited = set()
        whole = Location(origin.path, origin.blob, "", 1, len(src.lines))
        for node in calls(src, whole):
            if not isinstance(node.func, ast.Name) or node.func.id != leaf:
                continue
            self.session.check_time()
            owner = min(
                (x for x in local if x.start <= node.lineno <= x.end),
                key=lambda x: x.end - x.start,
                default=None,
            )
            if owner is None or owner == origin or owner in visited:
                continue
            visited.add(owner)
            yield 0, owner, "caller", node.lineno, ""
            for other in calls(src, owner):
                if isinstance(other.func, ast.Name):
                    for candidate in functions.get(other.func.id, ()):
                        tier = 0 if other.lineno == node.lineno else 2
                        yield tier, candidate, "sibling", other.lineno, owner.name

    def callees(self, src, origin):
        paths = {
            path
            for module, _ in imports(src, origin)
            for path in self.catalog.modules.get(module, ())
            if path.startswith(self.prefix)
        }
        named = defaultdict(list)
        for path in sorted(paths | {origin.path}):
            for loc in self.catalog.by_path.get(path, ()):
                named[loc.name.rsplit(".", 1)[-1]].append(loc)
        imported = {
            a.name
            for stmt in src.tree.body
            if isinstance(stmt, ast.ImportFrom)
            for a in stmt.names
        }
        direct = calls(src, origin)
        uses = Counter(
            (c.func.value.id, c.func.attr)
            for c in direct
            if isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Name)
        )
        for node in direct:
            self.session.check_time()
            func = node.func
            if not isinstance(func, (ast.Name, ast.Attribute)):
                continue
            name = func.id if isinstance(func, ast.Name) else func.attr
            for target in named.get(name, ()):
                if target.path == origin.path:
                    yield 2, target, "local", node.lineno, ""
                else:
                    # A call through the module's own name is a stronger lead
                    # than finding an identically named method in an import.
                    module = target.path.rsplit("/", 1)[-1].removesuffix(".py")
                    qualified = (
                        isinstance(func, ast.Attribute)
                        and isinstance(func.value, ast.Name)
                        and func.value.id == module
                    )
                    tier = 1
                    if qualified:
                        tier = -1 if uses[module, name] > 1 else 0
                    yield tier, target, "import", node.lineno, ""
            if (
                not imported
                or name in named
                or not isinstance(func, ast.Attribute)
                or not isinstance(func.value, ast.Name)
            ):
                continue
            # Narrow a dynamic method hint using the receiver spelling. Never
            # pick a winner among competing owners or claim a resolved edge.
            receiver = words(func.value.id)
            owners = {
                owner
                for owner in imported
                if owner[:1].isupper() and receiver & words(owner)
            }
            if not owners:
                continue
            matches = [
                m for m in self.methods.get(name, ()) if m.name.split(".")[0] in owners
            ]
            if len(matches) == 1:
                yield 0, matches[0], "method_name", node.lineno, ""


def _ranked(session, refs, candidates=None):
    """Return deterministic, inspectable ranges with call lines in the input file."""
    if session.catalog is None:
        raise ValueError("Flow requires a prepared catalog")
    origins = [(ref, session._dereference(ref)) for ref in refs]
    selected = {session._handle(loc) for _, loc in origins}
    candidates = candidates or _Candidates(session)
    leads = {}
    for index, (ref, origin) in enumerate(origins):
        terms = session.terms.get(ref, set())
        for tier, target, kind, line, via in candidates.neighbors(origin):
            key = session._handle(target)
            if key in selected:
                continue
            score = (
                tier,
                target.end - target.start if kind == "method_name" else 0,
                index,
                -len(words(target.name) & terms),
                line,
                target.path,
                target.start,
                target.name,
            )
            if key not in leads or score < leads[key][0]:
                leads[key] = score, ref, kind, line, via, target

    return sorted(leads.values(), key=lambda row: row[0])


def flow(session, refs):
    for _, ref, kind, line, via, target in _ranked(session, refs):
        session.check_time()
        session._lines(target)
        yield (
            dict(
                origin=ref,
                match=kind,
                line=line,
                via=via,
                path=target.path,
                ref=session._handle(target),
                span=[target.start, target.end],
                name=target.name,
            ),
            target,
        )


def _guard_inputs(src, origin):
    """Simple local call results used in later conditions, as lexical leads only."""
    function = next(
        (
            node
            for node in src.tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.lineno == origin.start
        ),
        None,
    )
    if function is None:
        return
    assigned = {}
    for node in local_nodes(function):
        if isinstance(node, (ast.If, ast.IfExp, ast.While)):
            for use in ast.walk(node.test):
                if isinstance(use, ast.Name) and use.id in assigned:
                    yield assigned[use.id]
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    if isinstance(node.value, ast.Call) and isinstance(
                        node.value.func, ast.Name
                    ):
                        assigned[target.id] = node.value
                    else:
                        assigned.pop(target.id, None)


def _guard_link(session, src, origin, known, terms):
    # A launcher can make many checks. Require a question-specific term in
    # the helper body rather than choosing whichever call happened first.
    specific = (
        terms
        - words(origin.path)
        - words(origin.name)
        - {"if", "before", "after", "with", "for", "return"}
    )
    local = defaultdict(list)
    for target in session.catalog.by_path.get(origin.path, ()):
        local[target.name].append(target)
    best = None
    score = 0
    seen = set()
    for call in _guard_inputs(src, origin):
        session.check_time()
        if call.func.id in seen:
            continue
        seen.add(call.func.id)
        targets = local[call.func.id]
        if len(targets) != 1 or session._handle(targets[0]) in known:
            continue
        target = targets[0]
        body = src.lines[target.start - 1 : min(target.end, target.start + 63)]
        hits = specific & words(
            b"\n".join(line[:512] for line in body).decode("utf-8", "replace")
        )
        if len(hits) > score:
            score = len(hits)
            best = target, "local", call.lineno, ""
    return best


def _clipped_link(session, origins, clipped, known, tests_only, candidates):
    """Use one spare slot for a link from a continuation beyond the leading seeds."""
    for i, (ref, origin) in enumerate(origins[2:], 2):
        if ref not in clipped or is_test_path(origin.path) != tests_only:
            continue
        session.check_time()
        src = session._read(origin)
        if not src.tree:
            continue
        if tests_only:
            # A direct import can surface several owners of the same method.
            methods = defaultdict(list)
            for _, target, kind, line, via in candidates.callees(src, origin):
                if (
                    kind in ("method_name", "import")
                    and "." in target.name
                    and not is_test_path(target.path)
                ):
                    methods[line, target.name.rsplit(".", 1)[-1]].append(
                        (target, kind, line, via)
                    )
            link = next(
                (
                    group[0]
                    for group in methods.values()
                    if len(group) == 1 and session._handle(group[0][0]) not in known
                ),
                None,
            )
        else:
            link = _guard_link(
                session, src, origin, known, session.terms.get(ref, set())
            )
        if link:
            target, kind, line, via = link
            yield i, kind, line, via, target, target.start, target.end
            return


def _keyword_link(session, prefix, origin, row, terms, known):
    """An explicit option can identify a method even when its receiver is a parameter."""
    _, start, end, text, _ = row
    if "." not in text or "=" not in text:
        return
    options = {
        name
        for name in re.findall(r"\b(\w+)\s*=(?!=)", text)
        if words(name) & (terms - QUESTION_FILLER)
    }
    if not options:
        return
    src = session._read(origin)
    for node in calls(src, origin):
        if not (
            start <= node.lineno <= node.end_lineno <= end
            and isinstance(node.func, ast.Attribute)
        ):
            continue
        keys = options.intersection(k.arg for k in node.keywords)
        if not keys:
            continue
        session.check_time()
        methods = [
            loc
            for module, owner in imports(src, origin, used_only=False)
            if owner
            for path in session.catalog.modules.get(module, ())
            if path.startswith(prefix) and not is_test_path(path)
            for loc in session.catalog.by_path.get(path, ())
            if loc.name == f"{owner}.{node.func.attr}"
        ]
        if len(methods) != 1:
            continue
        target = methods[0]
        if (target.path, target.start, target.end) in known:
            continue
        tree = session._read(target).tree
        if tree:
            for fn in ast.walk(tree):
                if (
                    isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and fn.lineno == target.start
                ):
                    if keys.intersection(
                        a.arg for a in fn.args.args + fn.args.kwonlyargs
                    ):
                        return target, node.lineno


def _test_example(session, origin, terms, known):
    """Look for the same numeric example in a sibling test, with a second topic match."""
    numbers = {t for t in terms if t.isdecimal() and len(t) >= 2}
    if not numbers:
        return
    topic = terms - numbers - QUESTION_FILLER - {"test", "tested", "assert"}
    for target in session.catalog.match(session.rev, session.scope, numbers, 16):
        if (
            target.path != origin.path
            or (target.path, target.start, target.end) in known
            or not target.name.split(".")[-1].startswith("test_")
        ):
            continue
        session.check_time()
        lines = session._lines(target)
        for n in range(target.start, min(target.start + 64, target.end + 1)):
            text = lines[n - 1].decode("utf8", "replace")
            if text.lstrip().startswith("#") or not topic.intersection(words(text)):
                continue
            if numbers.intersection(re.findall(r"\b\d+\b", text)):
                first = max(target.start, min(n - 3, target.end - EXTRA_LINES + 1))
                return target, first, min(target.end, first + EXTRA_LINES - 1)


def _guard_input(session, loc, start, end):
    """Find an assignment immediately before a read that starts at its guard."""
    src = session._read(loc)
    if not src.tree or not src.lines[end].lstrip().startswith(b"if "):
        return
    for parent in ast.walk(src.tree):
        for _, block in ast.iter_fields(parent):
            if not isinstance(block, list):
                continue
            for i, guard in enumerate(block):
                if not isinstance(guard, ast.If) or guard.lineno != end + 1:
                    continue
                names = {x.id for x in ast.walk(guard.test) if isinstance(x, ast.Name)}
                first = None
                for stmt in reversed(block[max(0, i - 4) : i]):
                    if not isinstance(stmt, ast.Assign) or stmt.lineno < start:
                        break
                    assigned = {t.id for t in stmt.targets if isinstance(t, ast.Name)}
                    if names & assigned and isinstance(stmt.value, ast.Call):
                        first = stmt.lineno
                    names -= assigned
                return first


def _early_exit(session, loc, start, end, terms, primary):
    """A guard can reject the very input used again on the successful path."""
    repeated = (terms - QUESTION_FILLER) & words(primary)
    if len(repeated) < 2:
        return False
    src = session._read(loc)
    if not src.tree:
        return False
    for node in ast.walk(src.tree):
        if not isinstance(node, ast.If) or not start <= node.lineno <= end:
            continue
        effect = node.body[0]
        if not isinstance(effect, (ast.Return, ast.Raise)) or effect.end_lineno > end:
            continue
        if any(
            isinstance(name, ast.Name) and len(words(name.id) & repeated) >= 2
            for name in ast.walk(node.test)
        ):
            return True
    return False


def _gaps(session, origins, rows):
    """Finish clipped reads in the leading files before exploring other definitions."""
    files = {loc.path for _, loc in origins[:2]}
    clipped = set()
    gaps = []
    for (i, start, end, *_), (ref, loc) in zip(rows, origins):
        if loc.path not in files or not loc.path.endswith(".py"):
            continue
        if start == loc.start and end == loc.end:
            continue
        clipped.add(ref)
        if end < loc.end:
            gaps.append((i, "continuation", None, "", loc, end + 1, loc.end))
        if start > loc.start:
            gaps.append((i, "prefix", None, "", loc, loc.start, start - 1))
        if len(clipped) == 2:
            break

    # Try short continuations before a cropped preview consumes the remaining bytes.
    yield from sorted(gaps, key=lambda gap: (gap[1] == "prefix", gap[-1] - gap[-2]))

    # One busy test should never fill the entire page with its helpers.
    tests_only = all(is_test_path(loc.path) for _, loc in origins)
    seeds = {
        ref: i
        for i, (ref, loc) in enumerate(origins[:2])
        if loc.path.endswith(".py")
        and (tests_only or (not is_test_path(loc.path) and ref in clipped))
    }
    known = {session._handle(loc) for _, loc in origins}
    candidates = _Candidates(session)
    leads = _ranked(session, list(seeds), candidates) if seeds else []
    if tests_only:
        leads.sort(key=lambda x: seeds[x[1]])
    used = set()
    for score, ref, kind, line, via, loc in leads:
        if session._handle(loc) in known or is_test_path(loc.path):
            continue
        if tests_only:
            if ref in used or kind not in ("import", "method_name"):
                continue
            used.add(ref)
        elif kind != "caller" and not (kind == "sibling" and score[0] == 0):
            # A sibling on another line might have no bearing on this call.
            continue
        known.add(session._handle(loc))
        yield seeds[ref], kind, line, via, loc, loc.start, loc.end

    yield from _clipped_link(session, origins, clipped, known, tests_only, candidates)


def _recovery(session, origins, rows, extra, prefixes):
    """Spend remaining slots only after all ordinary expansion attempts."""
    for i, loc, start, end in prefixes:
        terms = session.terms.get(origins[i][0], set())
        if _early_exit(session, loc, start, end, terms, rows[i][3]):
            yield i, "guard", None, "", loc, start, end
        elif end + 1 == rows[i][1] and (
            assignment := _guard_input(session, loc, start, end)
        ):
            yield i, "guard_input", None, "", loc, assignment, end
    known = {(loc.path, loc.start, loc.end) for _, loc in origins}
    known.update((x["path"], *x["span"]) for x in extra["items"])
    prefix = session.scope + "/" if session.scope else ""
    example = None
    for (ref, origin), row in zip(origins[:3], rows):
        if not origin.path.endswith(".py"):
            continue
        session.check_time()
        terms = session.terms.get(ref, set())
        if is_test_path(origin.path):
            if example:
                continue
            example = _test_example(session, origin, terms, known)
            if example:
                loc, start, end = example
                known.add((loc.path, loc.start, loc.end))
                yield row[0], "test_example", None, "", loc, start, end
        else:
            link = _keyword_link(session, prefix, origin, row, terms, known)
            if link:
                loc, line = link
                known.add((loc.path, loc.start, loc.end))
                yield row[0], "method_name", line, "", loc, loc.start, loc.end

    # A success return at the edge can conceal a neighboring error return.
    for item in tuple(extra["items"]):
        tail = item["text"].rsplit("\n", 1)[-1].lstrip()
        if item["match"] != "continuation" or not tail.startswith("return "):
            continue
        i, start = item["input"], item["end"] + 1
        loc = origins[i][1]
        if start >= loc.end:
            continue
        lines = session._lines(loc)
        if not lines[start - 1].lstrip().startswith(b"except "):
            continue
        tree = session._read(loc).tree
        if tree:
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler) and node.lineno == start:
                    effect = node.body[0]
                    if isinstance(
                        effect, (ast.Return, ast.Raise)
                    ) and effect.end_lineno <= min(loc.end, start + EXTRA_LINES - 1):
                        yield i, "exception", None, "", loc, start, effect.end_lineno
                    break


EXTRA_LINES = 12


def _focus(lines, loc, start, end, kind, line, terms):
    """Keep a short, contiguous excerpt within the original search horizon."""
    if end - start + 1 <= EXTRA_LINES:
        return start, end
    if kind == "caller":
        # Only caller links have a call line inside the target definition.
        first = max(start, min(line - EXTRA_LINES // 2, end - EXTRA_LINES + 1))
        return first, first + EXTRA_LINES - 1

    # Search no farther than the previous preview would have read.
    if kind == "prefix":
        start = max(start, end - 31)
    else:
        end = min(end, start + 63)
    last = end - EXTRA_LINES + 1

    # Prefer a condition and its consequence over incidental matches in a
    # signature, comments or repeated class names. Otherwise keep the edge
    # adjoining the requested range.
    specific = terms - words(loc.path) - words(loc.name)
    first = last if kind == "prefix" else start
    best = (0, 0)
    for n in range(start, end + 1):
        raw = lines[n - 1][:512].lstrip()
        guard = raw.startswith(
            (b"if ", b"elif ", b"except ", b"assert ", b"raise ", b"return ")
        )
        # A receiver method can implement an operation in a straight-line
        # statement. Require a stronger match to move away from a guard.
        if not guard and (
            kind != "method_name" or raw.startswith((b"#", b"def ", b"async def "))
        ):
            continue
        hits = words(raw.decode("utf-8", "replace")) & specific
        if not hits or (not guard and len(hits) < 2):
            continue
        left = max(start, min(n - EXTRA_LINES // 2, last))
        context = b"\n".join(
            raw_line[:512] for raw_line in lines[left - 1 : left - 1 + EXTRA_LINES]
        )
        score = (len(hits), len(specific & words(context.decode("utf-8", "replace"))))
        if score > best:
            best, first = score, left
    return first, first + EXTRA_LINES - 1


def _supports_gap(kind, excerpt, terms, primary, starts_definition):
    """For a broad inspection, spend spare bytes on consequences and new information."""
    if not terms or kind not in ("continuation", "prefix", "caller", "sibling"):
        return True
    if kind == "continuation" and (
        (
            len(excerpt) <= EXTRA_LINES // 2
            and any(line.strip().strip(b")]} ,") for line in excerpt)
        )
        or any(
            line.lstrip().startswith((b"return ", b"assert ", b"raise "))
            for line in excerpt
        )
    ):
        return True
    matched = words(b" ".join(excerpt).decode("utf-8", "replace")) & (
        terms - QUESTION_FILLER
    )
    # The tokenizer can emit both a gerund and its stem from a single word.
    matched -= {word[:-3] for word in matched if word.endswith("ing")}
    if kind == "prefix":
        # A few lines can finish the definition. Longer introductions must
        # add query terms absent from the part the caller explicitly read.
        if len(excerpt) <= EXTRA_LINES // 2 and starts_definition:
            return bool(matched)
        return len(matched - words(primary)) >= 2
    return len(matched) >= 2 or (starts_definition and bool(matched))


def expand_reads(session, result, refs, budget, *, recover=False):
    """Only append supplemental source. Never evict an explicit inspection."""
    if budget - result_size(result) < 512 or session.catalog is None:
        return
    origins = []
    for request in refs:
        ref = request if isinstance(request, str) else request["ref"]
        origins.append((ref, session._dereference(ref)))
    # Two ranges of the same definition can overlap a proposed continuation.
    if len({ref for ref, _ in origins}) < len(refs):
        return
    extra = dict(coverage="lexical_candidates_only", items=[], truncated=False)
    result["expansion"] = extra
    prefixes = []
    regular = _gaps(session, origins, result["items"])
    recovery = _recovery(session, origins, result["items"], extra, prefixes)
    for i, kind, line, via, loc, start, end in chain(
        regular,
        recovery,
        discover_partners(session, origins, result["items"], extra),
        global_search.windows(
            session, origins, result["items"], extra, recover=recover
        ),
    ):
        session.check_time()
        requested = (start, end)
        lines = session._lines(loc)
        terms = session.terms.get(origins[i][0], set())
        start, end = _focus(lines, loc, start, end, kind, line, terms)
        if len(refs) >= 3 and not _supports_gap(
            kind,
            lines[start - 1 : end],
            terms,
            result["items"][i][3],
            start == loc.start,
        ):
            if kind == "prefix":
                prefixes.append((i, loc, start, end))
            extra["truncated"] = True
            continue
        if requested != (start, end):
            extra["truncated"] = True
        row = dict(
            input=i,
            match=kind,
            path=loc.path,
            name=loc.name,
            span=[loc.start, loc.end],
            start=start,
            end=end,
            **session._excerpt(lines, start, end),
        )
        if line is not None:
            row.update(line=line, via=via)
        extra["items"].append(row)
        if result_size(result) > budget:
            extra["items"].pop()
            extra["truncated"] = True
        if len(extra["items"]) == 4 or budget - result_size(result) < 256:
            extra["truncated"] = True
            break
    if recover and origins and budget - result_size(result) >= 256:
        _append_outcomes(session, origins, result, budget)
    # Preserve input order for admitted gaps and rank order for links.
    extra["items"].sort(
        key=lambda row: row["input"]
        if row["match"] in ("continuation", "prefix")
        else len(origins)
    )
    if not extra["items"] and not extra["truncated"]:
        del result["expansion"]


def _append_outcomes(session, origins, result, budget):
    discovery = session.global_candidates.get(origins[0][0])
    if not discovery or not discovery.seeks_tests:
        return
    extra = result["expansion"]
    if not any(row["match"].startswith("global_") for row in extra["items"]):
        return
    covered = [(origins[i][1].path, a, b) for i, a, b, *_ in result["items"]]
    covered.extend((x["path"], x["start"], x["end"]) for x in extra["items"])
    added = 0
    for i, (loc, a, b) in outcomes(session, tuple(extra["items"]), discovery.terms):
        session.check_time()
        if not loc.start <= a <= b <= loc.end or b - a >= EXTRA_LINES:
            continue
        if any(path == loc.path and a <= hi and lo <= b for path, lo, hi in covered):
            continue
        row = dict(
            input=i,
            match="linked_test" if is_test_path(loc.path) else "linked_implementation",
            path=loc.path,
            name=loc.name,
            span=[loc.start, loc.end],
            start=a,
            end=b,
            **session._excerpt(session._lines(loc), a, b),
        )
        extra["items"].append(row)
        if result_size(result) > budget:
            extra["items"].pop()
            extra["truncated"] = True
            continue
        covered.append((loc.path, a, b))
        added += 1
        if added == 2 or budget - result_size(result) < 256:
            extra["truncated"] = True
            break
