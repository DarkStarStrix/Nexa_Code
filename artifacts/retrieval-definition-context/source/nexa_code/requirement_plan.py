"""Match explicit source requirements to executable relationships in one definition."""

import ast
from dataclasses import dataclass
import re

from .branch_witness import statements
from .pairing import dotted


_BOUNDARY = re.compile(
    r'`[^`]*`|"[^"]*"|(?P<boundary>\s*;\s*|,?\s+and\s+(?=(?:where|what|which|how|reject\w*)\b))', re.I,
)

# Each pattern describes an operation relationship, rather than an identifier
# or a repository. The slower AST checks run only on a fully recognized plan.
_PATTERNS = (
    ("precedence", r"\b(?:precedence|prioriti[sz]\w*|take\w*.+?\bover|overrid\w*)\b"),
    ("conditional_delete", r"\b(?:remov\w*|delet\w*|discard\w*|drop\w*)\b.+\b(?:none|null)\b"),
    ("position_restore", r"\b(?:restor\w*|put\w*.+?\bback|reset\w*|rewind\w*)\b.+\b(?:position|offset|cursor)\b"),
    ("input_dispatch", r"\b(?:handle\w*|accept\w*|check\w*|detect\w*)\b.+\b(?:path|filename)s?\b.+\b(?:stream|file.like|file object)\b"),
    ("defaults", r"\b(?:defaults?|fall\w*\s+back|fallback)\b"),
    ("declared_choice", r"\b(?:pick\w*|choos\w*|prefer\w*|us(?:e|es|ing)|respect\w*)\b.+\b(?:declared|explicit|specified)\b"),
    ("chunk_read", r"\bread\w*\b.+\b(?:chunks?|blocks?|batches)\b"),
    ("failure_identity", r"\b(?:report\w*|return\w*|identif\w*)\b.+\b(?:corrupt\w*|fail\w*|damaged|invalid)\b"),
    ("reject", r"\b(?:reject\w*|refus\w*|rais\w*)\b"),
)
_PATTERNS = tuple((name, re.compile(pattern, re.I)) for name, pattern in _PATTERNS)


@dataclass(frozen=True)
class SourceRequirement:
    behavior: str
    prose: str
    terms: frozenset[str]
    literals: frozenset[str]


def compile_plan(question, terms):
    parts = []
    start = 0
    for match in _BOUNDARY.finditer(question):
        if match["boundary"]:
            parts.append(question[start:match.start()])
            start = match.end()
    parts.append(question[start:])
    if not 2 <= len(parts) <= 4:
        return ()
    plan = []
    for part in parts:
        behavior = next((name for name, pattern in _PATTERNS if pattern.search(part)), None)
        if behavior is None:
            return ()
        topics = frozenset(terms(part))
        literals = frozenset(re.findall(r"`([^\s`]+)`|\b([A-Za-z]\w*_[A-Za-z]\w*)\b", part))
        literals = frozenset(a or b for a, b in literals)
        if not topics and not literals:
            return ()
        plan.append(SourceRequirement(behavior, part, topics, literals))
    return tuple(plan)


def active_nodes(statements_):
    for stmt in statements(statements_):
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield stmt
        for field, value in ast.iter_fields(stmt):
            if field in {"body", "orelse", "finalbody", "handlers"} and isinstance(value, list):
                yield from active_nodes(value)
            elif isinstance(value, ast.AST):
                yield from ast.walk(value)
            elif isinstance(value, list):
                for element in value:
                    if isinstance(element, ast.AST):
                        yield from ast.walk(element)


def calls(nodes, name):
    return [n for n in nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and n.func.attr == name]


def directly_open(node, name):
    return (isinstance(node, ast.Call) and dotted(node.func) in {"open", "io.open", "builtins.open"}
            and bool(node.args) and dotted(node.args[0]) == name)


def guarded_returns(nodes):
    for branch in nodes:
        if not isinstance(branch, ast.If) or isinstance(branch.test, ast.Constant):
            continue
        for stmt in statements(branch.body):
            if isinstance(stmt, ast.Return):
                yield branch.test, stmt


def observe(node, wanted):
    """Collect small AST witnesses, each carrying only its predicate and effect."""
    nodes = tuple(active_nodes(node.body))
    result = {w: [] for w in wanted}
    args = {a.arg for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)}
    assignments = [n for n in nodes if isinstance(n, ast.Assign) and len(n.targets) == 1]
    returns = {dotted(n.value) for n in nodes if isinstance(n, ast.Return) and n.value is not None}
    for behavior in wanted:
        hits = result[behavior]
        if behavior == "precedence":
            for assign in assignments:
                target = dotted(assign.targets[0])
                if not target or target not in returns or not isinstance(assign.value, ast.Call):
                    continue
                incoming = {n.id for n in ast.walk(assign.value) if isinstance(n, ast.Name)} & args
                for update in calls(nodes, "update"):
                    if (update.lineno > assign.lineno and dotted(update.func.value) == target
                            and incoming and ({n.id for n in ast.walk(update) if isinstance(n, ast.Name)} & args) - incoming):
                        hits.append((assign, update))
        elif behavior == "conditional_delete":
            for assign in assignments:
                if not isinstance(group := assign.value, ast.ListComp) or len(group.generators) != 1:
                    continue
                gen = group.generators[0]
                if (not isinstance(gen.target, ast.Tuple) or len(gen.target.elts) != 2
                        or not isinstance(gen.iter, ast.Call) or not isinstance(gen.iter.func, ast.Attribute)
                        or gen.iter.func.attr != "items" or len(gen.ifs) != 1):
                    continue
                key, value = map(dotted, gen.target.elts)
                test = gen.ifs[0]
                if not (key and value and dotted(group.elt) == key and isinstance(test, ast.Compare)
                        and dotted(test.left) == value and len(test.ops) == 1 and isinstance(test.ops[0], ast.Is)
                        and isinstance(test.comparators[0], ast.Constant) and test.comparators[0].value is None):
                    continue
                container = dotted(gen.iter.func.value)
                for loop in nodes:
                    if not (container and isinstance(loop, ast.For) and dotted(loop.iter) == dotted(assign.targets[0])
                            and loop.lineno > assign.lineno):
                        continue
                    for delete in statements(loop.body):
                        if isinstance(delete, ast.Delete) and any(
                            isinstance(target, ast.Subscript) and dotted(target.value) == container
                            and dotted(target.slice) == dotted(loop.target) for target in delete.targets
                        ):
                            hits.append((assign, delete))
        elif behavior == "position_restore":
            for assign in assignments:
                if not (isinstance(tell := assign.value, ast.Call) and isinstance(tell.func, ast.Attribute)
                        and tell.func.attr == "tell" and not tell.args and not tell.keywords):
                    continue
                for seek in calls(nodes, "seek"):
                    if (seek.lineno > tell.lineno and dotted(seek.func.value) == dotted(tell.func.value)
                            and seek.args and dotted(seek.args[0]) == dotted(assign.targets[0])):
                        hits.append((assign, seek))
        elif behavior == "input_dispatch":
            for branch in nodes:
                if not (isinstance(branch, ast.If) and isinstance(check := branch.test, ast.Call)
                        and dotted(check.func) == "hasattr" and len(check.args) == 2
                        and dotted(check.args[0]) in args and isinstance(check.args[1], ast.Constant)):
                    continue
                name = dotted(check.args[0])
                if any(directly_open(n, name) for n in active_nodes(branch.orelse)) and any(
                    isinstance(statement, (ast.Assign, ast.Return)) and
                    any(isinstance(n, ast.Call) and any(dotted(a) == name for a in (*n.args, *(kw.value for kw in n.keywords)))
                        for n in ast.walk(statement))
                    for statement in statements(branch.body)
                ):
                    hits.append((branch,))
        elif behavior == "defaults":
            outcomes = [(test, ret) for test, ret in guarded_returns(nodes)
                        if isinstance(ret.value, ast.Constant) and ret.value.value is not None]
            if len({ast.dump(ret.value) for _, ret in outcomes}) >= 2:
                hits.append(tuple(n for pair in outcomes for n in pair))
        elif behavior == "declared_choice":
            for test, ret in guarded_returns(nodes):
                if (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.In)
                        and isinstance(test.left, ast.Constant) and any(
                            isinstance(n, ast.Subscript) and dotted(n.value) == dotted(test.comparators[0])
                            and ast.dump(n.slice) == ast.dump(test.left) for n in ast.walk(ret)
                        )):
                    hits.append((test, ret))
        elif behavior == "chunk_read":
            for loop in nodes:
                if not isinstance(loop, ast.While):
                    continue
                for call in calls(ast.walk(loop.test), "read"):
                    if call.args and (isinstance(call.args[0], ast.Constant) or any(
                        dotted(a.targets[0]) == dotted(call.args[0]) and isinstance(a.value, (ast.Constant, ast.BinOp))
                        and a.lineno < call.lineno for a in assignments
                    )):
                        hits.append((call,))
        elif behavior == "failure_identity":
            for loop in nodes:
                if not isinstance(loop, ast.For):
                    continue
                target = dotted(loop.target)
                for handler in active_nodes(loop.body):
                    if isinstance(handler, ast.ExceptHandler) and handler.type is not None:
                        for stmt in statements(handler.body):
                            if (isinstance(stmt, ast.Return) and target and isinstance(stmt.value, ast.Attribute)
                                    and dotted(stmt.value.value) == target):
                                hits.append((handler.type, stmt))
        elif behavior == "reject":
            for branch in nodes:
                if isinstance(branch, ast.If) and not isinstance(branch.test, ast.Constant):
                    for stmt in statements(branch.body):
                        if isinstance(stmt, ast.Raise) and stmt.exc is not None:
                            hits.append((branch.test, stmt))
    return result


def score_plan(plan, node, title, tokens):
    facts = observe(node, {requirement.behavior for requirement in plan})
    text_by_witness = {}
    matches = {}
    for index, requirement in enumerate(plan):
        for witness in facts[requirement.behavior]:
            if witness not in text_by_witness:
                text = " ".join(ast.unparse(piece) for piece in witness)
                text_by_witness[witness] = text, tokens(text) | title
            text, terms = text_by_witness[witness]
            if requirement.literals and not all(
                re.search(rf"(?<!\w){re.escape(literal)}(?!\w)", text)
                for literal in requirement.literals
            ):
                continue
            matched = requirement.terms & terms
            grounded = bool(matched or requirement.literals)
            if grounded:
                score = 2 * len(matched) + 3 * len(requirement.terms & title) + 5 * len(requirement.literals)
            elif requirement.behavior in {"position_restore", "failure_identity"}:
                # A distinct local data flow can inherit an implicit operand
                # when another requirement provides the subject.
                score = 1
            else:
                continue
            matches.setdefault(witness, {})[index] = score

    # Keep the strongest assignment for each covered subset. The parser caps
    # plans at four parts, so there are at most sixteen states per witness.
    assignments = {0: (0, 0, {})}
    for scores in matches.values():
        next_assignments = assignments.copy()
        for occupied, (grounded, total, allocated) in assignments.items():
            for index, score in scores.items():
                bit = 1 << index
                if occupied & bit:
                    continue
                covered = occupied | bit
                rank = grounded + int(score > 1), total + score
                previous = next_assignments.get(covered)
                if previous is None or rank > previous[:2]:
                    next_assignments[covered] = (*rank, {**allocated, index: score})
        assignments = next_assignments
    eligible = ((covered.bit_count(), grounded, total, scores)
                for covered, (grounded, total, scores) in assignments.items() if grounded)
    best = max(eligible, key=lambda match: match[:3], default=None)
    return best[3] if best else {}
