"""Link a named class's method to the validation it invokes."""
import ast
import re

from .collection_witness import statements
from .extract import words
from .pairing import bindings, dotted
from .receivers import assigned_value, replaced_method
from .query_intent import operation_prose


_VALIDATION = re.compile(
    r"\s*(?:does|do|will)\s+(?P<caller>[^?,;]+?)\s+(?:validates?|checks?|enforces?)\s+"
    r"(?P<criteria>[^?;.,]+)[?.]?\s*", re.I,
)
_UNIQUENESS = re.compile(r"\b(?:unique(?:ness)?|duplicates?|distinct)\b", re.I)


def owner_validation_request(question, identifiers, terms):
    if not (match := _VALIDATION.fullmatch(question)):
        return None
    names = identifiers or re.findall(r"\b[A-Z][A-Za-z0-9_]+\b", match["caller"])
    if len(names) != 1:
        return None
    name, = names
    criteria = match["criteria"]
    if not _UNIQUENESS.search(criteria):
        return None
    partitions = re.split(r"\band\b", _UNIQUENESS.sub("", criteria), flags=re.I)
    subjects = tuple(frozenset(terms(part) - {"that", "have", "are", "is"}) for part in partitions)
    caller = frozenset(words(operation_prose(match["caller"]))) - set(words(name))
    return (name, caller, subjects) if caller and 1 <= len(subjects) <= 4 and all(subjects) else None


def _single_argument_call(node, name):
    return (isinstance(node, ast.Call) and dotted(node.func) == name
            and len(node.args) == 1 and not node.keywords)


def _duplicate_collection(test):
    if (not isinstance(test, ast.Compare) or len(test.ops) != 1 or not isinstance(test.ops[0], ast.NotEq)):
        return None
    for plain, distinct in ((test.left, test.comparators[0]), (test.comparators[0], test.left)):
        if (_single_argument_call(plain, "len") and isinstance(operand := plain.args[0], ast.Name)
                and _single_argument_call(distinct, "len") and _single_argument_call(distinct.args[0], "set")
                and dotted(distinct.args[0].args[0]) == operand.id):
            return operand.id
    return None


def _unique_subjects(method, path):
    witnesses = {}
    for stmt in statements(method.body):
        if not (isinstance(stmt, ast.If) and not stmt.orelse and len(stmt.body) == 1
                and isinstance(stmt.body[0], ast.Raise)):
            continue
        test = stmt.test
        checks = test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or) else (test,)
        for check in checks:
            if collection := _duplicate_collection(check):
                expr = assigned_value(method, collection, stmt.lineno, path)
                text = collection if expr is None else collection + " " + ast.unparse(expr)
                witnesses[collection] = frozenset(words(text))
    return witnesses.values()


def _receiver(method):
    args = method.args.posonlyargs + method.args.args
    return args[0].arg if args else ""


def _direct_call(statement, receiver, name):
    return (isinstance(statement, ast.Expr) and isinstance(call := statement.value, ast.Call)
            and dotted(call.func) == receiver + "." + name and not call.args and not call.keywords)


def _direct_wrapper(method, target, source):
    body = method.body[int(ast.get_docstring(method) is not None):]
    receiver = _receiver(method)
    if (not receiver or receiver not in bindings(method, source.path)[1]
            or len(body) != 1 or not isinstance(body[0], ast.Return)
            or not isinstance(value := body[0].value, ast.Call)):
        return False
    return any(isinstance(call, ast.Call) and dotted(call.func) == receiver + "." + target
               and not call.args and not call.keywords for call in (value, *value.args))


def owner_validation_group(source, owner, caller_terms, subjects):
    imports, stable, module_names = bindings(source.tree, source.path)
    _, members, class_names = bindings(owner, source.path)
    if (owner.name not in stable or owner not in source.tree.body or owner.bases or owner.keywords
            or class_names & {"__getattribute__", "__getattr__", "__setattr__"}
            or owner.decorator_list and not all(
                imports.get(dotted(decorator.func if isinstance(decorator, ast.Call) else decorator))
                == "dataclasses.dataclass" for decorator in owner.decorator_list)):
        return ()
    methods = [method for method in owner.body if isinstance(method, ast.FunctionDef)
               and not method.decorator_list and method.name in members]
    methods = [method for method in methods
               if not replaced_method(source.tree, method.name, float("inf"), owner.name)
               and not any(replaced_method(peer, method.name, float("inf"), receiver)
                           for peer in methods if (receiver := _receiver(peer)))]
    callers = [method for method in methods if set(words(method.name)) <= caller_terms]
    if len(callers) != 1:
        return ()
    caller, = callers
    receiver = _receiver(caller)
    if not receiver or receiver not in bindings(caller, source.path)[1]:
        return ()
    body = caller.body[int(ast.get_docstring(caller) is not None):]
    targets = [method for method in methods if method is not caller
               and body and _direct_call(body[0], receiver, method.name)
               and not {"len", "set"} & (module_names | bindings(method, source.path)[2])]
    choices = []
    for validator in targets:
        covered = {0}
        for evidence in _unique_subjects(validator, source.path):
            covered |= {mask | (1 << i) for mask in covered for i, subject in enumerate(subjects)
                        if not mask & (1 << i) and subject <= evidence}
        if (1 << len(subjects)) - 1 in covered:
            choices.append(validator)
    if len(choices) != 1:
        return ()
    validator, = choices
    wrapper = next((node for node in owner.body if node.lineno > caller.end_lineno), None)
    group = [validator, caller]
    if (wrapper in methods and wrapper.lineno - caller.end_lineno <= 3
            and _direct_wrapper(wrapper, caller.name, source)):
        group.append(wrapper)
    return tuple((f"{owner.name}.{method.name}", source, method) for method in group)
