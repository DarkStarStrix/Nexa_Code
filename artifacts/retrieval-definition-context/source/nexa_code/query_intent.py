"""Separate source-navigation intent from claims requiring behavioral proof."""

import ast
import re

IDENTIFIER = re.compile(
    r"`([^`]+)`|\b[A-Za-z_]\w*(?:\.\w+)+\b|\b(?:[A-Za-z]\w*_\w+|_[A-Za-z]\w*)\b|\b[A-Z][a-z]+[A-Z]\w*\b"
)
TRAILING_PURPOSE = re.compile(
    r",?\s+so\s+(?:that\s+)?(?:I|we)\s+can\s+(?P<context>[^,;?.!\r\n]+)[.?!]?\s*$",
    re.I,
)
_QUOTED = re.compile(r'''\x60[^\x60]*\x60|"[^"]*"|(?<!\w)'[^'\r\n]*'(?!\w)''')
_SUBJECT_AMBIGUITY = re.compile(
    r"\b(?:(?:i|we)\s+(?:could|may|might)\s+mean"
    r"|without\s+(?:assuming|guessing)\s+(?:whether|if)\s+(?:i|we)\s+mean"
    r"|(?:i|we)\s+(?:cannot|can['’]t|do\s+not|don['’]t)\s+(?:tell|know|decide)"
    r"\s+(?:whether|if)\s+(?:i|we)\s+mean"
    r"|(?:i|we)(?:\s+(?:am|are)|['’](?:m|re))\s+(?:not\s+sure|unsure)"
    r"\s+(?:whether|if)\s+(?:i|we)\s+mean)\b[^?!;]*\bor\b"
    r"|\b(?:i|we)\s+mean\s+one\s+of\b[^?!;]*\bor\b[^?!;]*?"
    r"\bbut\s+(?:(?:i|we)\s+)?(?:cannot|can['’]t|do\s+not|don['’]t)"
    r"\s+(?:tell|know|decide)\s+which\b",
    re.I,
)


def unresolved_subject(question):
    """Detect a caller's explicit uncertainty about the intended subject."""
    return _SUBJECT_AMBIGUITY.search(_QUOTED.sub(" ", question)) is not None


def identifiers(text):
    return [m.group(1) or m.group(0) for m in IDENTIFIER.finditer(text)]


def operation_prose(text):
    # Names and field values are subjects, not verbs in the user's request.
    prose = IDENTIFIER.sub(" ", text)
    # In "a set of values", set names a collection instead of an update.
    prose = re.sub(r"\b(?:a|an|the|this|that)\s+set\s+of\b", " ", prose, flags=re.I)
    # A collection in a membership phrase may also have modifiers.
    return re.sub(
        r"(\b(?:in|to|from|of|within)\s+(?:a|an|the|this|that)\s+"
        r"(?:[A-Za-z-]+\s+){0,3})sets?\b(?=\s*(?:[.?!,;]|$|\b(?:of|for|when|before|after)\b))",
        r"\1", prose, flags=re.I,
    )


def split_trailing_purpose(question):
    """Keep the requested action separate from a final explanation of why."""
    purpose = TRAILING_PURPOSE.search(question)
    if purpose and question.count("`", 0, purpose.start()) % 2 == 0:
        return question[:purpose.start()].rstrip(), purpose["context"]
    return question, ""


def strong_identifier(name, question):
    return "_" in name or "." in name or "`" + name + "`" in question


def intent(question):
    named_subjects = identifiers(question)
    named_tests = any(
        part.startswith("test_")
        for name in named_subjects
        for part in name.split(".")
    )
    question = operation_prose(question)
    if re.search(r"\band\s+tested\b", question, re.I):
        return "proof"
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
        r"\b(?:proof|prov(?:e[sd]?|ing)|guarantee\w*|certif\w*|demonstrat\w*)\b",
        question,
        re.I,
    ):
        return "proof"
    # Statistical tests are production algorithms. An explicit software test
    # elsewhere in the request still carries the usual proof obligations.
    test_question = re.sub(r"\b(?:significance|hypothesis|goodness[- ]of[- ]fit)\s+tests?\b",
                           "statistical procedure", question, flags=re.I)
    test = re.search(r"\b(?:tests?|regressions?|assertions?)\b", test_question, re.I)
    test_reference = test or named_tests
    if re.search(
        r"\b(?:implementation|production code|source(?: code)?|code)\s+(?:and|plus)\s+(?:(?:a|the)\s+)?"
        r"(?:(?:regression|test)\s+assertions?\s+(?:for|that)|"
        r"(?:[\w-]+\s+){0,2}tests?\s+(?:that|where|show(?:s|ing)(?!\s+(?:how|where)\b)|"
        r"establish(?:es|ing)?\s+(?:that|whether)|"
        r"for\s+(?:accepting|rejecting|raising|returning|preventing|preserving|retaining|refusing)))\b",
        question,
        re.I,
    ):
        return "proof"
    if test_reference and re.search(r"\bshow\s+(?:(?:me|us)\s+)?that\b", question, re.I):
        return "proof"
    if test_reference and re.search(
        r"\band\s+(?:verify|check|judge|determine|establish|assess|confirm|ensure|validate|make\s+sure)\b",
        question,
        re.I,
    ):
        return "proof"
    if test_reference and re.search(
        r"(?:^|[;?,.!]\s*|\band\s+)(?:does|do|can|could|will|would|is|are)\b|\band\s+(?:(?:tell|show)\s+(?:me|us)\s+(?:if|whether)|confirm\b)",
        question,
        re.I,
    ):
        return "proof"
    if test_reference and re.search(
        r"\bwhether\b|\band\s+(?:verify|check|judge|determine|establish|assess)\s+(?:if|that)\b",
        question,
        re.I,
    ):
        return "proof"
    # Locating an artifact is a different contract from judging its behavior.
    # These source routes never publish a verified test/implementation link.
    locate = re.search(r"\b(?:find|locate|list|show)\b", question, re.I)
    identify = re.search(
        r"^\s*(?:which|what)\s+(?:\w+\s+){0,4}(?:tests?|regressions?|assertions?)\b",
        test_question,
        re.I,
    )
    where = re.search(r"^\s*where\b", question, re.I)
    if (where and any("_" in name for name in named_subjects)
            and re.search(r"^\s*where\s+(?:is|are)\b.*\bexercised\b", question, re.I)):
        return "test_source"
    assertion_location = where and re.search(
        r"\b(?:asserted|assertions?|tested)\b", question, re.I
    )
    if (test_reference and (locate or identify or where)) or assertion_location:
        return (
            "source_and_tests"
            if re.search(r"\b(?:implementation|production)\b", question, re.I)
            else "test_source"
        )
    if re.search(r"\btested\b", question, re.I):
        return "proof"
    # Ambiguous test/behavior relationships retain the conservative proof route.
    return "proof" if test_reference else "source"


def structural_operations(node, local_nodes, dotted, wanted):
    """Recognize executable computation and saved-state restoration idioms."""
    ops = set()
    if "compute" in wanted and any(isinstance(n, ast.BinOp) for n in local_nodes(node)):
        ops.add("compute")
    if "load" not in wanted:
        return ops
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


def source_import_aliases(tree):
    aliases = getattr(tree, "_source_import_aliases", None)
    if aliases is None:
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
        # Only memoize trees owned by a verified source file.
        if hasattr(tree, "_indexed_nodes") and len(aliases) <= 256:
            tree._source_import_aliases = aliases
    return aliases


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
