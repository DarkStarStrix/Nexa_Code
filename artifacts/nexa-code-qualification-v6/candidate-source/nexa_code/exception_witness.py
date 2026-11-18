"""Fail-closed static witnesses for literal exception fixtures.

This is an interpreter for a deliberately small AST language, not Python
execution. Unsupported syntax, binding or control flow invalidates a candidate.
The caller MUST verify every dependency blob against the selected Git tree
before publishing the returned proof (including dependencies not excerpted).
"""

import ast
from dataclasses import dataclass
from pathlib import PurePosixPath
import re

from .pairing import bindings, dotted
from .receivers import shortlisted_tests


class Unsupported(Exception):
    """Analysis failure; never modeled as an exception in the inspected code."""


@dataclass(frozen=True)
class Reference:
    target: str


@dataclass(frozen=True)
class Function:
    path: PurePosixPath
    node: ast.FunctionDef
    receiver: object = None


@dataclass(frozen=True)
class ClassReference:
    path: PurePosixPath
    node: ast.ClassDef


@dataclass(frozen=True)
class Instance:
    path: PurePosixPath
    node: ast.ClassDef


@dataclass(frozen=True)
class Diagnostic:
    text: str
    origin: object


class Raised(Exception):
    def __init__(self, kind, text, path, line, route):
        self.kind, self.text, self.path, self.line = kind, text, path, line
        self.route = route


class Returned(Exception):
    def __init__(self, value):
        self.value = value


ERRORS = frozenset({"ValueError", "TypeError", "KeyError", "RuntimeError"})
LOCAL_NAMES = object()
GRAMMAR = frozenset(
    "a an the where which what does do is are when and its it this that "
    "test tests assertion assertions checks check verifies verify tested "
    "proves prove shows show reported report reporting rejects reject rejected "
    "raises raise raised error errors exception exceptions diagnostic diagnostics "
    "implementation function method guard".split()
)


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def requested(question, diagnostic, returned):
    """Recognize one diagnostic proposition, requiring every subject word.

    Unknown predicates and extra requested effects remain unsupported. Diagnostic
    spelling alone is never used to infer recording, state or no-launch claims.
    """
    question_words = set(words(question))
    # Temporal, negated and compound effect claims require additional proof
    # obligations even when their vocabulary happens to occur in a diagnostic.
    if question_words & {
        "not",
        "never",
        "without",
        "before",
        "after",
        "unless",
        "only",
        "all",
        "every",
        "any",
        "arbitrary",
        "always",
        "each",
        "regardless",
        "universally",
        "recorded",
        "records",
        "recording",
        "launch",
        "launching",
        "preserves",
        "restores",
        "blocks",
        "blocked",
    }:
        return False
    text = " ".join(words(question))
    tail = ""
    suffix = re.search(
        r" and (?:which|what) (?:test|assertion) (?:checks|verifies) (.+)$", text
    )
    if suffix:
        tail = suffix[1]
        text = text[: suffix.start()]
    elif text.endswith(" and tested"):
        text = text[: -len(" and tested")]
    match = re.fullmatch(r"where (?:is|are) (.+) (rejected|raised|reported)", text)
    if match:
        subject, predicate = match.groups()
    else:
        match = re.fullmatch(r"which (.+) (raises|reports) (.+)", text)
        if not match:
            return False
        first, predicate, last = match.groups()
        subject = first + " " + last
    # Conjunctions are legal only in the consumed test-assertion suffix. They
    # cannot be smuggled into an unrecognized second behavior proposition.
    if set(words(subject + " " + tail)) & {
        "and",
        "or",
        "also",
        "plus",
        "both",
        "either",
    }:
        return False
    subjects = set(words(subject + " " + tail)) - GRAMMAR
    diagnostic_words = set(words(diagnostic))
    if len(subjects) < 2 or not subjects <= diagnostic_words:
        return False
    return (
        predicate in {"reported", "reports"}
        if returned
        else predicate in {"rejected", "raised", "raises"}
    )


class Interpreter:
    def __init__(self, sources):
        self.sources = sources
        self.dependencies = {}
        self.depth = 0
        self.steps = 0
        self.loading = set()
        self.loaded = set()
        self.stack = []

    def load(self, path):
        path = PurePosixPath(path)
        source = self.sources.load(path)
        if not source:
            raise Unsupported()
        self.dependencies[str(path)] = source[0]
        if path in self.loading:
            raise Unsupported()
        if path in self.loaded:
            return source
        self.loading.add(path)
        # Executable module initializers can change bindings/dispatch. A module
        # consisting solely of imports and plain definitions is the supported
        # subset; annotations/default expressions are checked at call sites.
        for node in ast.walk(source[2]):
            if (
                isinstance(node, (ast.FunctionDef, ast.ClassDef))
                and node.decorator_list
            ):
                raise Unsupported()
            if isinstance(node, ast.FunctionDef):
                if node.args.defaults or any(
                    value is not None for value in node.args.kw_defaults
                ):
                    raise Unsupported()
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
                class_names = {
                    n.name
                    for n in source[2].body
                    if isinstance(n, ast.ClassDef) and n.end_lineno < node.lineno
                }
                if any(
                    not isinstance(a, ast.Name)
                    or a.id not in class_names | {"str", "int", "bool", "float"}
                    for a in annotations
                ):
                    raise Unsupported()
            if isinstance(node, ast.ClassDef) and (node.bases or node.keywords):
                raise Unsupported()
            if isinstance(node, ast.ClassDef):
                for member in node.body:
                    if isinstance(member, ast.FunctionDef):
                        continue
                    if (
                        isinstance(member, ast.Expr)
                        and isinstance(member.value, ast.Constant)
                        and isinstance(member.value.value, str)
                    ):
                        continue
                    raise Unsupported()
        for stmt in source[2].body:
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                imports = (
                    [a.name for a in stmt.names]
                    if isinstance(stmt, ast.Import)
                    else [stmt.module]
                )
                if isinstance(stmt, ast.ImportFrom) and (
                    stmt.level or any(a.name == "*" for a in stmt.names)
                ):
                    raise Unsupported()
                for module in imports:
                    if not module:
                        raise Unsupported()
                    parts = module.split(".")
                    for count in range(1, len(parts)):
                        package = PurePosixPath(*parts[:count]) / "__init__.py"
                        if self.sources.load(package):
                            self.load(package)
                    stem = PurePosixPath(*module.split("."))
                    paths = [
                        p
                        for p in (stem.with_suffix(".py"), stem / "__init__.py")
                        if self.sources.load(p)
                    ]
                    if module == "pytest" and not paths:
                        if isinstance(stmt, ast.ImportFrom) and any(
                            a.name != "raises" for a in stmt.names
                        ):
                            raise Unsupported()
                        continue
                    if len(paths) != 1:
                        raise Unsupported()
                    imported = self.load(paths[0])
                    if isinstance(stmt, ast.ImportFrom):
                        if any(a.name not in imported[4] for a in stmt.names):
                            raise Unsupported()
                continue
            if isinstance(stmt, (ast.FunctionDef, ast.ClassDef)):
                continue
            if (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                continue
            raise Unsupported()
        self.loading.remove(path)
        self.loaded.add(path)
        return source

    def global_value(self, path, name):
        source = self.load(path)
        imports, stable, names = source[3:6]
        if name in imports:
            return Reference(imports[name])
        if name in stable:
            matches = [
                n
                for n in source[2].body
                if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == name
            ]
            if len(matches) == 1:
                n = matches[0]
                return (
                    Function(path, n)
                    if isinstance(n, ast.FunctionDef)
                    else ClassReference(path, n)
                )
        if name not in names and name in ERRORS | {"str", "any"}:
            return Reference("builtins." + name)
        raise Unsupported()

    def resolve(self, ref):
        parts = ref.target.split(".")
        if parts[0] in {"pytest", "builtins"}:
            # Local modules can shadow external dependencies/builtins.
            if self.sources.load(PurePosixPath(parts[0] + ".py")) or self.sources.load(
                PurePosixPath(parts[0]) / "__init__.py"
            ):
                raise Unsupported()
            return ref
        if len(parts) < 2:
            raise Unsupported()
        stem = PurePosixPath(*parts[:-1])
        for count in range(1, len(parts) - 1):
            parent = PurePosixPath(*parts[:count]) / "__init__.py"
            if self.sources.load(parent):
                src = self.load(parent)
                if parts[count] in src[5] or "__getattr__" in src[5]:
                    raise Unsupported()
        candidates = [
            p
            for p in (stem.with_suffix(".py"), stem / "__init__.py")
            if self.sources.load(p)
        ]
        if len(candidates) != 1:
            raise Unsupported()
        value = self.global_value(candidates[0], parts[-1])
        if isinstance(value, Reference):
            raise Unsupported()  # Reexport cycles/extra forwarding unsupported.
        return value

    def instance(self, path, cls):
        if cls.decorator_list or cls.bases or cls.keywords:
            raise Unsupported()
        if any(
            not isinstance(n, ast.FunctionDef) or n.name.startswith("__")
            for n in cls.body
        ):
            raise Unsupported()
        return Instance(path, cls)

    def value(self, node, env, path):
        self.steps += 1
        if self.steps > 200:
            raise Unsupported()
        if isinstance(node, ast.Constant) and type(node.value) in (
            str,
            int,
            float,
            bool,
            type(None),
        ):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in env:
                return env[node.id]
            if node.id in env.get(LOCAL_NAMES, set()):
                raise Unsupported()
            return self.global_value(path, node.id)
        if isinstance(node, (ast.List, ast.Tuple)):
            return [self.value(n, env, path) for n in node.elts]
        if isinstance(node, ast.Dict) and all(k is not None for k in node.keys):
            pairs = [
                (self.value(k, env, path), self.value(v, env, path))
                for k, v in zip(node.keys, node.values)
            ]
            if any(type(key) not in (str, int, bool, type(None)) for key, _ in pairs):
                raise Unsupported()
            return dict(pairs)
        if isinstance(node, ast.JoinedStr):
            result = ""
            for n in node.values:
                if isinstance(n, ast.Constant) and isinstance(n.value, str):
                    result += n.value
                elif (
                    isinstance(n, ast.FormattedValue)
                    and n.conversion == -1
                    and n.format_spec is None
                ):
                    val = self.value(n.value, env, path)
                    if type(val) not in (str, int, bool):
                        raise Unsupported()
                    result += str(val)
                else:
                    raise Unsupported()
            return result
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not self.truth(self.value(node.operand, env, path))
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            a, b = (
                self.value(node.left, env, path),
                self.value(node.comparators[0], env, path),
            )
            if type(a) not in (str, int, float, bool, type(None)) or type(b) not in (
                str,
                int,
                float,
                bool,
                type(None),
            ):
                raise Unsupported()
            op = node.ops[0]
            if isinstance(op, ast.Eq):
                return a == b
            if isinstance(op, ast.NotEq):
                return a != b
            if (
                isinstance(op, ast.Lt)
                and type(a) is type(b)
                and type(a) in (int, float, str)
            ):
                return a < b
            raise Unsupported()
        if isinstance(node, ast.Attribute):
            base = self.value(node.value, env, path)
            if isinstance(base, Reference):
                return Reference(base.target + "." + node.attr)
            if isinstance(base, Instance):
                methods = [n for n in base.node.body if n.name == node.attr]
                if len(methods) == 1:
                    return Function(base.path, methods[0], base)
            raise Unsupported()
        if isinstance(node, ast.Call):
            target = self.value(node.func, env, path)
            if isinstance(target, Reference):
                target = self.resolve(target)
            if (
                isinstance(target, Reference)
                and target.target == "builtins.str"
                and len(node.args) == 1
                and not node.keywords
            ):
                value = self.value(node.args[0], env, path)
                if isinstance(value, Raised):
                    return Diagnostic(value.text, value)
                raise Unsupported()
            args = [self.value(a, env, path) for a in node.args]
            kwargs = {k.arg: self.value(k.value, env, path) for k in node.keywords}
            if None in kwargs or len(kwargs) != len(node.keywords):
                raise Unsupported()
            if isinstance(target, ClassReference):
                if args or kwargs:
                    raise Unsupported()
                return self.instance(target.path, target.node)
            if isinstance(target, Function):
                # Forward only unchanged parameters, never modified literals or
                # computed expressions hidden inside a wrapper.
                if self.depth and any(
                    not isinstance(a, ast.Name)
                    for a in [*node.args, *(k.value for k in node.keywords)]
                ):
                    raise Unsupported()
                return self.call(target, args, kwargs, node, path)
            raise Unsupported()
        raise Unsupported()

    @staticmethod
    def truth(value):
        if type(value) not in (str, int, float, bool, type(None), list, dict):
            raise Unsupported()
        return bool(value)

    def call(self, fn, args, kwargs, invocation, invocation_path):
        node = fn.node
        if (
            self.depth >= 2
            or node.decorator_list
            or node.args.defaults
            or node.args.kw_defaults
            or node.args.kwonlyargs
            or node.args.vararg
            or node.args.kwarg
            or node.args.posonlyargs
        ):
            raise Unsupported()
        if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(node)):
            raise Unsupported()
        parameters = [a.arg for a in node.args.args]
        if fn.receiver is not None:
            args = [fn.receiver, *args]
        if (
            len(args) > len(parameters)
            or set(kwargs) - set(parameters)
            or set(parameters[: len(args)]) & set(kwargs)
        ):
            raise Unsupported()
        env = dict(zip(parameters, args))
        env.update(kwargs)
        if set(env) != set(parameters):
            raise Unsupported()
        # Reject shadowing/rebinding before interpreting: function-level Python
        # locals are lexical even if their assignments are on an untaken branch.
        _, _, names = bindings(node, fn.path)
        if (names - set(parameters)) & set(self.load(fn.path)[3]):
            raise Unsupported()
        env[LOCAL_NAMES] = names
        self.depth += 1
        self.stack.append(
            dict(
                path=str(fn.path),
                function=(fn.receiver.node.name + "." if fn.receiver else "")
                + node.name,
                definition_line=node.lineno,
                definition_end=node.end_lineno,
                invocation_path=str(invocation_path),
                call_line=invocation.lineno,
                expression=dotted(invocation.func),
                literal_inputs={
                    name: value
                    for name, value in env.items()
                    if isinstance(name, str)
                    and type(value) in (str, int, float, bool, type(None))
                },
            )
        )
        try:
            self.block(node.body, env, fn.path)
        except Returned as ret:
            return ret.value
        finally:
            self.stack.pop()
            self.depth -= 1
        return None

    def block(self, body, env, path):
        for stmt in body:
            if isinstance(stmt, ast.If):
                self.block(
                    stmt.body
                    if self.truth(self.value(stmt.test, env, path))
                    else stmt.orelse,
                    env,
                    path,
                )
            elif (
                isinstance(stmt, ast.Raise)
                and stmt.cause is None
                and isinstance(stmt.exc, ast.Call)
            ):
                call = stmt.exc
                target = self.value(call.func, env, path)
                if (
                    not isinstance(target, Reference)
                    or target.target not in {"builtins." + n for n in ERRORS}
                    or len(call.args) != 1
                    or call.keywords
                ):
                    raise Unsupported()
                message = self.value(call.args[0], env, path)
                if not isinstance(message, str):
                    raise Unsupported()
                raise Raised(
                    target.target.split(".")[-1],
                    message,
                    path,
                    stmt.lineno,
                    list(self.stack),
                )
            elif isinstance(stmt, ast.Return):
                raise Returned(
                    self.value(stmt.value, env, path) if stmt.value else None
                )
            elif isinstance(stmt, ast.Expr):
                if isinstance(stmt.value, ast.Constant) and isinstance(
                    stmt.value.value, str
                ):
                    continue
                self.value(stmt.value, env, path)
            elif (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
            ):
                name = stmt.targets[0].id
                if name in env:
                    raise Unsupported()
                env[name] = self.value(stmt.value, env, path)
            elif (
                isinstance(stmt, ast.Try)
                and not stmt.orelse
                and not stmt.finalbody
                and len(stmt.handlers) == 1
            ):
                handler = stmt.handlers[0]
                target = self.value(handler.type, env, path) if handler.type else None
                if not isinstance(target, Reference) or target.target not in {
                    "builtins." + n for n in ERRORS
                }:
                    raise Unsupported()
                try:
                    self.block(stmt.body, env, path)
                except Raised as exc:
                    if (
                        target.target != "builtins." + exc.kind
                        or not handler.name
                        or handler.name in env
                    ):
                        raise Unsupported()
                    env[handler.name] = exc
                    self.block(handler.body, env, path)
                    del env[handler.name]
            else:
                raise Unsupported()

    def diagnostic_assertion(self, stmt, env, path):
        # Exact causal shape: any('literal' in item for item in returned_list).
        node = stmt.test
        if not isinstance(node, ast.Call) or len(node.args) != 1 or node.keywords:
            raise Unsupported()
        target = self.value(node.func, env, path)
        if target != Reference("builtins.any"):
            raise Unsupported()
        gen = node.args[0]
        if not isinstance(gen, ast.GeneratorExp) or len(gen.generators) != 1:
            raise Unsupported()
        loop = gen.generators[0]
        if loop.ifs or loop.is_async or not isinstance(loop.target, ast.Name):
            raise Unsupported()
        expression = gen.elt
        if (
            not isinstance(expression, ast.Compare)
            or len(expression.ops) != 1
            or not isinstance(expression.ops[0], ast.In)
            or not isinstance(expression.left, ast.Constant)
            or not isinstance(expression.left.value, str)
            or dotted(expression.comparators[0]) != loop.target.id
        ):
            raise Unsupported()
        values = self.value(loop.iter, env, path)
        if (
            not isinstance(values, list)
            or len(values) != 1
            or not isinstance(values[0], Diagnostic)
        ):
            raise Unsupported()
        diagnostic = values[0]
        if not expression.left.value or expression.left.value not in diagnostic.text:
            raise Unsupported()
        return diagnostic.origin

    def unique_guard(self, exc):
        """Keep legacy conservative admission even for unreachable duplicates."""
        possible = 0
        for step in exc.route:
            tree = self.load(step["path"])[2]
            candidates = [
                n
                for n in ast.walk(tree)
                if isinstance(n, ast.FunctionDef)
                and n.lineno == step["definition_line"]
            ]
            if len(candidates) != 1:
                raise Unsupported()
            for node in ast.walk(candidates[0]):
                if not isinstance(node, ast.Raise) or not isinstance(
                    node.exc, ast.Call
                ):
                    continue
                call = node.exc
                if dotted(call.func) != exc.kind:
                    continue
                if len(call.args) != 1 or call.keywords:
                    raise Unsupported()
                message = call.args[0]
                if isinstance(message, ast.Constant) and isinstance(message.value, str):
                    possible += message.value == exc.text
                elif isinstance(message, ast.JoinedStr):
                    fragments = [
                        n.value
                        for n in message.values
                        if isinstance(n, ast.Constant) and isinstance(n.value, str)
                    ]
                    possible += all(fragment in exc.text for fragment in fragments)
                else:
                    raise Unsupported()
        if possible != 1:
            raise Unsupported()


def exception_witness(sources, question, lookup):
    """Return two ranked hits plus a typed, dependency-bearing static witness.

    Discovery is bounded to 24 candidate test files. Equal successful witnesses
    abstain rather than selecting by incidental ranking. This function does not
    claim the tests were executed, or that other inputs have the same behavior.
    """
    # Compile the supported claim before candidate discovery. This check uses
    # no source text and grants no witness; it only avoids scanning tests for
    # unsupported question forms.
    if not (
        requested(question, question, False) or requested(question, question, True)
    ):
        return None
    rows = lookup("path : tests AND body : (raises OR assert)", 24)
    witnesses = []
    for path, source, test in shortlisted_tests(sources, rows, limit=24):
        try:
            engine = Interpreter(sources)
            engine.load(path)
            for parent in path.parents:
                conftest = parent / "conftest.py"
                if sources.load(conftest):
                    # Fixture injection and hooks can mutate imports/receivers
                    # before the test even when it requests no parameters.
                    raise Unsupported()
            if any(
                isinstance(n, ast.FunctionDef)
                and n.name.startswith(("setup_", "teardown_", "pytest_"))
                for n in source[2].body
            ):
                raise Unsupported()
            if (
                test.decorator_list
                or test.args.posonlyargs
                or test.args.args
                or test.args.kwonlyargs
                or test.args.vararg
                or test.args.kwarg
            ):
                raise Unsupported()
            env = {}
            _, _, local_names = bindings(test, path)
            if local_names & set(source[3]):
                raise Unsupported()
            env[LOCAL_NAMES] = local_names
            observations = []
            for stmt in test.body:
                if isinstance(stmt, ast.With):
                    if (
                        len(stmt.items) != 1
                        or len(stmt.body) != 1
                        or stmt.items[0].optional_vars is not None
                        or not isinstance(stmt.body[0], ast.Expr)
                    ):
                        raise Unsupported()
                    ctx = stmt.items[0].context_expr
                    if (
                        not isinstance(ctx, ast.Call)
                        or len(ctx.args) != 1
                        or len(ctx.keywords) != 1
                        or ctx.keywords[0].arg != "match"
                    ):
                        raise Unsupported()
                    receiver = engine.value(ctx.func, env, path)
                    if not isinstance(receiver, Reference) or engine.resolve(
                        receiver
                    ) != Reference("pytest.raises"):
                        raise Unsupported()
                    kind = engine.value(ctx.args[0], env, path)
                    pattern = engine.value(ctx.keywords[0].value, env, path)
                    if (
                        not isinstance(kind, Reference)
                        or kind.target not in {"builtins." + n for n in ERRORS}
                        or not isinstance(pattern, str)
                        or not pattern
                        or re.search(r"[.\\^$*+?{}\[\]|()]", pattern)
                    ):
                        raise Unsupported()
                    try:
                        engine.value(stmt.body[0].value, env, path)
                    except Raised as exc:
                        if (
                            kind.target != "builtins." + exc.kind
                            or pattern not in exc.text
                        ):
                            raise Unsupported()
                        observations.append((stmt.body[0].lineno, exc, False))
                    else:
                        raise Unsupported()
                elif isinstance(stmt, ast.Assert) and stmt.msg is None:
                    observations.append(
                        (
                            stmt.lineno,
                            engine.diagnostic_assertion(stmt, env, path),
                            True,
                        )
                    )
                else:
                    engine.block([stmt], env, path)
            selected = [
                (line, exc, returned)
                for line, exc, returned in observations
                if requested(question, exc.text, returned)
            ]
            if len(selected) != 1:
                raise Unsupported()
            line, exc, returned = selected[0]
            engine.unique_guard(exc)
            dependency_list = [
                dict(path=p, blob=oid) for p, oid in sorted(engine.dependencies.items())
            ]
            target_source = engine.load(exc.path)
            proof = dict(
                kind="caught_diagnostic_witness"
                if returned
                else "literal_exception_witness",
                test_path=str(path),
                assertion_line=line,
                target_path=str(exc.path),
                guard_line=exc.line,
                exception=exc.kind,
                diagnostic=exc.text,
                dependencies=dependency_list,
                route=exc.route,
                runtime_verified=False,
                explanation="A bounded static interpreter follows the literal test call to this typed exception and its exact diagnostic assertion; all dependency blobs require Git verification.",
            )
            hits = [
                dict(
                    path=str(path),
                    blob=source[0],
                    start_line=line,
                    end_line=line,
                    evidence="typed exception witness",
                ),
                dict(
                    path=str(exc.path),
                    blob=target_source[0],
                    start_line=exc.line,
                    end_line=exc.line,
                    evidence="typed exception witness",
                ),
            ]
            result = dict(
                matches=hits,
                truncated=False,
                status="supported_relationship",
                behavior_proof=proof,
            )
            if returned or any("." in step["function"] for step in exc.route):
                result["assertion_match"] = dict(
                    test_path=str(path),
                    target_path=str(exc.path),
                    assertion_line=line,
                    guard_line=exc.line,
                    message=exc.text,
                    candidate_route=[step["function"] for step in exc.route],
                )
            elif exc.route:
                first = exc.route[0]
                edge = dict(
                    test_path=str(path),
                    call_line=line,
                    expression=first["expression"],
                    target_path=first["path"],
                    definition_line=first["definition_line"],
                    definition_end=first["definition_end"],
                    diagnostic_match=True,
                )
                if len(exc.route) == 2:
                    child = exc.route[1]
                    edge["forwarded_guard"] = dict(
                        path=str(exc.path),
                        blob=target_source[0],
                        guard_line=exc.line,
                        wrapper_blob=engine.dependencies[first["path"]],
                        wrapper_call_line=child["call_line"],
                    )
                for hit in hits:
                    hit["static_test_call"] = edge
            witnesses.append(result)
        except (Unsupported, Raised, Returned, RecursionError):
            continue
    return witnesses[0] if len(witnesses) == 1 else None
