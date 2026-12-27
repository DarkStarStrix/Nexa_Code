"""Python navigation leads. A spelling match never establishes dispatch."""

import ast
from collections import Counter, defaultdict
from functools import cached_property

from nexa_code.evidence import result_size
from nexa_code.retrieval import is_test_path

from .references import calls
from .related import imports
from .search import Location, words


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


def _ranked(session, refs):
    """Return deterministic, inspectable ranges with call lines in the input file."""
    if session.catalog is None:
        raise ValueError("Flow requires a prepared catalog")
    origins = [(ref, session._dereference(ref)) for ref in refs]
    selected = {session._handle(loc) for _, loc in origins}
    candidates = _Candidates(session)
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
    if not seeds:
        return
    known = {session._handle(loc) for _, loc in origins}
    leads = _ranked(session, list(seeds))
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
        yield seeds[ref], kind, line, via, loc, loc.start, loc.end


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
        if not raw.startswith(
            (b"if ", b"elif ", b"except ", b"assert ", b"raise ", b"return ")
        ):
            continue
        hits = words(raw.decode("utf-8", "replace")) & specific
        if not hits:
            continue
        left = max(start, min(n - EXTRA_LINES // 2, last))
        context = b"\n".join(
            raw_line[:512] for raw_line in lines[left - 1 : left - 1 + EXTRA_LINES]
        )
        score = (len(hits), len(specific & words(context.decode("utf-8", "replace"))))
        if score > best:
            best, first = score, left
    return first, first + EXTRA_LINES - 1


def expand_reads(session, result, refs, budget):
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
    for i, kind, line, via, loc, start, end in _gaps(session, origins, result["items"]):
        session.check_time()
        requested = (start, end)
        lines = session._lines(loc)
        start, end = _focus(
            lines, loc, start, end, kind, line, session.terms.get(origins[i][0], set())
        )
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
    # Preserve input order for admitted gaps and rank order for links.
    extra["items"].sort(
        key=lambda row: row["input"]
        if row["match"] in ("continuation", "prefix")
        else len(origins)
    )
    if not extra["items"] and not extra["truncated"]:
        del result["expansion"]
