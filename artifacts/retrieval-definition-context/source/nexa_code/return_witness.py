"""Static proof of a literal callback's successful return through a decorator."""

import ast
from copy import copy
import re

from .exception_witness import Function, Interpreter, LOCAL_NAMES, Raised, Reference, Unsupported
from .pairing import bindings, dotted
from .proof_integrity import ancestor_setup_is_inert
from .receivers import shortlisted_tests


def requested_return(question):
    match = re.fullmatch(
        r"\s*(?:show|find|give|provide)\s+(?:the\s+)?"
        r"(?:source/test argument|source and (?:the )?test evidence|implementation and (?:the )?test)\s+that\s+"
        r"(?:a |the )?(?:synchronous )?(?P<decorator>[A-Za-z_]\w*) decorator\s+"
        r"(?:preserves|retains)\s+(?:a |the )?successful return value of (?P<value>\d{1,20})[.?!]?\s*",
        question, re.I,
    )
    return (match["decorator"], int(match["value"])) if match else None


class ReturnInterpreter(Interpreter):
    """Keep callback provenance distinct from a wrapper's equal literal."""

    def __init__(self, sources, path, definition):
        super().__init__(sources)
        callback = copy(definition)
        callback.decorator_list = []
        self.callback = Function(path, callback)
        self.callback_result = object()
        self.callback_calls = 0
        self.source_calls = []
        self.patched_reference = None

    def value(self, node, env, path):
        result = super().value(node, env, path)
        if isinstance(result, Reference) and result == self.patched_reference:
            raise Unsupported()
        return result

    def activate_sleep_patch(self, context, env, path):
        """Admit one known patch only when the assertion does not observe it."""
        if (not isinstance(context, ast.Call) or len(context.args) != 1 or context.keywords
                or not isinstance(target := context.args[0], ast.Constant)
                or target.value != "time.sleep"):
            raise Unsupported()
        patch = self.value(context.func, env, path)
        if not isinstance(patch, Reference) or self.resolve(patch) != Reference("unittest.mock.patch"):
            raise Unsupported()
        self.patched_reference = self.resolve(Reference("time.sleep"))

    def call(self, fn, args, kwargs, invocation, invocation_path):
        if fn is self.callback:
            if args or kwargs:
                raise Unsupported()
            # The compiler checked the callback is exactly the literal return.
            self.callback_calls += 1
            return self.callback_result
        if fn.path == self.callback.path:
            raise Unsupported()
        self.source_calls.append(fn)
        return super().call(fn, args, kwargs, invocation, invocation_path)


def decorated_fixture(sources, path, source, test, name, value):
    if (len(test.body) != 2 or test.decorator_list
            or (test in source[2].body and any(ast.iter_child_nodes(test.args)))
            or any(
        isinstance(node, ast.FunctionDef) and node.name.startswith(("setup_", "teardown_", "pytest_"))
        for node in source[2].body
    )):
        raise Unsupported()
    callback, assertion = test.body
    context = None
    if isinstance(assertion, ast.With):
        if len(assertion.items) != 1 or assertion.items[0].optional_vars is not None or len(assertion.body) != 1:
            raise Unsupported()
        context = assertion.items[0].context_expr
        assertion, = assertion.body
    if not (isinstance(callback, ast.FunctionDef) and len(callback.decorator_list) == 1
            and not any(ast.iter_child_nodes(callback.args)) and callback.returns is None
            and len(callback.body) == 1 and isinstance(callback.body[0], ast.Return)
            and isinstance(returned := callback.body[0].value, ast.Constant)
            and type(returned.value) is int and returned.value == value
            and not getattr(callback, "type_params", ())):
        raise Unsupported()
    decorator, = callback.decorator_list
    if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Name)
            and isinstance(assertion, ast.Assert) and assertion.msg is None
            and isinstance(check := assertion.test, ast.Compare)
            and len(check.ops) == 1 and isinstance(check.ops[0], ast.Eq)
            and isinstance(call := check.left, ast.Call) and dotted(call.func) == callback.name
            and not call.args and not call.keywords
            and isinstance(expected := check.comparators[0], ast.Constant)
            and type(expected.value) is int and expected.value == value):
        raise Unsupported()
    local = bindings(test, path)[2]
    if local & source[3].keys():
        raise Unsupported()
    imported = [node for node in source[2].body if isinstance(node, ast.ImportFrom)
                and node.lineno < test.lineno
                and any((alias.asname or alias.name) == decorator.func.id and alias.name == name
                        for alias in node.names)]
    if len(imported) != 1:
        raise Unsupported()
    engine = ReturnInterpreter(sources, path, callback)
    engine.load(path)
    if not ancestor_setup_is_inert(sources, path):
        raise Unsupported()
    env = {LOCAL_NAMES: local}
    factory = engine.value(decorator.func, env, path)
    factory = engine.resolve(factory) if isinstance(factory, Reference) else factory
    if not isinstance(factory, Function) or factory.node.name != name:
        raise Unsupported()
    apply = engine.value(decorator, env, path)
    if not isinstance(apply, Function) or apply.closure is None:
        raise Unsupported()
    wrapped = engine.call(apply, [engine.callback], {}, decorator, path)
    if not isinstance(wrapped, Function) or wrapped.closure is None:
        raise Unsupported()
    env[callback.name] = wrapped
    if context is not None:
        engine.activate_sleep_patch(context, env, path)
    if engine.value(call, env, path) is not engine.callback_result or engine.callback_calls != 1:
        raise Unsupported()

    implementation = sorted({
        (fn.receiver.node.decorator_list[0].lineno, fn.receiver.node.end_lineno)
        if fn.receiver is not None and fn.node.name == "__post_init__"
        else (fn.node.lineno, fn.node.end_lineno)
        for fn in engine.source_calls
    })
    if any(fn.path != factory.path for fn in engine.source_calls):
        raise Unsupported()
    # The factory passage already contains the nested wrapper declarations.
    spans = [(start, end) for start, end in implementation
             if not any(a <= start <= end <= b and (a, b) != (start, end)
                        for a, b in implementation)]
    if not 1 <= len(spans) <= 3 or sum(end - start + 1 for start, end in spans) > 120:
        raise Unsupported()
    module = engine.load(factory.path)
    test_import = imported[0]
    matches = [
        dict(path=str(path), blob=source[0], start_line=assertion.lineno,
             required_span=(test.lineno, test.end_lineno)),
        *(dict(path=str(factory.path), blob=module[0], start_line=start, required_span=(start, end))
          for start, end in spans),
        dict(path=str(path), blob=source[0], start_line=test_import.lineno,
             required_span=(test_import.lineno, test_import.end_lineno)),
    ]
    patch_evidence = ({"unobserved_patch": "time.sleep"} if context is not None else {})
    return dict(
        matches=matches, truncated=False, status="supported_relationship",
        behavior_proof=dict(
            kind="decorated_successful_return", test_path=str(path), assertion_line=assertion.lineno,
            target_path=str(factory.path), guard_line=spans[0][0],
            additional_implementation_lines=[start for start, _ in spans[1:]],
            import_line=test_import.lineno, return_value=value, runtime_verified=False,
            dependencies=[dict(path=p, blob=oid) for p, oid in sorted(engine.dependencies.items())],
            explanation="The static fixture invokes the imported decorator and asserts the literal value returned by the same callback through its wrapper.",
            **patch_evidence,
        ),
    )


def return_witness(sources, question, lookup):
    claim = requested_return(question)
    if claim is None:
        return None
    decorator, value = claim
    focus = f'path : tests AND body : (assert AND "{value}")'
    found = None
    for path, source, test in shortlisted_tests(sources, lookup(focus, 16), limit=16, include_plain_methods=True):
        try:
            result = decorated_fixture(sources, path, source, test, decorator, value)
        except (Unsupported, Raised):
            continue
        if found is not None:
            return None
        found = result
    return found
