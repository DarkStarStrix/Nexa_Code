"""Conservative checks for explicit actions contradicted by selected candidates."""

import ast
import os
from pathlib import PurePosixPath
import re

from .pairing import dotted, tokens, local_nodes


def unsupported_action(sources, rows, question):
    unit_norm = (re.search(r"\bnormaliz\w*\b", question, re.I)
                 and re.search(r"\bunit\s+(?:norm|length)\b", question, re.I)
                 and not re.search(r"\b(?:not|never|without)\b", question, re.I))
    if unit_norm:
        established = False
        inspected = False
        for row in rows[:2]:
            path = PurePosixPath(os.fsdecode(row[0]))
            if path.suffix != ".py" or path.name.startswith("test_") or "tests" in path.parts:
                continue
            src = sources.load(path)
            if not src:
                continue
            fns = [n for n in ast.walk(src[2]) if isinstance(n, ast.FunctionDef)
                   and n.lineno <= row[4] <= n.end_lineno]
            if not fns:
                continue
            inspected = True
            fn = min(fns, key=lambda n:n.end_lineno-n.lineno)
            calls = [dotted(n.func).rsplit(".",1)[-1] for n in local_nodes(fn) if isinstance(n,ast.Call)]
            norm_calls = {"norm", "vector_norm", "linalg_norm"}
            norm_values = {n.targets[0].id for n in local_nodes(fn) if isinstance(n, ast.Assign)
                           and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                           and isinstance(n.value, ast.Call) and dotted(n.value.func).rsplit(".",1)[-1] in norm_calls}
            divides_by_norm = any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div)
                                  and any((isinstance(v, ast.Name) and v.id in norm_values)
                                          or (isinstance(v, ast.Call) and dotted(v.func).rsplit(".",1)[-1] in norm_calls)
                                          for v in ast.walk(n.right)) for n in local_nodes(fn))
            established |= any("normaliz" in name for name in calls) or divides_by_norm
        if inspected and not established:
            return "The selected callable does not establish the requested unit normalization. Generating variants alone is insufficient."

    removal_claim = re.search(r"\bby\s+(?:deleting|removing|pruning)\b", question, re.I)
    if removal_claim and not re.search(r"\b(?:not|never)\s+by\b", question, re.I):
        paths = [PurePosixPath(os.fsdecode(row[0])) for row in rows[:2]]
        if paths and all(path.name.startswith("test_") or "tests" in path.parts for path in paths):
            return "Test-only candidates do not establish the requested implementation removal operation."
        for row in rows[:2]:
            path = PurePosixPath(os.fsdecode(row[0]))
            if path.suffix != ".py" or path.name.startswith("test_") or "tests" in path.parts:
                continue
            src = sources.load(path)
            if not src:
                continue
            fns = [n for n in ast.walk(src[2]) if isinstance(n, ast.FunctionDef)
                   and n.lineno <= row[4] <= n.end_lineno]
            if not fns:
                continue
            fn = min(fns, key=lambda n: n.end_lineno - n.lineno)
            object_clause = re.split(r"\b(?:automatically|when|if|before|after)\b", question[removal_claim.end():], maxsplit=1, flags=re.I)[0]
            objects = tokens(object_clause) & tokens("imports checkpoints files directories artifacts records rows")
            deletions = [n for n in local_nodes(fn) if isinstance(n, ast.Call) and
                         (dotted(n.func).rsplit(".", 1)[-1] in {"unlink", "rmtree"}
                          or dotted(n.func).rsplit(".", 1)[-1].startswith(("delete", "remove", "prune")))]
            operands = " ".join(ast.unparse(arg) for call in deletions for arg in (*call.args, *(k.value for k in call.keywords)))
            if objects and not objects <= tokens(operands):
                return "The selected callable does not establish removal of the requested object. An unrelated removal operation is insufficient."
            calls = [dotted(n.func).rsplit(".", 1)[-1] for n in local_nodes(fn) if isinstance(n, ast.Call)]
            if not any(name in {"unlink", "rmtree"} or name.startswith(("delete", "remove", "prune")) for name in calls):
                return "The selected callable does not establish the requested removal operation. Related preconditions or diagnostics are insufficient."
    requested_write = re.search(
        r"\b(?:reset\w*|restart\w*|renew\w*|refresh\w*)\s+(?:the\s+)?([a-z ]+?)(?=\s+(?:on|after|before|when|so|for|to)\b|[?.]|$)", question, re.I)
    if requested_write:
        requested = tokens(requested_write[1])
        for row in rows[:2]:
            method = row[3].rsplit(".", 1)[-1]
            if not method or not re.search(r"\b" + re.escape(method) + r"(?:\s+branch)?\s*$", question[:requested_write.start()], re.I):
                continue
            src = sources.load(PurePosixPath(os.fsdecode(row[0])))
            if not src:
                continue
            methods = [n for n in ast.walk(src[2]) if isinstance(n,ast.FunctionDef)
                       and n.name == method and n.lineno <= row[4] <= n.end_lineno]
            if len(methods) != 1:
                continue
            writes = []
            for node in local_nodes(methods[0]):
                if isinstance(node,(ast.Assign,ast.AnnAssign,ast.AugAssign)):
                    writes.extend(node.targets if isinstance(node,ast.Assign) else [node.target])
            if not any(isinstance(target,(ast.Attribute,ast.Subscript))
                       and tokens(ast.unparse(target)) & requested for target in writes):
                return "The selected method does not establish the requested state write. Related reads or ordering operations are insufficient."
    evidence = tokens(" ".join(row[6] + " " + row[3] for row in rows[:2]))
    replacement = re.search(
        r"\baccept\w*\s+(?:a|an)\s+([a-z ]+?)\s+instead of\b", question, re.I
    )
    destination = re.search(
        r"\bsend\w*\b.*?\bto\s+(?:a|an)\s+([a-z ]+)[?.]?$", question, re.I
    )
    for requirement in (replacement, destination):
        if requirement:
            needed = tokens(requirement[1]) - {"the", "and"}
            if needed and not needed <= evidence:
                return "The selected passages do not establish the requested replacement or destination."
    requested = re.search(
        r"\b(queue|queues|send|sends|open|opens)\s+(?:a|an)\s+"
        r"([a-z]+(?:\s+[a-z]+){0,2}?)(?=\s+(?:when|for|after|before|to)\b|[?.]|$)",
        question,
        re.I,
    )
    if requested:
        action, subject = requested.groups()
        needed = tokens(subject)
        evidence = tokens(" ".join(row[6] + " " + row[3] for row in rows[:2]))
        if needed and not needed <= evidence:
            return "The selected passages do not establish the requested action and its object."
    follows = re.search(
        r"\b(?:follows?|traverses?)\s+(?:file\s+)?symlinks?\b", question, re.I
    )
    if not follows or re.search(
        r"\b(?:not|never|refuse\w*|reject\w*|prevent\w*)\b", question, re.I
    ):
        return None
    for row in rows[:2]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if path.suffix != ".py" or path.name.startswith("test_"):
            continue
        src = sources.load(path)
        if not src:
            continue
        for node in ast.walk(src[2]):
            if not isinstance(node, ast.If) or not row[4] <= node.lineno <= row[5]:
                continue
            terms = (
                node.test.values
                if isinstance(node.test, ast.BoolOp)
                and isinstance(node.test.op, ast.Or)
                else [node.test]
            )
            if (
                any(
                    isinstance(term, ast.Call)
                    and dotted(term.func).endswith(".is_symlink")
                    for term in terms
                )
                and len(node.body) == 1
                and isinstance(node.body[0], ast.Continue)
            ):
                return "The candidate skips symlinks; it does not establish the requested traversal."
    return None
