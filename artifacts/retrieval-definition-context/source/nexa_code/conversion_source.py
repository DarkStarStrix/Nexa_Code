"""Check explicit input-to-output conversions against local value flow."""

import ast
import re

from .extract import words
from .flow_context import contains_value
from .pairing import bindings, dotted, local_nodes
from .receivers import replaced_method


_CONVERSION = re.compile(
    r"\bconvert(?:s|ed|ing)?\s+(?P<input>[\w` -]+?)\s+(?:into|to)\s+"
    r"(?P<output>[\w` -]+?)[.?!]?$",
    re.I,
)
_TEXT_CONVERSION = re.compile(
    r"\b(?:convert|turn|render|format)(?:s|t?ed|t?ing)?\s+(?P<input>[\w` -]+?)\s+(?:into|to|as)\s+"
    r"(?P<output>[\w` -]+?)[.?!]?$", re.I,
)
_TEXT_OUTPUT = {"printable", "str", "string", "text"}
_TRANSFORM = (
    ast.Call, ast.BinOp, ast.UnaryOp, ast.DictComp, ast.ListComp, ast.SetComp,
)

_SERIALIZE = re.compile(r"\bserializ(?:e[sd]?|ing|ation|ers?)\b", re.I)
_DESERIALIZE = re.compile(r"\bdeserializ(?:e[sd]?|ing|ation|ers?)\b", re.I)
_MAPPING = re.compile(r"\b(?:dict|dictionary|dictionaries|mappings?)\b", re.I)
_NORMALIZE = re.compile(r"\bnormaliz(?:e[sd]?|ing)\s+(?P<fields>[^?.!;]*)", re.I)
_NORMALIZATION_WORDS = set(words(
    "a an and as both container field forms into standard the to type values"
))
SERIALIZATION_DESCRIPTORS = frozenset(words(
    "container dict dictionary form into mapping normalize object standard"
))
_CONTAINER_CASTS = {"dict", "list", "set", "tuple"}
_FIELD_CASTS = _CONTAINER_CASTS | {"bool", "float", "int", "str"}


def mapping_serialization_request(question):
    """Return the field obligations for an explicit mapping serialization."""
    if not _SERIALIZE.search(question) or _DESERIALIZE.search(question):
        return None
    if normalization := _NORMALIZE.search(question):
        fields = tuple(
            set(words(part)) - _NORMALIZATION_WORDS
            for part in re.split(r",\s*(?:and\b)?|\band\b", normalization["fields"], flags=re.I)
        )
        return fields if all(fields) else None
    return () if _MAPPING.search(question) else None


def returns_serialized_mapping(source, owner, method, fields):
    """Check that a method serializes its instance and normalizes the named fields."""
    if (not isinstance(owner, ast.ClassDef) or method not in owner.body
            or not isinstance(method, ast.FunctionDef) or method.decorator_list):
        return False
    parameters = method.args.posonlyargs + method.args.args
    body = method.body[int(ast.get_docstring(method) is not None):]
    if not parameters or len(body) != 1 or not isinstance(body[0], ast.Return):
        return False
    value = body[0].value
    if not isinstance(value, ast.Dict):
        return False

    module_names = bindings(source.tree, source.path)[2]
    local_names = bindings(method, source.path)[2]
    if any(isinstance(stmt, ast.ImportFrom) and any(alias.name == "*" for alias in stmt.names)
           for stmt in local_nodes(source.tree)):
        return False
    available_casts = _FIELD_CASTS - module_names - local_names
    receiver = parameters[0].arg
    normalized = []
    keys = set()
    observed = False
    for key, item in zip(value.keys, value.values, strict=True):
        if not isinstance(key, ast.Constant) or not isinstance(key.value, str) or key.value in keys:
            return False
        keys.add(key.value)
        constructor = None
        if isinstance(item, ast.Call):
            constructor = dotted(item.func)
            if constructor not in available_casts or len(item.args) != 1 or item.keywords:
                return False
            item = item.args[0]
        if isinstance(item, ast.Constant) and constructor is None:
            continue
        if not isinstance(item, ast.Attribute) or dotted(item.value) != receiver:
            return False
        observed = True
        if constructor in _CONTAINER_CASTS:
            output_field = set(words(key.value))
            if output_field == set(words(item.attr)):
                normalized.append(output_field)
    return observed and all(field in normalized for field in fields)


def conversion_request(question):
    match = _CONVERSION.search(question)
    if not match:
        return None
    input_terms, output_terms = (
        set(words(match[key])) - {"a", "an", "the", "object", "value", "type"}
        for key in ("input", "output")
    )
    return (input_terms, output_terms) if input_terms and output_terms else None


def receiver_text_request(question, owner):
    """Read a named owner's request to transform input into text."""
    match = _TEXT_CONVERSION.search(question)
    if not match or not re.search(rf"(?<![\w.])`?{re.escape(owner)}`?\s*$", question[:match.start()]):
        return None
    inputs, outputs = (set(words(match[name])) - {"a", "an", "the"} for name in ("input", "output"))
    if inputs and outputs & _TEXT_OUTPUT:
        return inputs, outputs - _TEXT_OUTPUT
    return None


def receiver_text_method(source, owner, plan):
    """Trace a returned string join to an explicitly declared receiver field."""
    inputs, outputs = plan
    _, stable, _ = bindings(owner, source.path)
    context = set(words(ast.get_docstring(owner) or "")) | set(words(owner.name))
    fields = {
        stmt.target.id: stmt for stmt in owner.body if isinstance(stmt, ast.AnnAssign)
        and isinstance(stmt.target, ast.Name) and stmt.target.id in stable
        and inputs & set(words(stmt.target.id)) and inputs <= context | set(words(stmt.target.id))
    }
    if not fields:
        return None
    found = []
    for method in owner.body:
        if (not isinstance(method, ast.FunctionDef) or method.name not in stable or method.decorator_list
                or not outputs <= set(words(method.name))):
            continue
        parameters = method.args.posonlyargs + method.args.args
        body = method.body[int(ast.get_docstring(method) is not None):]
        if not parameters or len(body) != 1 or not isinstance(body[0], ast.Return):
            continue
        value = body[0].value
        if (not isinstance(value, ast.Call) or len(value.args) != 1 or value.keywords
                or not isinstance(value.func, ast.Attribute) or value.func.attr != "join"
                or not isinstance(value.func.value, ast.Constant) or type(value.func.value.value) is not str):
            continue
        argument = value.args[0]
        if (isinstance(argument, ast.Attribute) and dotted(argument.value) == parameters[0].arg
                and argument.attr in fields
                and not replaced_method(source.tree, method.name, float("inf"), owner.name)):
            found.append((method, fields[argument.attr]))
    return found[0] if len(found) == 1 else None


def _annotation_terms(annotation):
    return set(words(ast.unparse(annotation))) if annotation else set()


def returns_conversion(source, node, plan):
    """Require an input reaching a transformation and a matching returned value."""
    if node.decorator_list or not isinstance(node.body[-1], ast.Return):
        return False
    input_terms, output_terms = plan
    _, stable, _ = bindings(node, source.path)
    parameters = (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
    inputs = {
        arg.arg for arg in parameters
        if arg.arg in stable
        and input_terms <= set(words(arg.arg)) | _annotation_terms(arg.annotation)
    }
    if not inputs:
        return False
    transformed = set()
    matched = set()
    body = node.body[int(ast.get_docstring(node) is not None):]
    for statement in body:
        if isinstance(statement, ast.Return):
            value = statement.value
            return (
                statement is body[-1]
                and derived_transform(value, inputs, transformed)
                and (dotted(value) in matched or output_terms <= value_terms(value))
            )
        if (not isinstance(statement, ast.Assign) or len(statement.targets) != 1
                or not isinstance(target := statement.targets[0], ast.Name) or target.id not in stable):
            return False
        value = statement.value
        if derived_transform(value, inputs, transformed):
            transformed.add(target.id)
            if dotted(value) in matched or output_terms <= value_terms(value) | set(words(target.id)):
                matched.add(target.id)
        if contains_value(value, inputs):
            inputs.add(target.id)
    return False


def derived_transform(expr, inputs, transformed):
    if isinstance(expr, ast.Name):
        return expr.id in transformed
    # A transformation must have an input dependency in the expression
    # producing the value, including when another conversion feeds it.
    return isinstance(expr, _TRANSFORM) and contains_value(expr, inputs | transformed)


def value_terms(expr):
    if isinstance(expr, ast.Call):
        return set(words(dotted(expr.func)))
    return set(words(dotted(expr)))
