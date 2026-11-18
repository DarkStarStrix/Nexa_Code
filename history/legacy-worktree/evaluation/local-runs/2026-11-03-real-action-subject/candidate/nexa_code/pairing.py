"""Resolve simple Python test calls in the selected SQLite snapshot without importing code."""

import ast
from collections import Counter, OrderedDict
from functools import lru_cache
import math
import os
from pathlib import PurePosixPath
import re
from sys import getsizeof
from threading import Lock

FAILURE_TERMS = {"fail", "reject", "raise", "error", "failure", "exception"}
WORDS = re.compile(r"[^\W_]+")
FILLER = set(
    "where which when does what that this then with from during before after through into under within runtime test tests function implementation code check checks supplies there their does first instead automatically recorded record".split()
)


def _tokenize(text):
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return frozenset(
        w.removesuffix("s") if len(w) > 4 else w
        for w in WORDS.findall(text.lower())
        if len(w) > 2 and w not in FILLER
    )


_cached_tokens = lru_cache(maxsize=4096)(_tokenize)


def tokens(text):
    return set(_cached_tokens(text) if len(text) <= 512 else _tokenize(text))


def dotted(expr):
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        base = dotted(expr.value)
        if base:
            return f"{base}.{expr.attr}"
    return ""


def local_nodes(tree):
    if hasattr(tree, "_indexed_nodes"):
        if tree._indexed_nodes is None:
            tree._indexed_nodes = tuple(_walk_local(tree))
        return iter(tree._indexed_nodes)
    return _walk_local(tree)


def _walk_local(tree):
    pending = list(reversed(tree.body))
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
        ):
            pending.extend(reversed(list(ast.iter_child_nodes(node))))


def module_redirect(tree, path):
    """Recognize only a complete import-only module with one final literal redirect."""
    body = tree.body
    if not body or not isinstance(body[-1], ast.Assign):
        return None
    stmt = body[-1]
    if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Subscript):
        return None
    target, call = stmt.targets[0], stmt.value
    if dotted(target.value) != "sys.modules" or dotted(target.slice) != "__name__":
        return None
    if not isinstance(call, ast.Call) or len(call.args) != 1 or call.keywords:
        return None
    imports, _, _ = bindings(tree, path)
    if imports.get("sys") != "sys" or imports.get(dotted(call.func)) != "importlib.import_module":
        return None
    if any(not isinstance(s, (ast.Import, ast.ImportFrom)) for s in body[int(ast.get_docstring(tree) is not None):-1]):
        return None
    arg = call.args[0]
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and all(p.isidentifier() for p in arg.value.split(".")):
        return arg.value, stmt.lineno
    return None


def test_functions(tree):
    """Yield ordinary pytest functions and methods, excluding nested helper bodies."""
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            yield node
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            yield from test_functions(node)


def bindings(tree, path):
    """Only unconditional module imports, without rebinding, are eligible."""
    imports = {}
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if isinstance(node, ast.Import):
                    name = alias.asname or alias.name.split(".")[0]
                    target = alias.name if alias.asname else name
                else:
                    parts = list(path.parent.parts)
                    if node.level > len(parts):
                        continue
                    prefix = parts[: len(parts) - node.level + 1] if node.level else []
                    target = ".".join(filter(None, [*prefix, node.module, alias.name]))
                    name = alias.asname or alias.name
                imports[name] = target
    counts = Counter()
    wildcard = False
    if isinstance(tree, (ast.FunctionDef, ast.AsyncFunctionDef)):
        counts.update(
            arg.arg for arg in ast.walk(tree.args) if isinstance(arg, ast.arg)
        )
    for node in local_nodes(tree):
        if isinstance(node, ast.alias):
            if node.name == "*":
                wildcard = True
            counts[node.asname or node.name.split(".")[0]] += 1
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            counts[node.id] += 1
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            counts[node.name] += 1
        elif isinstance(node, ast.arg):
            counts[node.arg] += 1
        elif (
            isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar))
            and node.name
        ):
            counts[node.name] += 1
    stable = set() if wildcard else {name for name, n in counts.items() if n == 1}
    return (
        {name: target for name, target in imports.items() if name in stable},
        stable,
        set(counts),
    )


def parse_source(path, body):
    tree = ast.parse(body)
    # These index-derived trees are read-only. Cache walks of scopes only,
    # so repeated checks on the same test share work and subtrees do not overlap.
    for node in (tree, *tree.body):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)):
            node._indexed_nodes = None
    return body.split("\n"), tree, *bindings(tree, path)


class ParsedSources:
    """Keep recent parse results within a source-key byte budget."""

    def __init__(self, byte_limit=1536 * 1024, entry_limit=128):
        self.byte_limit = byte_limit
        self.entry_limit = entry_limit
        self.bytes = 0
        self.entries = OrderedDict()
        self.lock = Lock()

    def __call__(self, path, body):
        # The budget covers input keys, not Python's variable AST overhead.
        size = getsizeof(body) + getsizeof(str(path))
        if size > self.byte_limit // 4:
            return parse_source(path, body)
        key = (path, body)
        with self.lock:
            cached = self.entries.get(key)
            if cached is not None:
                self.entries.move_to_end(key)
                return cached[1]
        value = parse_source(path, body)
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key][1]
            while self.entries and (len(self.entries) >= self.entry_limit or self.bytes + size > self.byte_limit):
                _, (old_size, _) = self.entries.popitem(last=False)
                self.bytes -= old_size
            self.entries[key] = (size, value)
            self.bytes += size
        return value


cached_source = ParsedSources()


class Sources:
    def __init__(self, db, params):
        self.db = db
        self.params = params
        self.cache = {}
        self.action_lines = {}

    def load(self, path):
        if path not in self.cache:
            # Probe variants by exact path before checking snapshot membership.
            rows = self.db.execute(
                """SELECT v.oid,s.start,s.body FROM variants v CROSS JOIN members m ON m.variant=v.id
                JOIN blobs b ON b.key=v.key JOIN spans s ON s.key=v.key
                WHERE m.snapshot=? AND substr(v.path,1,length(?))=? AND v.path=?
                AND s.kind='text' AND b.state='ok' ORDER BY s.start""",
                (*self.params, os.fsencode(path)),
            ).fetchall()
            source = None
            if rows:
                body = "\n".join(row[2] for row in rows)
                try:
                    source = (rows[0][0], *cached_source(path, body))
                except (SyntaxError, ValueError, RecursionError):
                    pass
            self.cache[path] = source
        return self.cache[path]

    def resolve(self, target, seen=(), method=None):
        if target in seen or len(seen) >= 4:
            return None
        module, sep, symbol = target.rpartition(".")
        if not sep:
            return None
        stem = PurePosixPath(*module.split("."))
        # An explicit package attribute can hide an identically named submodule.
        parent = stem.parent / "__init__.py"
        package = self.load(parent)
        if package:
            from .receivers import module_attribute_safe
            if not module_attribute_safe(package[2], parent, stem.name, module):
                return None
        paths = [
            p for p in (stem.with_suffix(".py"), stem / "__init__.py") if self.load(p)
        ]
        if len(paths) != 1:
            return None
        path = paths[0]
        if "tests" in path.parts or path.name.startswith("test_"):
            return None
        oid, lines, tree, imports, stable, _ = self.cache[path]
        if route := module_redirect(tree, path):
            return self.resolve(route[0] + "." + symbol, (*seen, target), method)
        if symbol in imports:
            return self.resolve(imports[symbol], (*seen, target), method)
        if symbol not in stable:
            if method:
                from .receivers import imported_class
                found = imported_class(self, target)
                if found:
                    owner_path, cls = found
                    owner_module = ".".join(owner_path.with_suffix("").parts)
                    canonical = owner_module + "." + cls.name
                    if canonical != target:
                        return self.resolve(canonical, (*seen, target), method)
            return None
        container = tree
        if method:
            cls = next(
                (
                    n
                    for n in tree.body
                    if isinstance(n, ast.ClassDef) and n.name == symbol
                ),
                None,
            )
            if (
                not cls
                or cls.decorator_list
                or cls.keywords
                or method not in bindings(cls, path)[1]
            ):
                return None
            container = cls
            symbol = method
        defs = [
            n
            for n in container.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and n.name == symbol
        ]
        if len(defs) == 1 and not defs[0].decorator_list:
            return path, oid, lines, defs[0]
        return None


def expected_errors(test, call):
    messages = set()
    types = set()
    for block in local_nodes(test):
        if (
            isinstance(block, ast.With)
            and block.lineno <= call.lineno <= block.end_lineno
        ):
            for item in block.items:
                cm = item.context_expr
                if isinstance(cm, ast.Call) and dotted(cm.func) == "pytest.raises":
                    if cm.args:
                        types.update(exception_names(cm.args[0]))
                    messages.update(
                        k.value.value.lower()
                        for k in cm.keywords
                        if k.arg == "match"
                        and isinstance(k.value, ast.Constant)
                        and isinstance(k.value.value, str)
                    )
    return messages, types


def exception_names(expr):
    names = expr.elts if isinstance(expr, ast.Tuple) else [expr]
    return {name for node in names if (name := dotted(node))}


def implementation_anchor(resolved, question, context, expected):
    impl, oid, lines, fn = resolved
    body = lines[fn.lineno - 1 : fn.end_lineno]
    vocabulary = [tokens(line) for line in body]
    counts = Counter(word for words in vocabulary for word in words)

    def score(words):
        return sum(
            (2 * (w in question) + (w in context)) * math.log1p(len(body) / counts[w])
            for w in sorted(words)
        )

    messages, types = expected
    # A re-raising handler is evidence for a failure observed by the test.
    # Match the written type as a ranking hint, without inferring runtime dispatch.
    handling = set()
    for node in local_nodes(fn) if types else ():
        if (
            isinstance(node, ast.ExceptHandler)
            and node.type
            and types & exception_names(node.type)
            and any(
                isinstance(stmt, ast.Raise) and stmt.exc is None
                for stmt in local_nodes(node)
            )
        ):
            handling.update(range(node.lineno, node.end_lineno + 1))
    scores = [
        score(words)
        + 12 * any(needle and needle in text.lower() for needle in messages)
        + 12 * (line in handling)
        for line, (words, text) in enumerate(zip(vocabulary, body), fn.lineno)
    ]
    # A signature documents the interface; the requested behavior lives in the body.
    first = fn.body[1] if ast.get_docstring(fn) and len(fn.body) > 1 else fn.body[0]
    eligible = range(first.lineno - fn.lineno, len(scores))
    if handling and not messages and question & FAILURE_TERMS:
        # Without a message to locate, a matching re-raise is stronger evidence
        # for the test's expected failure than a later summary of the outcome.
        eligible = [line - fn.lineno for line in sorted(handling)]
    strength = max(scores[line] for line in eligible)
    if not messages and not types and not question & FAILURE_TERMS:
        operations = {}
        for node in local_nodes(fn):
            if isinstance(node, ast.Call):
                name = dotted(node.func).rsplit(".", 1)[-1]
                if len(name) >= 4 and name.islower() and name in question:
                    operations.setdefault(name, set()).add(node.lineno - fn.lineno)
        if len(operations) == 1:
            named_lines = sorted(next(iter(operations.values())) & set(eligible))
            if named_lines:
                eligible = named_lines
    anchor = max(eligible, key=scores.__getitem__)
    if scores[anchor] <= 0:
        return None
    line = fn.lineno + anchor
    implrow = (
        os.fsencode(impl),
        oid,
        "text",
        fn.name,
        line,
        line,
        lines[line - 1],
    )
    return implrow, strength


def pair_candidates(sources, rows, question, hints, *, include_wrappers=False):
    wants_failure = bool(question & FAILURE_TERMS) or {"require", "without"} <= question
    for rank, row in enumerate(rows):
        path = PurePosixPath(os.fsdecode(row[0]))
        if not path.name.startswith("test_") or path.suffix != ".py":
            continue
        source = sources.load(path)
        if not source:
            continue
        _, testlines, tree, imports, _, _ = source
        test = next(
            (
                n
                for n in test_functions(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name.startswith("test_")
                and n.lineno <= row[4] <= n.end_lineno
            ),
            None,
        )
        if not test:
            continue
        nearby = "\n".join(
            testlines[
                max(test.lineno - 1, row[4] - 4) : min(test.end_lineno, row[4] + 8)
            ]
        )
        context = tokens(nearby)
        shared = question & tokens(str(path) + " " + test.name + " " + nearby)
        if not shared or (len(shared) < 2 and not include_wrappers):
            continue
        # Only infer a receiver from a single, unconditional direct constructor assignment.
        _, stable, local = bindings(test, path)
        # Direct assignments consumed by a later assertion distinguish the
        # behavior being checked from fixture setup in the same test.
        assigned_calls = {}
        observed_calls = Counter()
        passed_calls = {}
        for stmt in test.body:
            if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call) and len(stmt.targets) == 1:
                target = stmt.targets[0]
                if isinstance(target, ast.Name) and target.id in stable:
                    assigned_calls[target.id] = stmt.value
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                for arg in (*stmt.value.args, *(k.value for k in stmt.value.keywords)):
                    if isinstance(arg, ast.Name):
                        passed_calls[arg.id] = stmt.value
            elif isinstance(stmt, ast.Assert):
                observed_calls.update({node for node in ast.walk(stmt.test) if isinstance(node, ast.Call)})
                used = {n.id for n in ast.walk(stmt.test) if isinstance(n, ast.Name)}
                observed_calls.update({passed_calls.get(name, assigned_calls.get(name))
                                       for name in used if name in passed_calls or name in assigned_calls})
        instances = {
            stmt.targets[0].id: (stmt.lineno, dotted(stmt.value.func))
            for stmt in test.body
            if isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and stmt.targets[0].id in stable
            and isinstance(stmt.value, ast.Call)
        }
        for call in local_nodes(test):
            if not isinstance(call, ast.Call) or abs(call.lineno - row[4]) > 16:
                continue
            name, _, rest = dotted(call.func).partition(".")
            method = None
            if name in instances and rest and "." not in rest:
                assigned, constructor = instances[name]
                if assigned >= call.lineno:
                    continue
                name, _, suffix = constructor.partition(".")
                method, rest = rest, suffix
            if name not in imports or name in local:
                continue
            target = ".".join(filter(None, [imports[name], rest]))
            resolved = sources.resolve(target, method=method)
            if not resolved:
                continue
            impl, oid, lines, fn = resolved
            if hints and not hints.intersection(tokens(str(path) + " " + test.name + " " + nearby
                                                       + " " + str(impl) + " " + " ".join(lines[fn.lineno-1:fn.end_lineno]))):
                continue
            source_topic = question & tokens(str(impl) + " " + fn.name + " " + " ".join(lines[fn.lineno-1:fn.end_lineno]))
            if len(shared) < 2 and len(source_topic) >= 3:
                shared = shared | source_topic
            expected = expected_errors(test, call)
            evidence = dict(
                test_path=str(path),
                test_definition_line=test.lineno,
                test_definition_end=test.end_lineno,
                call_line=call.lineno,
                expression=dotted(call.func),
                target_path=str(impl),
                definition_line=fn.lineno,
                definition_end=fn.end_lineno,
            )
            scored = implementation_anchor(resolved, question, context, expected)
            if not scored and fn.name.lower() in question and isinstance(fn.body[-1],ast.Return):
                asserted = any(isinstance(node,ast.Assert) and any(child is call for child in ast.walk(node.test))
                               for node in local_nodes(test))
                if asserted:
                    line=fn.body[-1].lineno
                    scored=((os.fsencode(impl),oid,"text",fn.name,line,line,lines[line-1]),1.0)
            if not scored or len(shared) < 2:
                if include_wrappers and expected[0]:
                    placeholder = (
                        os.fsencode(impl),
                        oid,
                        "definition",
                        fn.name,
                        fn.lineno,
                        fn.end_lineno,
                        lines[fn.lineno - 1],
                    )
                    yield None, row, placeholder, evidence
                continue
            implrow, strength = scored
            call_context = tokens(
                " ".join(
                    testlines[max(test.lineno - 1, call.lineno - 4) : call.lineno + 1]
                )
            )
            topic = tokens(test.name) & question
            owner = tokens(str(impl) + " " + target + " " + fn.name)
            value = (
                len(shared)
                + len(question & call_context)
                + len(topic)
                + 3 * (wants_failure and bool(expected[0] or expected[1]))
                + len(owner & question)
                + min(4, strength / 8)
                - rank / 4
                - min(2, abs(call.lineno - row[4]) / 16)
            )
            if {"require", "without"} <= question and (expected[0] or expected[1]):
                args = fn.args.posonlyargs + fn.args.args
                defaults = {arg.arg: value for arg, value in zip(args[-len(fn.args.defaults):], fn.args.defaults)} if fn.args.defaults else {}
                params = args[1:] if method and args else args
                supplied = {arg.arg for arg in params[:len(call.args)]} | {kw.arg for kw in call.keywords}
                if not any(isinstance(arg, ast.Starred) for arg in call.args) and None not in supplied:
                    missing = [name for name, default in defaults.items() if name not in supplied
                               and isinstance(default, ast.Constant) and default.value is None and tokens(name) & question]
                    if missing:
                        value += 4
            if include_wrappers and call in observed_calls:
                value += 4 + (min(4, 2 * (observed_calls[call] - 1)) if call in passed_calls.values() else 0)
            if include_wrappers and any(
                len(tokens(message)) >= 2 and tokens(message) <= question
                and implrow[6].lstrip().startswith("raise ")
                and message in implrow[6].lower()
                for message in expected[0]
            ):
                evidence["diagnostic_match"] = True
            testrow = row
            if not row[4] - 5 <= call.lineno <= row[4] + 4:
                testrow = (
                    *row[:2],
                    "text",
                    test.name,
                    call.lineno,
                    call.lineno,
                    testlines[call.lineno - 1],
                )
            yield value, testrow, implrow, evidence


def select_pair(choices):
    if not choices:
        return None
    score, test, impl, evidence = max(choices, key=lambda c: c[0])
    if any(
        score - other < 0.5
        and (row[0], meta["definition_line"]) != (impl[0], evidence["definition_line"])
        for other, _, row, meta in choices
    ):
        return None
    return test, impl, evidence


def best_pair(db, params, rows, terms, hints):
    choices = pair_candidates(
        Sources(db, params), rows[:12], tokens(" ".join(terms)), hints
    )
    return select_pair(list(choices))


def conversion_request(query):
    """Recognize explicit source-to-target conversions in natural language."""
    word = r"([a-z][a-z0-9]*)"
    patterns = (
        r"\b(?:convert\w*|transform\w*)\b.{0,80}?\b(?:from\s+)?"
        + word
        + r"\s+(?:into|to)\s+"
        + word
        + r"\b",
        r"\b"
        + word
        + r"\s+(?:(?:is|are|get|gets|be|being|automatically)\s+)*(?:converted|transformed)\s+(?:into|to)\s+"
        + word
        + r"\b",
    )
    for pattern in reversed(patterns):
        match = re.search(pattern, query.lower())
        if match:
            return tuple(x.removesuffix("s") for x in match.groups())
    return None


def action_matches(call, units, action):
    name = dotted(call.func).lower().split(".")[-1]
    if units is None:
        return name == action or name.startswith(action + "_")
    src, dst = units
    if name in {f"{src}_to_{dst}", f"{src}_to_{dst}s"}:
        return True
    if not name.startswith(("convert", "transform")) or len(call.args) < 2:
        return False
    return all(
        isinstance(arg, ast.Constant)
        and isinstance(arg.value, str)
        and arg.value.lower().removesuffix("s") == unit
        for arg, unit in zip(call.args[-2:], units)
    )


def action_evidence(sources, row, units, action):
    path = PurePosixPath(os.fsdecode(row[0]))
    if path.suffix != ".py" or path.name.startswith("test_") or "tests" in path.parts:
        return None
    key = (path, units, action)
    if key not in sources.action_lines:
        source = sources.load(path)
        sources.action_lines[key] = (
            [
                node.lineno
                for node in ast.walk(source[2])
                if isinstance(node, ast.Call) and action_matches(node, units, action)
            ]
            if source
            else []
        )
    for line in sources.action_lines[key]:
        if row[4] <= line <= row[5]:
            return (
                row[0],
                row[1],
                "text",
                row[3],
                line,
                line,
                sources.cache[path][1][line - 1],
            )
    return None
