"""Bounded candidate retrieval for Python negative tests calling a PyO3 extension."""

import ast
import os
from pathlib import PurePosixPath
import re

from .pairing import bindings, dotted, tokens


def negative_calls(sources, rows, question, load_python=None):
    for row in rows[:6]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if not path.name.startswith("test_") or path.suffix != ".py" or "raises" not in row[6]:
            continue
        source = (load_python or sources.load)(path)
        if not source or source[0] != row[1] or source[3].get("pytest") != "pytest":
            continue
        _, _, tree, _, stable, _ = source
        aliases = {}
        for stmt in tree.body:
            if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
                continue
            name, value = dotted(stmt.targets[0]), stmt.value
            if (
                name in stable
                and isinstance(value, ast.Call)
                and dotted(value.func) == "pytest.importorskip"
                and value.args
                and isinstance(value.args[0], ast.Constant)
                and isinstance(value.args[0].value, str)
                and value.args[0].value.isidentifier()
            ):
                aliases[name] = value.args[0].value
        for test in tree.body:
            if not isinstance(test, ast.FunctionDef) or test.name != row[3]:
                continue
            local = bindings(test, path)[2]
            for block in test.body:
                if not isinstance(block, ast.With) or len(block.items) != 1 or len(block.body) != 1:
                    continue
                ctx = block.items[0].context_expr
                call = getattr(block.body[0], "value", None)
                if not (
                    isinstance(ctx, ast.Call)
                    and dotted(ctx.func) == "pytest.raises"
                    and isinstance(call, ast.Call)
                    and row[4] <= call.lineno <= row[5]
                ):
                    continue
                alias, _, fn = dotted(call.func).partition(".")
                if alias not in aliases or alias in local or "pytest" in local or not fn.isidentifier():
                    continue
                msg = next((kw.value for kw in ctx.keywords if kw.arg == "match"), None)
                if (
                    not isinstance(msg, ast.Constant)
                    or not isinstance(msg.value, str)
                    or not re.fullmatch(r"[\w -]{3,100}", msg.value)
                ):
                    continue
                if not tokens(test.name) & question:
                    continue
                yield row, aliases[alias], fn, msg.value


def rust_text(sources, path):
    rows = sources.db.execute(
        """SELECT v.oid,s.start,s.body FROM variants v JOIN members m ON m.variant=v.id
           JOIN spans s ON s.key=v.key WHERE m.snapshot=? AND substr(v.path,1,coalesce(?,length(v.path)))=?
           AND v.path=? AND s.kind='text' ORDER BY s.start""",
        (*sources.params, os.fsencode(path)),
    ).fetchall()
    if not rows:
        return None
    return rows[0][0], "\n".join(row[2] for row in rows).split("\n")


def plain_fn(lines, name):
    starts = [
        i
        for i, line in enumerate(lines)
        if re.match(r"^(?:pub(?:\([^)]*\))? )?fn " + re.escape(name) + r"\b", line)
    ]
    if len(starts) != 1:
        return None
    start = starts[0]
    end = next((i for i in range(start + 1, len(lines)) if lines[i] == "}"), None)
    return (start, end) if end is not None else None


def native_candidates(sources, rows, topic, lookup, *, read_rust=None, load_python=None,
                      include_registration=False):
    read = read_rust or (lambda path: rust_text(sources, path))
    for test, module, fn, message in negative_calls(sources, rows, topic, load_python):
        if include_registration and not tokens(message) & topic:
            continue
        registration = lookup(f'path : rs AND body : "wrap_pyfunction" AND body : "{fn}"')
        if len(registration) >= 5:
            return None
        matches = set()
        registrations = set()
        registration_row = None
        for path in {PurePosixPath(os.fsdecode(r[0])) for r in registration}:
            if path.suffix != ".rs":
                continue
            src = read(path)
            if not src:
                continue
            registration_oid, lines = src
            # This recognizer supports plain declarations only. Macro-generated
            # modules, block comments and raw-string examples need a Rust parser.
            if any("/*" in line or re.search(r'\br#+"', line) for line in lines):
                continue
            entry, wrapper = plain_fn(lines, module), plain_fn(lines, fn)
            if not entry or not wrapper or entry[0] < 1 or wrapper[0] < 1:
                continue
            if (
                lines[entry[0] - 1].strip() != "#[pymodule]"
                or lines[wrapper[0] - 1].strip() != "#[pyfunction]"
            ):
                continue
            if not any(
                re.search(r"wrap_pyfunction!\(\s*" + re.escape(fn) + r"\s*,", line)
                for line in lines[entry[0] : entry[1]]
                if not line.lstrip().startswith("//")
            ):
                continue
            registrations.add(path)
            if len(registrations) > 1:
                return None
            if include_registration:
                lo = min(entry[0], wrapper[0]) - 1
                hi = max(entry[1], wrapper[1]) + 1
                registration_row = (os.fsencode(path), registration_oid, "text", fn,
                                    lo + 1, hi, "\n".join(lines[lo:hi]))
            modules = {m[1] for line in lines if (m := re.fullmatch(r"mod (\w+);", line))}
            calls = {
                (m[1], m[2])
                for line in lines[wrapper[0] : wrapper[1]]
                if not line.lstrip().startswith("//")
                for m in re.finditer(r"\b(\w+)::(\w+)\(", line)
                if m[1] in modules
            }
            if len(calls) > 8:
                continue
            for owner, helper in calls:
                target = path.parent / (owner + ".rs")
                body = read(target)
                if not body:
                    continue
                oid, code = body
                region = plain_fn(code, helper)
                if not region:
                    continue
                start, end = region
                messages = [i for i in range(start, end) if message in code[i]]
                if len(messages) != 1:
                    continue
                # A diagnostic constructed in a closure may be used by several guards.
                # Anchor the excerpt on the first nearby error return, keeping it a candidate.
                diagnostic = messages[0]
                anchor = next(
                    (i for i in range(diagnostic, min(end, diagnostic + 12)) if "return Err(" in code[i]),
                    diagnostic,
                )
                stop = min(anchor + 8, end)
                matches.add(
                    (
                        os.fsencode(target),
                        oid,
                        "text",
                        helper,
                        anchor + 1,
                        stop,
                        "\n".join(code[anchor:stop]),
                    )
                )
        if len(matches) == 1:
            guard = next(iter(matches))
            if include_registration:
                return [test, registration_row, guard]
            return [test, guard]
    return None
