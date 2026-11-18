"""Collect state assertions and diagnostics in the package used by their test."""

import ast
import json
from collections import Counter
import os
from pathlib import PurePosixPath
import re

from .pairing import dotted, local_nodes, tokens


def state_candidates(sources, question, match, lookup):
    if not re.search(r"\b(?:depend\w*|downstream|workflow|state)\b", question, re.I):
        return None
    words = tokens(question)
    states = {
        s
        for s, pattern in [
            ("blocked", r"block(?:ed|s|ing)?"),
            ("failed", r"fail(?:ed|s|ing)?"),
            ("cancelled", r"cancel(?:led|s|ling)?"),
            ("skipped", r"skip(?:ped|s|ping)?"),
        ]
        if re.search(r"\b" + pattern + r"\b", question, re.I)
    }
    if len(states) != 1:
        return None
    state = next(iter(states))
    json_failure = "json" in words and bool(words & {"unreadable", "invalid", "malformed", "corrupt"})
    hits = lookup(f'path : tests AND body : "{state}" AND ({match})', 12)
    matches = []
    for row in hits:
        path = PurePosixPath(os.fsdecode(row[0]))
        if path.suffix != ".py" or not path.name.startswith("test_"):
            continue
        src = sources.load(path)
        if not src:
            continue
        fn = next(
            (f for f in src[2].body if isinstance(f, ast.FunctionDef) and f.name == row[3]),
            None,
        )
        if not fn:
            continue
        subject = tokens(fn.name) & words - {
            "fail",
            "failed",
            "block",
            "blocked",
            "state",
            "the",
            "and",
            "test",
        }
        nodes = list(local_nodes(fn))
        invalid_json_fixture = False
        if json_failure:
            for node in nodes:
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "write_text" and node.args
                        and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
                        and len(node.args[0].value) < 65536):
                    continue
                try:
                    json.loads(node.args[0].value)
                except json.JSONDecodeError:
                    invalid_json_fixture = True
        if invalid_json_fixture:
            subject = {"json"}
        if not subject:
            continue
        checks = [
            n
            for n in nodes
            if isinstance(n, ast.Assert)
            and row[4] <= n.lineno <= row[5]
            and isinstance(n.test, ast.Compare)
            and len(n.test.ops) == 1
            and isinstance(n.test.ops[0], (ast.Is, ast.Eq))
            and isinstance(n.test.left, ast.Attribute)
            and n.test.left.attr == "state"
            and dotted(n.test.comparators[0]).split(".")[-1].lower() == state
        ]
        if len(checks) != 1:
            continue
        used = {n.id for n in nodes if isinstance(n, ast.Name)}
        pkgs = Counter(".".join(src[3][v].split(".")[:-2]) for v in used & src[3].keys())
        pkgs.pop("", None)
        if not pkgs:
            continue
        pkg, count = pkgs.most_common(1)[0]
        if (
            count < 2
            or list(pkgs.values()).count(count) != 1
            or not all(s.isidentifier() for s in pkg.split("."))
        ):
            continue
        matches.append((len(subject), row, checks[0], pkg, subject, src))
    if not matches:
        return None
    matches.sort(key=lambda m: -m[0])
    score, row, check, pkg, subject, src = matches[0]
    if any(
        other[0] == score and (other[1][0], other[2].lineno, other[3]) != (row[0], check.lineno, pkg)
        for other in matches[1:]
    ):
        return None
    key = " OR ".join(f'"{t}"' for t in sorted(subject))
    guards = lookup(f'path : "{pkg}" AND body : ({key}) AND ({match})', 12)
    found = {}
    syntax = {}
    for guard in guards:
        path = PurePosixPath(os.fsdecode(guard[0]))
        if path.suffix != ".py" or not str(path).startswith(pkg.replace(".", "/") + "/"):
            continue
        if path not in syntax:
            module = sources.load(path)
            syntax[path] = (
                ([n for n in ast.walk(module[2]) if isinstance(n, (ast.Expr, ast.Raise))], module[1])
                if module
                else ([], [])
            )
        nodes, lines = syntax[path]
        module = sources.load(path)
        decode_lines = set()
        if json_failure and subject == {"json"} and module:
            for handler in ast.walk(module[2]):
                if (isinstance(handler, ast.ExceptHandler) and dotted(handler.type) == "json.JSONDecodeError"
                        and module[3].get("json") == "json"):
                    decode_lines.update(n.lineno for child in handler.body for n in ast.walk(child)
                                        if isinstance(n, (ast.Expr, ast.Raise)))
        for stmt in nodes:
            i = stmt.lineno
            if not guard[4] <= i <= guard[5]:
                continue
            line = lines[i - 1]
            if isinstance(stmt, ast.Raise):
                value = stmt.exc
            elif (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Call)
                and dotted(stmt.value.func).endswith(".append")
            ):
                value = stmt.value
            else:
                continue
            if not isinstance(value, ast.Call):
                continue
            for arg in value.args:
                content = set().union(
                    *(
                        tokens(n.value)
                        for n in ast.walk(arg)
                        if isinstance(n, ast.Constant) and isinstance(n.value, str)
                    )
                )
                common = words & content
                if subject == {"json"}:
                    if i not in decode_lines:
                        continue
                elif not common & subject or len(common) < 2:
                    continue
                hit = (*guard[:4], i, i, line)
                found[hit] = len(common)
    order = sorted(found, key=found.get, reverse=True)
    if not order or (len(order) > 1 and found[order[0]] == found[order[1]]):
        return None
    i = check.lineno
    return [(*row[:4], i, i, src[1][i - 1]), order[0]]
