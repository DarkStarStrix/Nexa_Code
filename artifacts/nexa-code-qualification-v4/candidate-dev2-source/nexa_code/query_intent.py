"""Separate source-navigation intent from claims requiring behavioral proof."""

import ast
import re

IDENTIFIER = re.compile(
    r"`([^`]+)`|\b[A-Za-z_]\w*(?:\.\w+)+\b|\b(?:[A-Za-z]\w*_\w+|_[A-Za-z]\w*)\b|\b[A-Z][a-z]+[A-Z]\w*\b"
)


def identifiers(text):
    return [m.group(1) or m.group(0) for m in IDENTIFIER.finditer(text)]


def operation_prose(text):
    # Names and field values are subjects, not verbs in the user's request.
    return IDENTIFIER.sub(" ", text)


def strong_identifier(name, question):
    return "_" in name or "." in name or "`" + name + "`" in question


def intent(question):
    # Requests for an evidence argument carry proof obligations even when the
    # author says "unit evidence" rather than naming a test explicitly.
    argument_claim = any(
        not re.search(
            r"\b(?:default|keyword|positional|optional|required|function|method|constructor)\s+$",
            question[: match.start()],
            re.I,
        )
        for match in re.finditer(
            r"\bargument\s+that\b|\b(?:source(?:/test)?|test|behavioral|formal|correctness|proof)\s+argument\s+for\b",
            question,
            re.I,
        )
    )
    if re.search(r"\bevidence\s+(?:that|for)\b", question, re.I) or argument_claim:
        return "proof"
    if re.search(
        r"\b(?:proof|prov(?:e[sd]?|ing)|guarantee\w*|certif\w*|demonstrat\w*|tested)\b",
        question,
        re.I,
    ):
        return "proof"
    test = re.search(r"\b(?:tests?|regressions?|assertions?)\b", question, re.I)
    if not test:
        return "source"
    # Ambiguous test/behavior relationships retain the conservative proof route.
    if re.search(r"\b(?:checks?|verif\w*|ensur\w*|establish\w*)\b", question, re.I):
        return "proof"
    discovery = re.search(r"\b(?:find|locate|list|show)\b", question, re.I)
    if discovery and re.search(r"\btests?\b", question, re.I):
        if re.search(r"\b(?:implementation|production)\b", question, re.I):
            return "source_and_tests"
        return "test_source"
    return "proof"


def structural_operations(node, local_nodes, dotted):
    """Recognize executable computation and saved-state restoration idioms."""
    ops = set()
    if any(isinstance(n, ast.BinOp) for n in local_nodes(node)):
        ops.add("compute")
    saved = set()
    for stmt in node.body:
        if (
            isinstance(stmt, (ast.Assign, ast.AnnAssign))
            and stmt.value is not None
            and any(
                isinstance(value, (ast.Call, ast.Attribute, ast.Subscript))
                for value in ast.walk(stmt.value)
            )
        ):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            saved.update(
                n.id
                for target in targets
                for n in ast.walk(target)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
            )
        if not isinstance(stmt, ast.Try) or not stmt.finalbody:
            continue
        for final in stmt.finalbody:
            for n in ast.walk(final):
                if isinstance(n, ast.Call):
                    action = dotted(n.func).rsplit(".", 1)[-1]
                    if action.startswith(
                        ("set_", "reset_", "use_", "restore_")
                    ) and any(
                        isinstance(arg, ast.Name) and arg.id in saved
                        for value in [*n.args, *(kw.value for kw in n.keywords)]
                        for arg in ast.walk(value)
                    ):
                        ops.add("load")
                if (
                    isinstance(n, (ast.Assign, ast.AnnAssign))
                    and n.value is not None
                    and any(
                        isinstance(value, ast.Name) and value.id in saved
                        for value in ast.walk(n.value)
                    )
                ):
                    ops.add("load")
    return ops


def referenced_imports(tree, node, local_nodes):
    aliases = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            aliases.update(
                (a.asname or a.name.split(".")[0], a.name) for a in stmt.names
            )
        elif isinstance(stmt, ast.ImportFrom) and stmt.module:
            aliases.update(
                (a.asname or a.name, stmt.module + "." + a.name)
                for a in stmt.names
                if a.name != "*"
            )
    loaded = {
        n.id
        for n in local_nodes(node)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
    }
    return " ".join(aliases[name] for name in loaded & aliases.keys())


def symbol_clause(question, symbol):
    """Bind operation words to the named subject's conjunct, not every subject."""
    if len(set(identifiers(question))) <= 1:
        return question
    if ":" in question and len(identifiers(question.split(":", 1)[0])) > 1:
        return question
    clauses = re.split(
        r"\b(?:and|also|plus|alongside|as well as|together with)\b|;",
        question,
        flags=re.I,
    )
    matches = [part for part in clauses if symbol in identifiers(part)]
    return " ".join(matches) if matches else question
