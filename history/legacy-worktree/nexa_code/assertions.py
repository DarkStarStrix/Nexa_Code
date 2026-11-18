"""Corroborate an assertion with a diagnostic along a bounded, module-local candidate path."""

import ast
import os
from collections import deque
import re
from pathlib import PurePosixPath

from .guards import asserted_messages
from .pairing import bindings, dotted, local_nodes, tokens, pair_candidates


def asserted_results(test, variable):
    """Recognize any('literal' in item for item in the returned collection)."""
    for stmt in test.body:
        if not isinstance(stmt, ast.Assert):
            continue
        call = stmt.test
        if (
            not isinstance(call, ast.Call)
            or dotted(call.func) != "any"
            or len(call.args) != 1
        ):
            continue
        gen = call.args[0]
        if not isinstance(gen, ast.GeneratorExp) or len(gen.generators) != 1:
            continue
        loop = gen.generators[0]
        cmp = gen.elt
        if (
            dotted(loop.iter) == variable
            and isinstance(loop.target, ast.Name)
            and not loop.ifs
            and not loop.is_async
            and isinstance(cmp, ast.Compare)
            and len(cmp.ops) == 1
            and isinstance(cmp.ops[0], ast.In)
            and dotted(cmp.comparators[0]) == loop.target.id
            and isinstance(cmp.left, ast.Constant)
            and isinstance(cmp.left.value, str)
        ):
            yield stmt.lineno, cmp.left.value


def definitions(tree, path):
    result = {}
    stable = bindings(tree, path)[1]
    for stmt in tree.body:
        if getattr(stmt, "name", None) not in stable or stmt.decorator_list:
            continue
        if isinstance(stmt, ast.FunctionDef):
            result[stmt.name] = stmt
        elif isinstance(stmt, ast.ClassDef):
            methods = bindings(stmt, path)[1]
            for method in stmt.body:
                if (
                    isinstance(method, ast.FunctionDef)
                    and method.name in methods
                    and not method.decorator_list
                ):
                    result[f"{stmt.name}.{method.name}"] = method
    return result


def field_owner(module, owner, field):
    classes = {c.name: c for c in module.body if isinstance(c, ast.ClassDef)}
    seen = set()
    while owner in classes and owner not in seen:
        seen.add(owner)
        cls = classes[owner]
        init = next(
            (
                m
                for m in cls.body
                if isinstance(m, ast.FunctionDef) and m.name == "__init__"
            ),
            None,
        )
        if init:
            annotations = {
                a.arg: dotted(a.annotation)
                for a in (
                    *init.args.posonlyargs,
                    *init.args.args,
                    *init.args.kwonlyargs,
                )
            }
            assignments = [
                stmt
                for stmt in local_nodes(init)
                if isinstance(stmt, ast.Assign)
                and any(dotted(t) == "self." + field for t in stmt.targets)
            ]
            if len(assignments) == 1 and assignments[0] in init.body:
                return annotations.get(dotted(assignments[0].value))
            return None
        if len(cls.bases) != 1:
            return None
        owner = dotted(cls.bases[0])
    return None


def diagnostic_path(module, defs, starts, message, exception):
    # Edges on receiver fields are possible dispatch targets. Never publish them as static links.
    pending = deque((name, ()) for name in sorted(starts) if name in defs)
    seen = set()
    matches = {}
    while pending:
        name, route = pending.popleft()
        if name in seen or len(route) >= 4:
            continue
        seen.add(name)
        if len(seen) > 32:
            return None
        route = (*route, name)
        local = bindings(defs[name], PurePosixPath())[2]
        for node in local_nodes(defs[name]):
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                exc = node.exc
                if len(exc.args) != 1 or (exception and dotted(exc.func) != exception):
                    continue
                arg = exc.args[0]
                fragments = arg.values if isinstance(arg, ast.JoinedStr) else [arg]
                for part in fragments:
                    if (
                        isinstance(part, ast.Constant)
                        and isinstance(part.value, str)
                        and message in part.value
                    ):
                        matches[node.lineno] = (part.lineno, route)
            if isinstance(node, ast.Call):
                expr = dotted(node.func)
                if expr in defs and expr.split(".")[0] not in local:
                    pending.append((expr, route))
                elif expr.startswith("self.") and "." in name:
                    attrs = expr.split(".")
                    if len(attrs) == 2:
                        target = name.split(".")[0] + "." + attrs[1]
                        if target in defs:
                            pending.append((target, route))
                    elif len(attrs) == 3:
                        cls = field_owner(module, name.split(".")[0], attrs[1])
                        target = f"{cls}.{attrs[2]}"
                        if target in defs:
                            pending.append((target, route))
    return next(iter(matches.values())) if len(matches) == 1 else None


def assertion_candidates(sources, edge, question):
    tp, ip = map(PurePosixPath, (edge["test_path"], edge["target_path"]))
    test_oid, testlines, tree, imports, *_ = sources.load(tp)
    impl_oid, implines, module, *_ = sources.load(ip)
    test = next(
        (
            n
            for n in tree.body
            if isinstance(n, ast.FunctionDef)
            and n.lineno <= edge["call_line"] <= n.end_lineno
        ),
        None,
    )
    if test is None:
        return
    assign = next(
        (
            s
            for s in test.body
            if isinstance(s, ast.Assign)
            and len(s.targets) == 1
            and isinstance(s.value, ast.Call)
            and s.value.lineno == edge["call_line"]
            and dotted(s.value.func) == edge["expression"]
        ),
        None,
    )
    if assign is None:
        return
    _, stable, local = bindings(test, tp)
    dest = assign.targets[0]
    queries = []
    if isinstance(dest, ast.Name) and dest.id in stable and "any" not in local:
        for line, msg in asserted_results(test, dest.id):
            queries.append((line, msg, None, None))
    defs = None
    if (
        isinstance(dest, ast.Tuple)
        and imports.get("pytest") == "pytest"
        and "pytest" not in local
    ):
        for call, exc, msg in asserted_messages(test):
            receiver, _, method = dotted(call.func).partition(".")
            for slot, target in enumerate(dest.elts):
                if (
                    dotted(target) != receiver
                    or receiver not in stable
                    or not method
                    or "." in method
                ):
                    continue
                defs = definitions(module, ip)
                owner = next(
                    (k for k, v in defs.items() if v.lineno == edge["definition_line"]),
                    None,
                )
                if not owner:
                    continue
                starts = set()
                for ret in local_nodes(defs[owner]):
                    if (
                        isinstance(ret, ast.Return)
                        and isinstance(ret.value, ast.Tuple)
                        and len(ret.value.elts) == len(dest.elts)
                    ):
                        item = ret.value.elts[slot]
                        if isinstance(item, ast.Call):
                            starts.add(dotted(item.func) + "." + method)
                queries.append((call.lineno, msg, exc, starts))
    for line, msg, exc, starts in queries:
        if line <= assign.end_lineno:
            continue
        words = tokens(msg + " " + test.name) | set(
            re.findall(r"\b[a-zA-Z]{2}\b", msg.replace("_", " ").lower())
        )
        overlap = words & question
        if len(overlap) < 2:
            continue
        if defs is None:
            defs = definitions(module, ip)
        if starts is None:
            starts = [k for k, v in defs.items() if v.lineno == edge["definition_line"]]
        found = diagnostic_path(module, defs, starts, msg, exc)
        if found:
            guard, route = found
            proof = dict(
                assertion_line=line,
                guard_line=guard,
                message=msg,
                candidate_route=list(route),
                setup_or_entry_line=edge["call_line"],
                target_path=str(ip),
                test_path=str(tp),
            )
            yield (
                len(overlap),
                (
                    os.fsencode(tp),
                    test_oid,
                    "text",
                    test.name,
                    line,
                    line,
                    testlines[line - 1],
                ),
                (
                    os.fsencode(ip),
                    impl_oid,
                    "text",
                    route[-1],
                    guard,
                    guard,
                    implines[guard - 1],
                ),
                proof,
            )


def select_assertion(sources, pair, rows, question, hints):
    if pair:
        edges = [pair[2]]
    elif any(len(h) == 2 for h in hints):
        # Short identifiers are excluded by the ordinary call scorer. Only
        # admit the wider lexical shortlist if an assertion independently agrees.
        shortlist = []
        for row in rows[:16]:
            if not PurePosixPath(os.fsdecode(row[0])).name.startswith("test_"):
                continue
            literals = re.findall(r"""['"]([^'"\n]+)['"]""", row[6])
            if any(
                hints & set(re.findall(r"[^\W_]+", literal.lower()))
                and tokens(literal) & question
                for literal in literals
            ):
                shortlist.append(row)
        edges = [
            e for _, _, _, e in pair_candidates(sources, shortlist, question, set())
        ]
    else:
        return None
    unique = {
        (e["test_path"], e["call_line"], e["target_path"], e["definition_line"]): e
        for e in edges
    }
    proofs = {}
    for edge in unique.values():
        for score, test, guard, trace in assertion_candidates(
            sources, edge, question | hints
        ):
            proofs[(test[0], test[4], guard[0], guard[4])] = (score, test, guard, trace)
    ordered = sorted(proofs.values(), key=lambda match: -match[0])
    if ordered and (len(ordered) == 1 or ordered[0][0] > ordered[1][0]):
        return ordered[0][1:]
    return None


def matching_raise(node, exception, prefix, delimiter):
    if not isinstance(node, ast.Raise) or not isinstance(node.exc, ast.Call):
        return False
    if dotted(node.exc.func) != exception or len(node.exc.args) != 1:
        return False
    arg = node.exc.args[0]
    if not isinstance(arg, ast.JoinedStr) or len(arg.values) < 3:
        return False
    first, slot, suffix = arg.values[:3]
    return (isinstance(first, ast.Constant) and first.value == prefix
            and isinstance(slot, ast.FormattedValue) and isinstance(suffix, ast.Constant)
            and suffix.value.startswith(delimiter))


def constructor_diagnostic(sources, pair, question, lookup):
    """Retrieve candidates by exception text without claiming a call path."""
    edge = pair[2]
    tp, ip = (PurePosixPath(edge[k]) for k in ("test_path", "target_path"))
    module = sources.load(ip)
    owner = next((cls.name for cls in module[2].body if isinstance(cls, ast.ClassDef)
                  and any(getattr(fn, "lineno", None) == edge["definition_line"] for fn in cls.body)), None)
    return constructor_from_owner(sources,tp,ip,owner,question,lookup)


def constructor_from_owner(sources,tp,ip,owner,question,lookup):
    test_oid, lines, tests, imports, _, _ = sources.load(tp)
    module = sources.load(ip)
    if imports.get("pytest") != "pytest":
        return None
    constructors = {name for name, target in imports.items()
                    if owner and target == ".".join((*ip.with_suffix("").parts, owner))}
    if not constructors:
        return None
    packages = {v.split(".")[0] for v in module[3].values()} | {ip.parts[0]}
    matches = {}
    for test in tests.body:
        if not isinstance(test, ast.FunctionDef) or not test.name.startswith("test_"):
            continue
        if len(tokens(str(tp) + " " + test.name) & question) < 2:
            continue
        for call, exc, msg in asserted_messages(test, lines=lines, quoted=True):
            name = dotted(call.func)
            if name not in constructors or {name, exc, "pytest"} & bindings(test, tp)[2]:
                continue
            parts = re.fullmatch(r"([\w -]+) (['\"])([\w -]+)\2", msg)
            subject = tokens(test.name) - {"test", "fail", "fails", "error", "exception", "raise", "raises"}
            asks_exception = "exception" in question and bool(subject & question)
            if not parts or len(tokens(parts[1])) < 2 or not (tokens(parts[1]) & question or asks_exception):
                continue
            candidates = lookup(f'body : "{parts[1]}" AND body : "{exc}"')
            if len(candidates) >= 9:
                return None
            for row in candidates:
                path = PurePosixPath(os.fsdecode(row[0]))
                if path.suffix != ".py" or path.parts[0] not in packages or "tests" in path.parts:
                    continue
                src = sources.load(path)
                if not src:
                    continue
                for node in ast.walk(src[2]):
                    if not (row[4] <= getattr(node, "lineno", 0) <= row[5]
                            and matching_raise(node, exc, parts[1] + " " + parts[2], parts[2])):
                        continue
                    n = node.lineno
                    assertion_line = next(b.items[0].context_expr.lineno for b in local_nodes(test)
                                          if isinstance(b,ast.With) and len(b.body)==1 and getattr(b.body[0],"value",None) is call)
                    trace = dict(kind="constructor_diagnostic", assertion_line=assertion_line, guard_line=n,
                                 message=msg, target_path=str(path), test_path=str(tp))
                    matches[(tp, call.lineno, path, n)] = (
                        (os.fsencode(tp), test_oid, "text", test.name, assertion_line, call.end_lineno, "\n".join(lines[assertion_line-1:call.end_lineno])),
                        (*row[:4], n, n, src[1][n-1]), trace)
    return next(iter(matches.values())) if len(matches) == 1 else None


def refine_unlinked(sources, rows, question):
    """Refine candidate excerpts within the lexical shortlist, without asserting dispatch."""
    if len(rows) < 2:
        return rows
    test_row = rows[0]
    path = PurePosixPath(os.fsdecode(test_row[0]))
    if not path.name.startswith("test_") or not test_row[3].startswith("test_"):
        return rows
    source = sources.load(path)
    if not source:
        return rows
    _, lines, tree, imports, _, _ = source
    test = next((f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == test_row[3]
                 and f.lineno <= test_row[4] <= f.end_lineno), None)
    if not test:
        return rows

    if rows[1][0] == test_row[0] and imports.get("pytest") == "pytest":
        local = bindings(test, path)[2]
        for call, exc, msg in asserted_messages(test, lines=lines):
            name = dotted(call.func)
            if not (test_row[4] <= call.lineno <= test_row[5] and name in imports
                    and not {name, "pytest", exc} & local and tokens(msg) & question):
                continue
            guard = shortlisted_raise(sources, rows[:12], imports[name], exc, msg)
            if guard:
                return [test_row, guard, *rows[1:]]

    if question & {"compare", "comparison", "equal", "parity"} and rows[1][0] != test_row[0]:
        # A setup chunk can rank above the assertion in the same test. Select
        # only a comparison already present in another shortlisted passage.
        for node in local_nodes(test):
            if not isinstance(node, ast.Call) or dotted(node.func).split(".")[-1] not in {
                "assert_close", "assert_equal", "assert_allclose", "assert_array_equal"
            }:
                continue
            n = node.lineno
            if any(r[0] == test_row[0] and r[3] == test.name and r[4] <= n <= r[5] for r in rows[:12]):
                anchor = (*test_row[:4], n, n, lines[n-1])
                return [anchor, *rows[1:]]
    return rows

def shortlisted_raise(sources, rows, target, exception, message):
    module, _, symbol = target.rpartition(".")
    stem = module.replace(".", "/")
    paths = {os.fsencode(stem + ".py"), os.fsencode(stem + "/__init__.py")}
    matches = set()
    for row in rows:
        if row[2] != "text" or row[0] not in paths or message not in row[6]:
            continue
        if row[3].split(".")[0] != symbol:
            continue
        path = PurePosixPath(os.fsdecode(row[0]))
        source = sources.load(path)
        if not source:
            continue
        funcs = [f for f in source[2].body if isinstance(f, ast.FunctionDef) and f.name == symbol]
        if len(funcs) != 1:
            continue
        nodes = list(local_nodes(funcs[0]))
        invoked = {dotted(n.func) for n in nodes if isinstance(n, ast.Call)}
        for helper in funcs[0].body:
            if isinstance(helper, ast.FunctionDef) and helper.name in invoked:
                nodes.extend(local_nodes(helper))
        for node in nodes:
            if not isinstance(node, ast.Raise) or not row[4] <= node.lineno <= row[5]:
                continue
            if not isinstance(node.exc, ast.Call) or dotted(node.exc.func) != exception:
                continue
            if any(isinstance(lit, ast.Constant) and isinstance(lit.value, str) and message in lit.value
                   for arg in node.exc.args for lit in ast.walk(arg)):
                n = node.lineno
                matches.add((*row[:4], n, n, source[1][n-1]))
    return next(iter(matches)) if len(matches) == 1 else None
