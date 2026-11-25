"""Direct source observations used for ordinary source navigation."""

import ast
import re

from .branch_witness import statements
from .pairing import dotted, local_nodes


def missing_key_response(node):
    """A function can validate an absent key by returning False."""
    blocks = [node.body]
    while blocks:
        for stmt in statements(blocks.pop()):
            if not isinstance(stmt, ast.If):
                continue
            test = stmt.test
            if (isinstance(test, ast.Compare) and len(test.ops) == 1
                    and isinstance(test.ops[0], ast.NotIn)
                    and isinstance(guarded := stmt.body[0], ast.Return)
                    and isinstance(guarded.value, ast.Constant) and guarded.value.value is False):
                return True
            if not isinstance(test, ast.Constant):
                blocks.extend((stmt.body, stmt.orelse))
    return False


_FALSE = re.compile(r"\breturn\w*\s+false\b", re.I)
_MISSING = re.compile(r"\b(?:absent|missing|unknown|nonexistent|does not exist)\b", re.I)
_DEFAULTS = re.compile(r"\bdefaults?\b", re.I)
_DELETE = re.compile(r"\b(?:remov\w*|delet\w*|clear\w*)\b", re.I)
_PRESENCE = re.compile(r"\b(?:return|boolean|result)\w*\b.*\b(?:existed|existing|present|absent|existence)\b", re.I)
_REVERSE = re.compile(r"\b(?:revers\w*|backward\w*|last\b.*?\bfirst)\b", re.I)
_NORMALIZE = re.compile(r"\bnormaliz\w*\b", re.I)
_COPY = re.compile(r"\b(?:copy|copie)\w*\b", re.I)
_BLOCKS = re.compile(r"\bblocks?\b", re.I)
_REMAINDER = re.compile(r"\b(?:leftover|trailing|remaining|remainder)\b", re.I)
_SHORT_READ = re.compile(r"\b(?:short\s+read|premature\s+end|unexpected\s+end)\b", re.I)
_OMIT_HEADING = re.compile(r"\b(?:omit\w*|suppress\w*|skip\w*|leave\s+out)\b[^.;?]*\b(?:headings?|headers?|section\s+name)\b", re.I)
_INDENT_CONTINUATION = re.compile(r"\b(?:indent\w*|tab)\b[^.;?]*\b(?:continuation|multi[- ]?line|newline)\b", re.I)
_COMPARE = re.compile(r"\bcompar\w*\b", re.I)


def asks_missing_key_response(question):
    return bool(_FALSE.search(question) and _MISSING.search(question))


def source_obligations(question, words):
    kinds = set()
    if asks_missing_key_response(question) and _DEFAULTS.search(question):
        kinds.update(("missing_key_response", "default_membership"))
    if _DELETE.search(question) and _PRESENCE.search(question):
        kinds.add("delete_and_return_presence")
    if _REVERSE.search(question) and _NORMALIZE.search(question) and _COMPARE.search(question):
        kinds.add("reverse_normalized_comparison")
    if all(pattern.search(question) for pattern in (_COPY, _BLOCKS, _REMAINDER, _SHORT_READ)):
        kinds.add("checked_block_copy")
    if _OMIT_HEADING.search(question) and _INDENT_CONTINUATION.search(question):
        kinds.add("optional_heading_and_indentation")
    return kinds, set(words(question))


def deletion_presence_witness(node, terms, words):
    """Match guarded deletion to the membership value used as the result."""
    direct = tuple(statements(node.body))
    for setup, guard, result in zip(direct, direct[1:], direct[2:]):
        if (not isinstance(setup, ast.Assign) or len(setup.targets) != 1
                or not (flag := dotted(setup.targets[0]))
                or not isinstance(test := setup.value, ast.Compare) or len(test.ops) != 1
                or not isinstance(test.ops[0], ast.In) or not (key := dotted(test.left))
                or not isinstance(guard, ast.If) or dotted(guard.test) != flag
                or not isinstance(result, ast.Return) or dotted(result.value) != flag):
            continue
        stores = {
            store for stmt in statements(guard.body) if isinstance(stmt, ast.Delete)
            for target in stmt.targets
            if isinstance(target, ast.Subscript) and dotted(target.slice) == key
            and (store := dotted(target.value))
        }
        if dotted(test.comparators[0]) not in stores or ("both" in terms and len(stores) < 2):
            continue
        # Match requested storage subjects, including a conventional plural
        # like “proxies”. Keep the name of the removed key grounded as well.
        names = set(words(" ".join(stores)))
        names.update(value[:-2] + "y" for value in tuple(names) if value.endswith("ie"))
        if len(names & terms) >= 2 or (len(stores) == 1 and names & terms and set(words(key)) & terms):
            return True
    return False


def normalized_names(nodes):
    for node in nodes:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = dotted(node.targets[0])
        value = node.value
        if (target and isinstance(value, ast.Call) and len(value.args) == 1
                and (operator := dotted(value.func)) and operator.rsplit(".", 1)[-1] in
                {"normpath", "normcase", "normalize", "canonicalize"}):
            yield target, operator, dotted(value.args[0])


def reverse_normalized_witness(node, terms, words):
    direct = tuple(statements(node.body))
    for i, loop in enumerate(direct):
        if (not isinstance(loop, ast.For) or not (item := dotted(loop.target))
                or not isinstance(loop.iter, ast.Call) or dotted(loop.iter.func) != "reversed"
                or len(loop.iter.args) != 1):
            continue
        if not (set(words(item)) | set(words(dotted(loop.iter.args[0])))) & terms:
            continue
        before = [(ast.dump(stmt.test), *facts) for stmt in direct[:i] if isinstance(stmt, ast.If)
                  for facts in normalized_names(statements(stmt.body))]
        inside = [(ast.dump(stmt.test), *facts) for stmt in statements(loop.body) if isinstance(stmt, ast.If)
                  for facts in normalized_names(statements(stmt.body))]
        comparisons = [(stmt.test, stmt) for stmt in statements(loop.body) if isinstance(stmt, ast.If)
                       and isinstance(stmt.test, ast.Compare) and len(stmt.test.ops) == 1
                       and isinstance(stmt.test.ops[0], ast.Eq) and isinstance(stmt.body[0], ast.Return)
                       and dotted(stmt.body[0].value) == item]
        for condition, left, operation, original in before:
            if left != original:
                continue
            for same_condition, right, other, operand in inside:
                if condition == same_condition and operation == other and operand.startswith(item + "."):
                    if any({dotted(compare.left), dotted(compare.comparators[0])} == {left, right}
                           for compare, _ in comparisons):
                        return True
    return False


def attribute_call(value, method):
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) and value.func.attr == method:
        return value
    return None


def read_then_write(body, amount):
    """Recover the source and sink of one checked transfer."""
    for read, guard, write in zip(body, body[1:], body[2:]):
        if not isinstance(read, ast.Assign) or len(read.targets) != 1 or not isinstance(read.targets[0], ast.Name):
            continue
        buffer = read.targets[0].id
        call = attribute_call(read.value, "read")
        if not call or len(call.args) != 1 or dotted(call.args[0]) != amount:
            continue
        if not isinstance(guard, ast.If) or not isinstance(test := guard.test, ast.Compare):
            continue
        if len(test.ops) != 1 or not isinstance(test.ops[0], ast.Lt) or dotted(test.comparators[0]) != amount:
            continue
        count = test.left
        if (not isinstance(count, ast.Call) or dotted(count.func) != "len" or len(count.args) != 1
                or dotted(count.args[0]) != buffer or not isinstance(guard.body[0], ast.Raise)):
            continue
        sink = attribute_call(write.value, "write") if isinstance(write, ast.Expr) else None
        if sink and len(sink.args) == 1 and dotted(sink.args[0]) == buffer:
            return dotted(call.func.value), dotted(sink.func.value)
    return ()


def when_nonzero(test, name):
    if isinstance(test, ast.Name):
        return test.id == name
    return (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], (ast.NotEq, ast.Gt))
            and dotted(test.left) == name and isinstance(test.comparators[0], ast.Constant)
            and type(test.comparators[0].value) is int and test.comparators[0].value == 0)


def checked_block_copy(node):
    direct = tuple(statements(node.body))
    for partition, loop, tail in zip(direct, direct[1:], direct[2:]):
        if (not isinstance(partition, ast.Assign) or len(partition.targets) != 1
                or not isinstance(targets := partition.targets[0], ast.Tuple) or len(targets.elts) != 2
                or not all(isinstance(item, ast.Name) for item in targets.elts)
                or not isinstance(call := partition.value, ast.Call) or dotted(call.func) != "divmod"
                or len(call.args) != 2):
            continue
        blocks, remainder = (item.id for item in targets.elts)
        size = dotted(call.args[1])
        if (not size or not isinstance(loop, ast.For) or not isinstance(count := loop.iter, ast.Call)
                or dotted(count.func) != "range" or len(count.args) != 1 or dotted(count.args[0]) != blocks
                or not isinstance(tail, ast.If) or not when_nonzero(tail.test, remainder)):
            continue
        owners = read_then_write(tuple(statements(loop.body)), size)
        if all(owners) and owners == read_then_write(tuple(statements(tail.body)), remainder):
            return True
    return False


def write_target(node):
    call = attribute_call(node.value, "write") if isinstance(node, ast.Expr) else None
    return call if call and len(call.args) == 1 and not call.keywords else None


def bracketed_text(value):
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) and value.func.attr == "format":
        value = value.func.value
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value.startswith("[") and "]" in value.value
    if isinstance(value, ast.JoinedStr):
        literal = "".join(n.value for n in value.values if isinstance(n, ast.Constant) and isinstance(n.value, str))
        return literal.startswith("[") and "]" in literal
    return False


def optional_heading_and_indentation(node, terms, words):
    direct = tuple(statements(node.body))
    header_sinks = {
        dotted(write.func.value) for guard in direct if isinstance(guard, ast.If)
        and isinstance(guard.test, ast.UnaryOp) and isinstance(guard.test.op, ast.Not)
        and set(words(dotted(guard.test.operand))) & terms
        for stmt in statements(guard.body) if (write := write_target(stmt)) and bracketed_text(write.args[0])
    } - {""}
    if not header_sinks:
        return False
    for loop in direct:
        if not isinstance(loop, ast.For):
            continue
        body = tuple(statements(loop.body))
        for i, stmt in enumerate(body):
            writes = [call for next_stmt in body[i + 1:] if (call := write_target(next_stmt))
                      and dotted(call.func.value) in header_sinks]
            if not writes:
                continue
            for assigned in local_nodes(ast.Module(body=[stmt], type_ignores=[])):
                if not isinstance(assigned, ast.Assign) or len(assigned.targets) != 1:
                    continue
                name = dotted(assigned.targets[0])
                if not name or not any(isinstance(n, ast.Name) and n.id == name
                                       for write in writes for n in ast.walk(write.args[0])):
                    continue
                for call in ast.walk(assigned.value):
                    replace = attribute_call(call, "replace")
                    if not replace or len(replace.args) != 2:
                        continue
                    old, new = replace.args
                    if (isinstance(old, ast.Constant) and old.value == "\n" and isinstance(new, ast.Constant)
                            and isinstance(new.value, str) and new.value.startswith("\n")
                            and new.value[1:] and not new.value[1:].strip(" \t")):
                        return True
    return False


def satisfies_source_obligations(plan, node, words):
    kinds, terms = plan
    if "missing_key_response" in kinds and not missing_key_response(node):
        return False
    if "default_membership" in kinds:
        if not any(isinstance(n, ast.Compare) and set(words(dotted(n.left))) & terms and any(
            isinstance(op, ast.In) and "default" in words(dotted(rhs))
            for op, rhs in zip(n.ops, n.comparators, strict=True)
        ) for ret in local_nodes(node) if isinstance(ret, ast.Return) and ret.value is not None
                   for n in ast.walk(ret.value)):
            return False
    if "delete_and_return_presence" in kinds and not deletion_presence_witness(node, terms, words):
        return False
    if "reverse_normalized_comparison" in kinds and not reverse_normalized_witness(node, terms, words):
        return False
    if "checked_block_copy" in kinds and not checked_block_copy(node):
        return False
    if "optional_heading_and_indentation" in kinds and not optional_heading_and_indentation(node, terms, words):
        return False
    return bool(kinds)
