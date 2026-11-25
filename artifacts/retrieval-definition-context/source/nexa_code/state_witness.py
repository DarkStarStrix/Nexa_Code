"""Small typed witnesses for explicit plain-object writes and fresh file creation.

This analyzes syntax and binding identity; it never imports or executes a repository.
Unsupported branches, constructors, descriptors and claims fail closed.
"""

import ast
import math
import os
import re
from pathlib import PurePosixPath

from .file_effect import file_effect_candidates
from .pairing import bindings, dotted
from .proof_integrity import ancestor_setup_is_inert
from .receivers import imported_class, replaced_method, shortlisted_tests


class Unsupported(Exception):
    pass


class CheckedSources:
    """Validate definition/import effects and retain the consulted source closure."""

    TRUSTED = {"pytest", "typing", "importlib", "pathlib", "json"}
    TRUSTED_EXPORTS = {
        "pytest": {"raises"},
        "typing": {"TYPE_CHECKING"},
        "importlib": {"import_module"},
        "pathlib": {"Path"},
        "json": {"dump", "dumps", "load", "loads"},
    }

    def __init__(self, sources):
        self.raw = sources
        self.cache = {}
        self.seen = {}

    def dependencies(self):
        return [dict(path=p, blob=oid) for p, oid in sorted(self.seen.items())]

    def load(self, path):
        path = PurePosixPath(path)
        if path in self.cache:
            return self.cache[path]
        self.cache[path] = None  # Cyclic imports are outside this subset.
        source = self.raw.load(path)
        if not source or not module_safe(source):
            return None
        parts = path.parts[:-1]
        for count in range(1, len(parts) + 1):
            parent = PurePosixPath(*parts[:count]) / "__init__.py"
            if parent != path and self.raw.load(parent) and not self.load(parent):
                return None
        for stmt in source[2].body:
            if not isinstance(stmt, (ast.Import, ast.ImportFrom)):
                continue
            if isinstance(stmt, ast.ImportFrom) and (
                stmt.level or any(a.name == "*" for a in stmt.names)
            ):
                return None
            modules = (
                [a.name for a in stmt.names]
                if isinstance(stmt, ast.Import)
                else [stmt.module]
            )
            for module in modules:
                if not module:
                    return None
                stem = PurePosixPath(*module.split("."))
                paths = [
                    p
                    for p in (stem.with_suffix(".py"), stem / "__init__.py")
                    if self.raw.load(p)
                ]
                if module in self.TRUSTED:
                    if paths:
                        return None  # Local shadow of a trusted library.
                    if isinstance(stmt, ast.ImportFrom) and any(
                        a.name not in self.TRUSTED_EXPORTS[module] for a in stmt.names
                    ):
                        return None
                    continue
                if len(paths) != 1:
                    return None
                imported = self.load(paths[0])
                if not imported:
                    return None
                if isinstance(stmt, ast.ImportFrom) and any(
                    a.name not in imported[4] for a in stmt.names
                ):
                    return None
        self.seen[str(path)] = source[0]
        self.cache[path] = source
        return source

    def resolve(self, target, seen=()):
        if target in seen or len(seen) >= 4:
            return None
        module, sep, name = target.rpartition(".")
        if not sep:
            return None
        stem = PurePosixPath(*module.split("."))
        paths = [
            p for p in (stem.with_suffix(".py"), stem / "__init__.py") if self.load(p)
        ]
        if len(paths) != 1:
            return None
        path = paths[0]
        source = self.load(path)
        if name in source[3]:
            return self.resolve(source[3][name], (*seen, target))
        if name not in source[4]:
            return None
        definitions = [
            n
            for n in source[2].body
            if isinstance(n, ast.FunctionDef) and n.name == name
        ]
        if len(definitions) == 1:
            return path, source[0], source[1], definitions[0]
        return None


def supported_test_environment(sources, path, source):
    if not ancestor_setup_is_inert(sources.raw, path):
        return False
    return not any(
        isinstance(n, ast.FunctionDef)
        and n.name.startswith(("setup_", "teardown_", "pytest_"))
        for n in source[2].body
    )


def json_literal(value):
    if type(value) is int:
        # Hexadecimal source literals can exceed Python's decimal conversion
        # limit. Stay below even its minimum configurable 640-digit limit so
        # accepting a literal also establishes supported JSON serialization.
        return value.bit_length() <= 1024
    if type(value) in (str, bool, type(None)):
        return True
    if type(value) is float:
        return math.isfinite(value)
    if type(value) in (list, tuple):
        return all(json_literal(v) for v in value)
    if type(value) is dict:
        return all(
            type(k) in (str, int, bool, type(None))
            and json_literal(k)
            and json_literal(v)
            for k, v in value.items()
        )
    return False


def plain_body(node):
    body = node.body
    return body[1:] if ast.get_docstring(node) is not None else body


def module_safe(source):
    if source is None:
        return False
    for node in ast.walk(source[2]):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.decorator_list:
            return False
        if isinstance(node, ast.FunctionDef):
            if node.args.defaults or any(v is not None for v in node.args.kw_defaults):
                return False
            annotations = [
                a.annotation
                for a in [
                    *node.args.posonlyargs,
                    *node.args.args,
                    *node.args.kwonlyargs,
                ]
                if a.annotation
            ]
            if node.returns:
                annotations.append(node.returns)
            classes = {
                c.name
                for c in source[2].body
                if isinstance(c, ast.ClassDef) and c.end_lineno < node.lineno
            }
            if any(
                not isinstance(a, ast.Name)
                or a.id not in classes | {"str", "int", "float", "bool"}
                for a in annotations
            ):
                return False
        if isinstance(node, ast.ClassDef):
            if node.bases or node.keywords:
                return False
            if any(
                not isinstance(n, ast.FunctionDef)
                and not (
                    isinstance(n, ast.Expr)
                    and isinstance(n.value, ast.Constant)
                    and isinstance(n.value.value, str)
                )
                for n in node.body
            ):
                return False
    for node in source[2].body:
        if isinstance(
            node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.ClassDef)
        ):
            continue
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            continue
        if isinstance(node, ast.Assign):
            if any(not isinstance(t, ast.Name) for t in node.targets):
                return False
            try:
                literal(node.value)
            except Unsupported:
                return False
            continue
        if (
            isinstance(node, ast.If)
            and source[3].get(dotted(node.test)) == "typing.TYPE_CHECKING"
            and not node.orelse
            and all(isinstance(n, (ast.Import, ast.ImportFrom)) for n in node.body)
        ):
            continue
        return False
    return True


def literal(node):
    if len(list(ast.walk(node))) > 128:
        raise Unsupported("literal bound")
    try:
        value = ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, RecursionError):
        raise Unsupported("nonliteral") from None
    if not isinstance(
        value, (type(None), str, bool, int, float, list, tuple, dict)
    ) or not json_literal(value):
        raise Unsupported("literal type")
    return value


def global_class(sources, source, path, frame, expression, depth=0):
    if (
        depth > 2
        or not isinstance(expression, ast.Call)
        or expression.args
        or expression.keywords
    ):
        raise Unsupported("constructor/factory shape")
    name = dotted(expression.func)
    imports, stable, local = bindings(frame, path)
    if name in local:
        raise Unsupported("shadowed construction")
    if name in source[3]:
        cls = imported_class(sources, source[3][name])
        if cls:
            # Annotations are intentionally not consulted.
            methods(cls[1], cls[0])
            return cls
        resolved = sources.resolve(source[3][name])
        if resolved:
            target, _, _, fn = resolved
            return factory_result(
                sources, sources.load(target), target, fn, None, None, depth + 1
            )
    if name in source[4]:
        local_classes = [
            n for n in source[2].body if isinstance(n, ast.ClassDef) and n.name == name
        ]
        if len(local_classes) == 1:
            methods(local_classes[0], path)
            return path, local_classes[0]
        found = [
            n
            for n in source[2].body
            if isinstance(n, ast.FunctionDef) and n.name == name
        ]
        if len(found) == 1:
            return factory_result(
                sources, source, path, found[0], None, None, depth + 1
            )
    raise Unsupported("unresolved construction")


def factory_result(sources, source, path, fn, slot, width, depth=0):
    if (
        fn.decorator_list
        or fn.args.args
        or fn.args.posonlyargs
        or fn.args.kwonlyargs
        or fn.args.vararg
        or fn.args.kwarg
    ):
        raise Unsupported("factory parameters")
    body = plain_body(fn)
    if not body or not isinstance(body[-1], ast.Return):
        raise Unsupported("factory return")
    values = {}
    stable = bindings(fn, path)[1]
    for stmt in body[:-1]:
        if isinstance(stmt, ast.FunctionDef):
            continue  # An uncalled nested definition is not a value producer.
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
        ):
            if stmt.targets[0].id not in stable:
                raise Unsupported("factory local rebinding")
            values[stmt.targets[0].id] = global_class(
                sources, source, path, fn, stmt.value, depth
            )
        else:
            raise Unsupported("factory control flow")
    result = body[-1].value
    if slot is not None:
        if not isinstance(result, ast.Tuple) or len(result.elts) != width:
            raise Unsupported("factory tuple")
        # Python evaluates every element before returning the tuple. Selecting
        # a receiver slot cannot discard an unknown call or failing constructor
        # in another slot, even when the test binds that value to '_'.
        for index, element in enumerate(result.elts):
            if index == slot or (
                isinstance(element, ast.Name) and element.id in values
            ):
                continue
            try:
                literal(element)
            except Unsupported:
                global_class(sources, source, path, fn, element, depth)
        result = result.elts[slot]
    if isinstance(result, ast.Name) and result.id in values:
        return values[result.id]
    return global_class(sources, source, path, fn, result, depth)


def receiver(sources, source, path, test, name, before, method):
    if name not in bindings(test, path)[1] or replaced_method(
        test, method, before, name
    ):
        raise Unsupported("receiver mutation")
    assignments = [
        n
        for n in test.body
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and n.end_lineno < before
    ]
    for stmt in assignments:
        target = stmt.targets[0]
        if isinstance(target, ast.Name) and target.id == name:
            return global_class(sources, source, path, test, stmt.value)
        if isinstance(target, ast.Tuple):
            slots = [
                i
                for i, n in enumerate(target.elts)
                if isinstance(n, ast.Name) and n.id == name
            ]
            if (
                len(slots) != 1
                or not isinstance(stmt.value, ast.Call)
                or stmt.value.args
                or stmt.value.keywords
            ):
                continue
            helper = dotted(stmt.value.func)
            definitions = [
                n
                for n in source[2].body
                if isinstance(n, ast.FunctionDef) and n.name == helper
            ]
            if (
                helper in source[4]
                and helper not in bindings(test, path)[2]
                and len(definitions) == 1
            ):
                return factory_result(
                    sources, source, path, definitions[0], slots[0], len(target.elts)
                )
    raise Unsupported("receiver assignment")


def methods(cls, path):
    if cls.bases or cls.keywords or cls.decorator_list:
        raise Unsupported("class semantics")
    result = {}
    stable = bindings(cls, path)[1]
    for node in cls.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        if (
            not isinstance(node, ast.FunctionDef)
            or node.name not in stable
            or node.decorator_list
            or node.name.startswith("__")
        ):
            raise Unsupported("class member semantics")
        if (
            len(node.args.args) != 1
            or node.args.posonlyargs
            or node.args.args[0].arg != "self"
            or node.args.defaults
            or node.args.vararg
            or node.args.kwarg
            or node.args.kwonlyargs
            or node.args.kw_defaults
        ):
            raise Unsupported("method parameters")
        result[node.name] = node
    return result


def state_claim(question, attr, key, value):
    if re.search(
        r"\b(?:all|every|always|never|not|without|before|after|durable|persist\w*|atomic\w*|remote|concurr\w*|error|exception)\b|\d",
        question,
        re.I,
    ):
        return False
    raw = re.findall(r"[a-z]+", question.lower().replace("_", " "))
    subject = set(
        re.findall(r"[a-z]+", (attr + " " + (key or "")).lower().replace("_", " "))
    )

    def normalized(w):
        return w[:-1] if len(w) > 4 and w.endswith("s") else w

    subject = {normalized(w) for w in subject}
    vocabulary = set(
        "where which how does do get gets is are the a an and to of for in on source implementation test tests assertion assertions checks check verifies verify written write writes set sets setting record records recorded stored store stores compare compares comparisons rows value values field property".split()
    )
    if type(value) is int and value == 0:
        vocabulary.update(
            "remaining counter counters clear clears cleared reset resets zero".split()
        )
    if key is not None and not isinstance(value, list):
        vocabulary.discard("rows")
    words = {normalized(w) for w in raw}
    allowed = {normalized(w) for w in vocabulary}
    return bool(words & subject) and words <= subject | allowed


def row(path, source, name, line):
    return (os.fsencode(path), source[0], "text", name, line, line, source[1][line - 1])


def field_witness(sources, question, lookup):
    if not re.search(
        r"\b(?:writ\w*|written|set\w*|record\w*|stor\w*|reset\w*|clear\w*)\b",
        question,
        re.I,
    ):
        return None
    sources = CheckedSources(sources)
    focus = " OR ".join(
        '"' + w + '"' for w in sorted(set(re.findall(r"[A-Za-z_]{3,}", question)))[:24]
    )
    if not focus:
        return None
    found = []
    for path, source, test in shortlisted_tests(sources, lookup(focus, 48), limit=16):
        if not module_safe(source) or not supported_test_environment(
            sources, path, source
        ):
            continue
        if (
            test.decorator_list
            or test.args.args
            or test.args.posonlyargs
            or test.args.kwonlyargs
            or test.args.vararg
            or test.args.kwarg
        ):
            continue
        for index, check in enumerate(test.body):
            expr = check.test if isinstance(check, ast.Assert) else None
            if (
                not isinstance(expr, ast.Compare)
                or len(expr.ops) != 1
                or not isinstance(expr.ops[0], ast.Eq)
            ):
                continue
            left = expr.left
            key = None
            if (
                isinstance(left, ast.Subscript)
                and isinstance(left.slice, ast.Constant)
                and isinstance(left.slice.value, str)
            ):
                key = left.slice.value
                left = left.value
            if not isinstance(left, ast.Attribute) or not isinstance(
                left.value, ast.Name
            ):
                continue
            owner, attr = left.value.id, left.attr
            try:
                expected = literal(expr.comparators[0])
                if not state_claim(question, attr, key, expected):
                    continue
                calls = [
                    stmt.value
                    for stmt in test.body[:index]
                    if isinstance(stmt, ast.Expr)
                    and isinstance(stmt.value, ast.Call)
                    and isinstance(stmt.value.func, ast.Attribute)
                    and dotted(stmt.value.func.value) == owner
                ]
                if len(calls) != 1 or calls[0].args or calls[0].keywords:
                    continue
                call = calls[0]
                # Unknown calls can rebind methods, mutate fields or fail before
                # the observation. Admit only construction, this one call and
                # this exact assertion as the complete fixture trace.
                if test.body[-1] is not check:
                    continue
                assignments = [
                    stmt for stmt in test.body[:index] if isinstance(stmt, ast.Assign)
                ]
                if (
                    len(assignments) != 1
                    or len(test.body) != 3
                    or test.body[0] is not assignments[0]
                    or not isinstance(test.body[1], ast.Expr)
                    or test.body[1].value is not call
                ):
                    continue
                method = call.func.attr
                target, cls = receiver(
                    sources, source, path, test, owner, call.lineno, method
                )
                impl = sources.load(target)
                if not module_safe(impl) or replaced_method(
                    impl[2], method, float("inf"), cls.name
                ):
                    continue
                defs = methods(cls, target)
                fn = defs.get(method)
                if fn is None:
                    continue
                body = plain_body(fn)
                if (
                    len(body) != 1
                    or not isinstance(body[0], ast.Assign)
                    or len(body[0].targets) != 1
                    or dotted(body[0].targets[0]) != "self." + attr
                ):
                    continue
                producer = body[0]
                route = [cls.name + "." + method]
                value = producer.value
                if (
                    isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Attribute)
                    and dotted(value.func.value) == "self"
                    and not value.args
                    and not value.keywords
                ):
                    callee = defs.get(value.func.attr)
                    if (
                        callee is None
                        or len(plain_body(callee)) != 1
                        or not isinstance(plain_body(callee)[0], ast.Return)
                    ):
                        continue
                    producer = plain_body(callee)[0]
                    value = producer.value
                    route.append(cls.name + "." + callee.name)
                actual = literal(value)
                if key is not None:
                    if not isinstance(actual, dict) or key not in actual:
                        continue
                    actual = actual[key]
                if type(actual) is not type(expected) or actual != expected:
                    continue
                detail = dict(
                    kind="dictionary_key" if key is not None else "fixture_method",
                    test_path=str(path),
                    target_path=str(target),
                    assertion_line=check.lineno,
                    guard_line=producer.lineno,
                    candidate_route=route,
                    call_line=call.lineno,
                )
                if key is not None:
                    detail["key"] = key
                proof = dict(
                    kind="plain_object_field_write",
                    test_path=str(path),
                    target_path=str(target),
                    assertion_line=check.lineno,
                    guard_line=producer.lineno,
                    field=attr,
                    key=key,
                    value=expected,
                    dependencies=sources.dependencies(),
                    runtime_verified=False,
                    explanation="The test assertion reads the same plain receiver field explicitly assigned by the resolved method; literal return and tuple-slot identity are checked. Static fixture witness only; no runtime execution claim.",
                )
                found.append(
                    {
                        "matches": [
                            dict(
                                path=str(path),
                                blob=source[0],
                                start_line=check.lineno,
                                end_line=check.lineno,
                            ),
                            dict(
                                path=str(target),
                                blob=impl[0],
                                start_line=producer.lineno,
                                end_line=producer.lineno,
                            ),
                        ],
                        "behavior_proof": proof,
                        "assertion_match": detail,
                        "truncated": False,
                    }
                )
            except (Unsupported, KeyError, TypeError, ValueError, RecursionError):
                continue
    return found[0] if len(found) == 1 else None


def file_witness(sources, question, lookup):
    sources = CheckedSources(sources)
    if re.search(
        r"\b(?:all|every|always|never|not|without|before|after|durable|atomic|remote|concurrent)\b",
        question,
        re.I,
    ):
        return None
    try:
        pair = file_effect_candidates(sources, question, lookup)
    except Unsupported:
        return None
    if not pair:
        return None
    testrow, implrow = pair
    tp, ip = (
        PurePosixPath(os.fsdecode(testrow[0])),
        PurePosixPath(os.fsdecode(implrow[0])),
    )
    impl = sources.load(ip)
    test_source = sources.load(tp)
    if not impl or not test_source:
        return None
    # Trust stdlib identities only if the repository does not shadow their modules.
    if any(
        sources.load(PurePosixPath(p))
        for p in ["pathlib.py", "pathlib/__init__.py", "json.py", "json/__init__.py"]
    ):
        return None
    fn = next(
        (
            n
            for n in impl[2].body
            if isinstance(n, ast.FunctionDef) and n.name == implrow[3]
        ),
        None,
    )
    if (
        not fn
        or not module_safe(impl)
        or fn.decorator_list
        or {"Path", "json"} & impl[5] - impl[3].keys()
    ):
        return None
    if (
        fn.args.posonlyargs
        or len(fn.args.args) != 1
        or fn.args.kwonlyargs
        or fn.args.vararg
        or fn.args.kwarg
        or fn.args.defaults
        or fn.args.kw_defaults
    ):
        return None
    test = next(
        (
            n
            for n in test_source[2].body
            if isinstance(n, ast.FunctionDef) and n.name == testrow[3]
        ),
        None,
    )
    if (
        not test
        or not supported_test_environment(sources, tp, test_source)
        or test.decorator_list
        or test.args.posonlyargs
        or [a.arg for a in test.args.args] != ["tmp_path"]
        or test.args.kwonlyargs
        or test.args.vararg
        or test.args.kwarg
        or len(plain_body(test)) != 2
    ):
        return None
    invocation, observation = plain_body(test)
    if (
        not isinstance(invocation, ast.Expr)
        or not isinstance(invocation.value, ast.Call)
        or len(invocation.value.args) != 1
        or dotted(invocation.value.args[0]) != "tmp_path"
        or invocation.value.keywords
        or not isinstance(observation, ast.Assert)
        or observation.msg
        or observation.lineno != testrow[4]
    ):
        return None
    body = plain_body(fn)
    writes = [n for n in body if isinstance(n, ast.With)]
    if (
        len(writes) != 1
        or any(not isinstance(n, ast.Assign) for n in body[: body.index(writes[0])])
        or body[body.index(writes[0]) + 1 :]
    ):
        return None
    argument = fn.args.args[0].arg
    prefix = body[: body.index(writes[0])]
    if len(prefix) != 1 or ast.unparse(prefix[0]) != f"{argument} = Path({argument})":
        return None
    write = writes[0]
    opened = write.items[0].context_expr
    if (
        len(write.items) != 1
        or not isinstance(opened, ast.Call)
        or len(opened.args) != 1
        or opened.keywords
        or not isinstance(opened.args[0], ast.Constant)
        or opened.args[0].value != "w"
    ):
        return None
    joined = opened.func.value if isinstance(opened.func, ast.Attribute) else None
    filename = (
        joined.right.value
        if isinstance(joined, ast.BinOp) and isinstance(joined.right, ast.Constant)
        else None
    )
    if (
        not isinstance(filename, str)
        or not filename
        or filename in {".", ".."}
        or any(c in filename for c in ("/", "\\", "\0"))
    ):
        return None
    # This static filesystem model supports short ASCII components. Surrogates
    # and oversized components can deterministically fail before the assertion;
    # broader platform filename semantics remain outside the witness contract.
    try:
        filename_bytes = filename.encode("ascii")
    except UnicodeEncodeError:
        return None
    if len(filename_bytes) > 128:
        return None
    output = write.items[0].optional_vars
    if (
        not isinstance(output, ast.Name)
        or len(write.body) != 1
        or not isinstance(write.body[0], ast.Expr)
    ):
        return None
    dump = write.body[0].value
    if (
        not isinstance(dump, ast.Call)
        or dotted(dump.func) != "json.dump"
        or len(dump.args) != 2
        or dump.keywords
        or dotted(dump.args[1]) != output.id
    ):
        return None
    try:
        payload = literal(dump.args[0])
    except Unsupported:
        return None
    # JSON literal serialization must complete; unsupported values cannot be
    # treated as a successful file operation simply because open came first.
    if not json_literal(payload):
        return None
    # file_effect_candidates has checked exact Path normalization and json.dump.
    phrase = re.search(
        r"which (?:regression|test) (?:checks?|verifies?) (?:the |a )?(.+?) file exists",
        question,
        re.I,
    )
    if not phrase:
        return None
    allowed = set(
        "where does saving save saves create creates creating write writes writing the a an and which test regression checks check verifies file exists same directory filename".split()
    ) | set(re.findall("[a-z]+", phrase[1].lower()))
    if set(re.findall("[a-z]+", question.lower())) - allowed:
        return None
    proof = dict(
        kind="fresh_file_creation",
        test_path=str(tp),
        target_path=str(ip),
        assertion_line=testrow[4],
        guard_line=implrow[4],
        dependencies=sources.dependencies(),
        runtime_verified=False,
        explanation="The resolved filename used by the write is the same literal joined to the test fresh-directory argument; the unconditional trusted write operation causes the asserted file creation. Static fixture witness, not durability or runtime execution.",
    )
    return dict(
        matches=[
            dict(
                path=str(tp),
                blob=testrow[1],
                start_line=testrow[4],
                end_line=testrow[4],
            ),
            dict(
                path=str(ip),
                blob=implrow[1],
                start_line=implrow[4],
                end_line=implrow[4],
            ),
        ],
        behavior_proof=proof,
        truncated=False,
    )
