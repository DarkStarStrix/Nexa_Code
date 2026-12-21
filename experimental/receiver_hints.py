"""Narrow method candidates from a declared receiver without asserting dispatch."""

import ast

from nexa_code.extract import module_name
from nexa_code.navigation import FUNCTION, Stop, imported
from nexa_code.pairing import bindings, dotted, local_nodes
from nexa_code.receivers import replaced_method


def declared_name(annotation):
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        if all(part.isidentifier() for part in annotation.value.split(".")):
            return annotation.value
    return dotted(annotation)


def receiver_hint(src, call, edge):
    """Find the nearest binding. A nearer, unstable name hides any outer one."""
    name = dotted(call.func.value)
    frames = [
        fn
        for fn in ast.walk(src.tree)
        if isinstance(fn, FUNCTION) and fn.lineno <= call.lineno <= fn.end_lineno
    ]
    for frame in sorted(frames, key=lambda fn: -fn.lineno):
        args = frame.args
        positional = [*args.posonlyargs, *args.args]
        arg = next((a for a in [*positional, *args.kwonlyargs] if a.arg == name), None)
        assignment = next(
            (
                s
                for s in reversed(frame.body)
                if s.end_lineno < call.lineno
                and (
                    isinstance(s, ast.Assign)
                    and any(dotted(t) == name for t in s.targets)
                    or isinstance(s, ast.AnnAssign)
                    and dotted(s.target) == name
                )
            ),
            None,
        )
        _, stable, bound = bindings(frame, src.path)
        if not (assignment or arg or name in bound):
            continue
        if assignment or arg:
            edge["receiver_line_hint"] = (assignment or arg).lineno
        if name not in stable or replaced_method(
            frame, call.func.attr, call.lineno, name
        ):
            return
        if any(
            isinstance(n, (ast.Nonlocal, ast.Global)) and name in n.names
            for n in local_nodes(frame)
        ):
            return
        cls = ""
        if assignment:
            if isinstance(assignment, ast.AnnAssign):
                cls = declared_name(assignment.annotation)
            elif isinstance(assignment.value, ast.Call):
                cls = dotted(assignment.value.func)
        elif arg:
            cls = declared_name(arg.annotation)
            if (
                not cls
                and positional
                and arg is positional[0]
                and name in {"self", "cls"}
            ):
                if any(
                    dotted(dec).split(".")[-1] == "staticmethod"
                    for dec in frame.decorator_list
                ):
                    return
                parent = next(
                    (
                        n
                        for n in src.tree.body
                        if isinstance(n, ast.ClassDef) and frame in n.body
                    ),
                    None,
                )
                if parent:
                    cls = parent.name
        if not cls:
            return
        try:
            target, _ = imported(
                src, frame if assignment else src.tree, cls, call.lineno
            )
        except Stop:
            return
        if not target:
            if not any(
                isinstance(n, ast.ClassDef) and n.name == cls for n in src.tree.body
            ):
                return
            target = ".".join(filter(None, (module_name(str(src.path)), cls)))
        return f"{target}.{call.func.attr}"
