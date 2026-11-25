"""Path-independent structural facts for Python definitions."""

import ast


def returned_partition(node):
    """A retained prefix and suffix from the same parameter and literal boundary."""
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or node.decorator_list:
        return None
    body = node.body[int(ast.get_docstring(node) is not None):]
    if len(body) != 1 or not isinstance(body[0], ast.Return):
        return None
    expr = body[0].value
    if isinstance(expr, (ast.Tuple, ast.List)) and len(expr.elts) == 2:
        prefix, suffix = expr.elts
        shape = "pair"
    elif (isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Div)
          and isinstance(expr.left, ast.BinOp) and isinstance(expr.left.op, ast.Div)):
        prefix, suffix = expr.left.right, expr.right
        shape = "path"
    else:
        return None
    if not all(isinstance(part, ast.Subscript) and isinstance(part.value, ast.Name)
               and isinstance(part.slice, ast.Slice) and part.slice.step is None
               for part in (prefix, suffix)):
        return None
    if (prefix.value.id != suffix.value.id or prefix.slice.lower is not None or suffix.slice.upper is not None
            or not isinstance(top := prefix.slice.upper, ast.Constant) or type(top.value) is not int
            or not isinstance(bottom := suffix.slice.lower, ast.Constant) or type(bottom.value) is not int
            or top.value != bottom.value or top.value <= 0):
        return None
    parameters = {arg.arg for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)}
    return (prefix.value.id, top.value, shape) if prefix.value.id in parameters else None


def definition_features(definitions):
    for name, node in definitions.items():
        if partition := returned_partition(node):
            operand, offset, form = partition
            yield name, "partition", operand, offset, form
