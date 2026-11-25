"""Fail-closed static witnesses for literal exception fixtures.

This is an interpreter for a deliberately small AST language, not Python
execution. Unsupported syntax, binding or control flow invalidates a candidate.
The caller MUST verify every dependency blob against the selected Git tree
before publishing the returned proof (including dependencies not excerpted).
"""

import ast
from dataclasses import dataclass, field
import math
from pathlib import PurePosixPath
import re

from .extract import words as source_words
from .pairing import bindings, dotted, local_nodes
from .proof_integrity import ancestor_setup_is_inert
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
    closure: dict | None = field(default=None, compare=False, repr=False)
    closure_owner: tuple[int, int] | None = None


@dataclass(frozen=True)
class ClassReference:
    path: PurePosixPath
    node: ast.ClassDef


@dataclass(frozen=True)
class Instance:
    path: PurePosixPath
    node: ast.ClassDef
    fields: dict | None = None
    writes: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Diagnostic:
    text: str
    origin: object


@dataclass(frozen=True)
class EnumMember:
    path: PurePosixPath
    owner: str
    name: str


@dataclass(frozen=True)
class StateReceipt:
    fields: dict
    cause: object
    path: PurePosixPath
    line: int


class Raised(Exception):
    def __init__(self, kind, text, path, line, route, cause=None):
        self.kind, self.text, self.path, self.line = kind, text, path, line
        self.route = route
        self.cause = cause


class Returned(Exception):
    def __init__(self, value):
        self.value = value


ERRORS = frozenset({"ValueError", "TypeError", "KeyError", "RuntimeError"})
TRUSTED_IMPORTS = {
    "pytest": {"raises"}, "unittest": {"TestCase"}, "dataclasses": {"dataclass", "field"},
    "unittest.mock": {"patch"}, "enum": {"Enum"}, "types": {"SimpleNamespace"}, "time": {"sleep"},
}
LOCAL_NAMES = object()
CAPTURED_NAMES = object()
UNINITIALIZED = object()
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


def literal_field_value(value):
    if type(value) is int:
        return value.bit_length() <= 1024
    if type(value) is float:
        return math.isfinite(value)
    return type(value) in (str, bool, type(None))


def bound_import(source, expr, target, before):
    head, dot, tail = dotted(expr).partition(".")
    return source[3].get(head, "") + dot + tail == target and any(
        isinstance(stmt, (ast.Import, ast.ImportFrom)) and stmt.lineno < before
        and any((alias.asname or alias.name.split(".")[0]) == head for alias in stmt.names)
        for stmt in source[2].body
    )


def initial_getters(source, cls):
    """Recognize only an unshadowed property that returns a backing field."""
    _, stable, names = bindings(cls, PurePosixPath("."))
    if "property" in names | source[5]:
        return {}
    getters = {}
    for method in cls.body:
        if (not isinstance(method, ast.FunctionDef) or method.name not in stable
                or method.name.startswith("__") or [dotted(d) for d in method.decorator_list] != ["property"]
                or len(method.args.args) != 1 or method.args.args[0].arg != "self"
                or method.args.posonlyargs or method.args.defaults or method.args.kwonlyargs
                or method.args.vararg or method.args.kwarg):
            continue
        body = method.body[int(ast.get_docstring(method) is not None):]
        if (len(body) == 1 and isinstance(body[0], ast.Return)
                and isinstance(value := body[0].value, ast.Attribute) and dotted(value.value) == "self"
                and value.attr.startswith("_") and not value.attr.startswith("__")):
            getters[method.name] = method, value.attr
    if getters.keys() & {field for _, field in getters.values()}:
        raise Unsupported()
    return getters


def dataclass_fields(source, cls, *, properties=False):
    """Verify initialization with literal defaults and a safe immutable factory."""
    if (cls not in source[2].body or cls.bases or cls.keywords or len(cls.decorator_list) != 1
            or not bound_import(source, cls.decorator_list[0], "dataclasses.dataclass", cls.lineno)):
        raise Unsupported()
    fields = {}
    hook = None
    getters = {method for method, _ in initial_getters(source, cls).values()} if properties else set()
    body = cls.body[1:] if ast.get_docstring(cls) is not None else cls.body
    for member in body:
        if member in getters:
            continue
        if isinstance(member, ast.FunctionDef) and member.name == "__post_init__" and hook is None:
            hook = member
            continue
        if not (isinstance(member, ast.AnnAssign) and member.simple and isinstance(member.target, ast.Name)
                and isinstance(member.annotation, ast.Name) and member.annotation.id in {"int", "float", "str", "bool", "tuple"}
                and member.annotation.id not in source[5] and member.annotation.id not in fields):
            raise Unsupported()
        name, initializer = member.target.id, member.value
        if name in fields or name.startswith("__"):
            raise Unsupported()
        if isinstance(initializer, ast.Constant) and literal_field_value(initializer.value):
            fields[name] = initializer.value
        elif (isinstance(initializer, ast.Call) and not initializer.args and len(initializer.keywords) == 1
              and initializer.keywords[0].arg == "default_factory"
              and dotted(initializer.keywords[0].value) == "tuple" and "tuple" not in source[5]
              and "tuple" not in fields and dotted(initializer.func).split(".")[0] not in fields
              and bound_import(source, initializer.func, "dataclasses.field", cls.lineno)):
            fields[name] = ()
        else:
            raise Unsupported()
    if hook is None or not fields or len(hook.args.args) != 1 or hook.args.args[0].arg != "self":
        raise Unsupported()
    return fields, hook


def enum_fields(source, cls):
    if (cls not in source[2].body or cls.keywords or cls.decorator_list or len(cls.bases) != 1
            or not bound_import(source, cls.bases[0], "enum.Enum", cls.lineno)):
        raise Unsupported()
    fields = {}
    body = cls.body[1:] if ast.get_docstring(cls) is not None else cls.body
    for member in body:
        if not (isinstance(member, ast.Assign) and len(member.targets) == 1
                and isinstance(member.targets[0], ast.Name) and member.targets[0].id.isupper()
                and isinstance(member.value, ast.Constant) and type(member.value.value) in (str, int)
                and literal_field_value(member.value.value)):
            raise Unsupported()
        name, value = member.targets[0].id, member.value.value
        if name in fields or name.startswith("_") or value in fields.values():
            raise Unsupported()
        fields[name] = value
    return fields


def function_defaults(node):
    """Accept only defaults whose definition-time value is a bounded literal."""
    arguments = node.args
    positioned = [*arguments.posonlyargs, *arguments.args]
    positional = zip(positioned[len(positioned) - len(arguments.defaults):], arguments.defaults)
    keyword_only = zip(arguments.kwonlyargs, arguments.kw_defaults)
    defaults = {}
    for argument, value in (*positional, *keyword_only):
        if value is None:  # AST sentinel for a required keyword-only argument.
            continue
        if not isinstance(value, ast.Constant) or not literal_field_value(value.value):
            raise Unsupported()
        defaults[argument.arg] = value.value
    return defaults


def import_time_nodes(scope):
    """Walk module and class execution without entering deferred function bodies."""
    for node in local_nodes(scope):
        yield node
        if isinstance(node, ast.ClassDef):
            yield from import_time_nodes(node)


class Interpreter:
    def __init__(self, sources, *, state_mode=False, initial_property_mode=False):
        self.sources = sources
        self.dependencies = {}
        self.depth = 0
        self.steps = 0
        self.loading = set()
        self.loaded = set()
        self.postponed_annotations = set()
        self.module_literals = {}
        self.stack = []
        self.state_mode = state_mode
        self.initial_property_mode = initial_property_mode
        self.caught = []
        self.forbidden_call = None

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
        # Python's future directive must immediately follow the module docstring
        # and cannot name additional features within this proof subset.
        definitions = source[2].body
        first = definitions[int(ast.get_docstring(source[2]) is not None):][:1]
        postponed = next((statement for statement in first
                          if isinstance(statement, ast.ImportFrom)
                          and statement.level == 0 and statement.module == "__future__"
                          and len(statement.names) == 1 and statement.names[0].name == "annotations"
                          and statement.names[0].asname is None), None)
        if postponed is not None and any(self.sources.load(local) for local in (
            PurePosixPath("__future__.py"), PurePosixPath("__future__") / "__init__.py",
        )):
            raise Unsupported()
        getters = set()
        if self.initial_property_mode:
            for cls in source[2].body:
                if isinstance(cls, ast.ClassDef) and cls.decorator_list:
                    getters.update(method for method, _ in initial_getters(source, cls).values())
        for node in import_time_nodes(source[2]):
            if (
                isinstance(node, (ast.FunctionDef, ast.ClassDef))
                and node.decorator_list
            ):
                if isinstance(node, ast.ClassDef):
                    dataclass_fields(source, node, properties=self.initial_property_mode)
                elif node not in getters:
                    raise Unsupported()
            if isinstance(node, ast.FunctionDef):
                function_defaults(node)
                if postponed is not None:
                    continue
                annotations = [
                    a.annotation
                    for a in [
                        *node.args.posonlyargs,
                        *node.args.args,
                        *node.args.kwonlyargs,
                        node.args.vararg,
                        node.args.kwarg,
                    ]
                    if a is not None and a.annotation is not None
                ]
                if node.returns and not (isinstance(node.returns, ast.Constant) and node.returns.value is None):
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
                if not self.state_mode:
                    raise Unsupported()
                enum_fields(source, node)
                continue
            if isinstance(node, ast.ClassDef) and not node.decorator_list:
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
        literals = {}
        for stmt in definitions:
            if stmt is postponed:
                continue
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
                    if module in TRUSTED_IMPORTS:
                        if paths or (len(parts) > 1 and any(self.sources.load(p) for p in (
                            PurePosixPath(parts[0] + ".py"), PurePosixPath(parts[0]) / "__init__.py"
                        ))) or (isinstance(stmt, ast.ImportFrom) and any(
                            a.name not in TRUSTED_IMPORTS[module] for a in stmt.names
                        )):
                            raise Unsupported()
                        continue
                    if len(paths) > 1 or (not paths and not isinstance(stmt, ast.ImportFrom)):
                        raise Unsupported()
                    imported = self.load(paths[0]) if paths else None
                    if isinstance(stmt, ast.ImportFrom):
                        for alias in stmt.names:
                            if imported and alias.name in imported[4]:
                                name = alias.asname or alias.name
                                imported_literals = self.module_literals[paths[0]]
                                if name in source[4] and alias.name in imported_literals:
                                    literals[name] = imported_literals[alias.name]
                                continue
                            if imported and (paths[0].name != "__init__.py" or {alias.name, "__getattr__"} & imported[5]):
                                raise Unsupported()
                            submodule = stem / alias.name
                            files = [p for p in (submodule.with_suffix(".py"), submodule / "__init__.py")
                                     if self.sources.load(p)]
                            if len(files) != 1:
                                raise Unsupported()
                            self.load(files[0])
                continue
            if isinstance(stmt, (ast.FunctionDef, ast.ClassDef)):
                continue
            if (
                isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(target := stmt.targets[0], ast.Name)
                and target.id in source[4] and not target.id.startswith("__")
                and isinstance(stmt.value, ast.Constant) and literal_field_value(stmt.value.value)
            ):
                literals[target.id] = stmt.value.value
                continue
            if (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                continue
            raise Unsupported()
        self.loading.remove(path)
        self.module_literals[path] = literals
        self.loaded.add(path)
        if postponed is not None:
            self.postponed_annotations.add(path)
        return source

    def global_value(self, path, name):
        source = self.load(path)
        imports, stable, names = source[3:6]
        literals = self.module_literals[PurePosixPath(path)]
        if name in literals:
            return literals[name]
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
        if name not in names and name in ERRORS | {"str", "any", "isinstance"}:
            return Reference("builtins." + name)
        raise Unsupported()

    def resolve(self, ref):
        parts = ref.target.split(".")
        if parts[0] in TRUSTED_IMPORTS or parts[0] == "builtins":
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
        if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.Or, ast.And)):
            for expression in node.values[:-1]:
                operand = self.value(expression, env, path)
                if self.truth(operand) == isinstance(node.op, ast.Or):
                    return operand
            return self.value(node.values[-1], env, path)
        if isinstance(node, ast.Compare):
            left = self.value(node.left, env, path)
            for op, expression in zip(node.ops, node.comparators):
                right = self.value(expression, env, path)
                if not self.compare(left, op, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.Attribute):
            base = self.value(node.value, env, path)
            if self.state_mode and node.attr.isupper():
                enum_class = self.resolve(base) if isinstance(base, Reference) else base
                if isinstance(enum_class, ClassReference):
                    if node.attr in enum_fields(self.load(enum_class.path), enum_class.node):
                        return EnumMember(enum_class.path, enum_class.node.name, node.attr)
                    raise Unsupported()
            if isinstance(base, Reference):
                return Reference(base.target + "." + node.attr)
            if isinstance(base, Instance):
                if base.fields is not None and node.attr in base.fields:
                    return base.fields[node.attr]
                methods = [n for n in base.node.body if isinstance(n, ast.FunctionDef) and n.name == node.attr]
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
            if self.state_mode and target == Reference("types.SimpleNamespace"):
                if (not self.caught or not self.stack or node.args
                        or any(kw.arg is None or kw.arg.startswith("_") for kw in node.keywords)):
                    raise Unsupported()
                values = {kw.arg: self.value(kw.value, env, path) for kw in node.keywords}
                if len(values) != len(node.keywords) or not all(
                    isinstance(value, (EnumMember, Diagnostic)) or literal_field_value(value)
                    for value in values.values()
                ):
                    raise Unsupported()
                return StateReceipt(values, self.caught[-1], path, node.lineno)
            args, kwargs = self.call_arguments(node, env, path)
            if isinstance(target, ClassReference):
                if target.node.decorator_list:
                    source = self.load(target.path)
                    defaults, hook = dataclass_fields(source, target.node, properties=self.initial_property_mode)
                    names = list(defaults)
                    positional = dict(zip(names, args))
                    if (len(args) > len(names) or kwargs.keys() - defaults.keys() or kwargs.keys() & positional.keys()
                            or not all(literal_field_value(value) for value in [*args, *kwargs.values()])):
                        raise Unsupported()
                    defaults.update(positional)
                    defaults.update(kwargs)
                    if self.initial_property_mode:
                        for _, field in initial_getters(source, target.node).values():
                            defaults.setdefault(field, UNINITIALIZED)
                    receiver = Instance(target.path, target.node, defaults)
                    if self.call(Function(target.path, hook, receiver), [], {}, node, path) is not None:
                        raise Unsupported()
                    return receiver
                if args or kwargs:
                    raise Unsupported()
                return self.instance(target.path, target.node)
            if isinstance(target, Function):
                if target == self.forbidden_call:
                    raise Unsupported()
                # Forward only unchanged parameters, never modified literals or
                # computed expressions hidden inside a wrapper.
                if self.depth and any(
                    not isinstance(a.value if isinstance(a, ast.Starred) else a, ast.Name)
                    for a in [*node.args, *(k.value for k in node.keywords)]
                ):
                    raise Unsupported()
                return self.call(target, args, kwargs, node, path)
            raise Unsupported()
        raise Unsupported()

    def call_arguments(self, call, env, path):
        """Expand only already modeled plain variadic collections."""
        args = []
        for value in call.args:
            if isinstance(value, ast.Starred):
                if not isinstance(value.value, ast.Name):
                    raise Unsupported()
                packed = self.value(value.value, env, path)
                if type(packed) is not tuple or len(args) + len(packed) > 32:
                    raise Unsupported()
                args.extend(packed)
            else:
                args.append(self.value(value, env, path))
        kwargs = {}
        for keyword in call.keywords:
            if keyword.arg is None:
                if not isinstance(keyword.value, ast.Name):
                    raise Unsupported()
                packed = self.value(keyword.value, env, path)
                if (type(packed) is not dict or len(kwargs) + len(packed) > 32
                        or any(type(name) is not str for name in packed)
                        or kwargs.keys() & packed.keys()):
                    raise Unsupported()
                kwargs.update(packed)
            else:
                if keyword.arg in kwargs:
                    raise Unsupported()
                kwargs[keyword.arg] = self.value(keyword.value, env, path)
        return args, kwargs

    @staticmethod
    def compare(left, operation, right):
        primitives = (str, int, float, bool, type(None))
        if type(left) not in primitives or type(right) not in primitives:
            raise Unsupported()
        if isinstance(operation, ast.Eq):
            return left == right
        if isinstance(operation, ast.NotEq):
            return left != right
        if ((type(left) in (int, float) and type(right) in (int, float))
                or (type(left) is str and type(right) is str)):
            if isinstance(operation, ast.Lt):
                return left < right
            if isinstance(operation, ast.LtE):
                return left <= right
        raise Unsupported()

    @staticmethod
    def truth(value):
        if isinstance(value, Instance):
            # Constructors admit only plain local classes or validated
            # dataclasses, neither with a truthiness override.
            return True
        if type(value) not in (str, int, float, bool, type(None), list, tuple, dict):
            raise Unsupported()
        return bool(value)

    def call(self, fn, args, kwargs, invocation, invocation_path):
        node = fn.node
        if (
            self.depth >= 2
            or node.decorator_list
            or node.args.posonlyargs
        ):
            raise Unsupported()
        if any(isinstance(n, (ast.Yield, ast.YieldFrom, ast.Global, ast.Nonlocal))
               for n in local_nodes(node)):
            raise Unsupported()
        positional = [a.arg for a in node.args.args]
        parameters = set(positional) | {a.arg for a in node.args.kwonlyargs}
        if fn.receiver is not None:
            args = [fn.receiver, *args]
        extra_args = args[len(positional):]
        extra_keywords = kwargs.keys() - parameters
        if (
            (extra_args and (not node.args.vararg or len(extra_args) > 32))
            or (extra_keywords and (not node.args.kwarg or len(extra_keywords) > 32))
            or set(positional[:len(args)]) & kwargs.keys()
        ):
            raise Unsupported()
        env = function_defaults(node)
        env.update(zip(positional, args))
        env.update((name, value) for name, value in kwargs.items() if name in parameters)
        if env.keys() != parameters:
            raise Unsupported()
        if node.args.vararg:
            parameters.add(node.args.vararg.arg)
            env[node.args.vararg.arg] = tuple(extra_args)
        if node.args.kwarg:
            parameters.add(node.args.kwarg.arg)
            env[node.args.kwarg.arg] = {name: value for name, value in kwargs.items()
                                      if name in extra_keywords}
        # Reject shadowing/rebinding before interpreting: function-level Python
        # locals are lexical even if their assignments are on an untaken branch.
        _, _, names = bindings(node, fn.path)
        if (names - parameters) & set(self.load(fn.path)[3]):
            raise Unsupported()
        # The local slot wins even before its first assignment. An unresolved
        # outer slot remains lexical, so it cannot fall through to a global.
        closure = fn.closure or {}
        inputs = {name: value for name, value in env.items()
                  if type(value) in (str, int, float, bool, type(None))}
        env.update((name, value) for name, value in closure.items()
                   if isinstance(name, str) and name not in names)
        env[LOCAL_NAMES] = names | closure.get(LOCAL_NAMES, set())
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
                literal_inputs=inputs,
            )
        )
        if fn.closure_owner is not None:
            self.stack[-1]["closure_owner_span"] = fn.closure_owner
        if fn.receiver is not None and fn.receiver.fields:
            self.stack[-1]["initial_fields"] = {name: value for name, value in fn.receiver.fields.items()
                                                 if literal_field_value(value)}
            factories = {name: "tuple" for name, value in fn.receiver.fields.items() if type(value) is tuple}
            if factories:
                self.stack[-1]["initial_factories"] = factories
        try:
            self.block(node.body, env, fn.path, allow_closures=True)
        except Returned as ret:
            return ret.value
        finally:
            self.stack.pop()
            self.depth -= 1
        return None

    def block(self, body, env, path, *, allow_closures=False):
        for stmt in body:
            if allow_closures and isinstance(stmt, ast.FunctionDef):
                arguments = stmt.args
                params = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs,
                          arguments.vararg, arguments.kwarg]
                annotated = stmt.returns is not None or any(
                    arg is not None and arg.annotation is not None for arg in params
                )
                if (stmt.name in env or stmt.decorator_list
                        or (annotated and path not in self.postponed_annotations)):
                    raise Unsupported()
                # Defaults are evaluated when control reaches the declaration,
                # even if the nested function never runs.
                function_defaults(stmt)
                # Block assignments never replace a bound value. Definitions
                # inside branches and exception handlers are outside this model.
                frame = self.stack[-1] if self.stack else None
                owner = (
                    frame.get("closure_owner_span", (frame["definition_line"], frame["definition_end"]))
                    if frame else None
                )
                captured = {name for name in env if isinstance(name, str)}
                env[stmt.name] = Function(path, stmt, closure=env.copy(), closure_owner=owner)
                env[CAPTURED_NAMES] = env.get(CAPTURED_NAMES, set()) | captured
            elif (isinstance(stmt, ast.While) and isinstance(stmt.test, ast.Constant)
                  and stmt.test.value is True and not stmt.orelse):
                # An actual return or exception may leave the first iteration.
                # Falling through would require modeling another iteration.
                self.block(stmt.body, env, path)
                raise Unsupported()
            elif isinstance(stmt, ast.If):
                self.block(
                    stmt.body
                    if self.truth(self.value(stmt.test, env, path))
                    else stmt.orelse,
                    env,
                    path,
                )
            elif (
                isinstance(stmt, ast.Raise)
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
                cause = None
                if stmt.cause is not None:
                    if not self.caught or not isinstance(stmt.cause, ast.Name):
                        raise Unsupported()
                    cause = self.value(stmt.cause, env, path)
                    if cause is not self.caught[-1]:
                        raise Unsupported()
                raise Raised(
                    target.target.split(".")[-1],
                    message,
                    path,
                    stmt.lineno,
                    list(self.stack),
                    cause,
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
            elif (isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name)
                  and isinstance(stmt.op, ast.Add)):
                name = stmt.target.id
                current = env.get(name)
                if (name in env.get(CAPTURED_NAMES, ()) or type(current) is not int
                        or not literal_field_value(current) or not isinstance(stmt.value, ast.Constant)
                        or type(stmt.value.value) is not int or not literal_field_value(stmt.value.value)):
                    raise Unsupported()
                updated = current + stmt.value.value
                if not literal_field_value(updated):
                    raise Unsupported()
                env[name] = updated
            elif (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                  and isinstance(stmt.targets[0], ast.Attribute) and dotted(stmt.targets[0].value) == "self"):
                target = stmt.targets[0]
                receiver = env.get("self")
                if (not isinstance(receiver, Instance) or receiver.fields is None or receiver.path != path
                        or target.attr not in receiver.fields or not self.stack
                        or self.stack[-1]["function"] != receiver.node.name + ".__post_init__"):
                    raise Unsupported()
                value = self.value(stmt.value, env, path)
                if not literal_field_value(value):
                    raise Unsupported()
                receiver.fields[target.attr] = value
                receiver.writes.setdefault(target.attr, []).append(stmt.lineno)
            elif (
                isinstance(stmt, ast.Try)
                and not stmt.orelse
                and not stmt.finalbody
                and len(stmt.handlers) == 1
            ):
                handler = stmt.handlers[0]
                try:
                    self.block(stmt.body, env, path)
                except Raised as exc:
                    # Python resolves the handler type only when an exception
                    # reaches it. A successful return never touches this path.
                    target = self.value(handler.type, env, path) if handler.type else None
                    if (
                        not isinstance(target, Reference) or target.target != "builtins." + exc.kind
                        or (not handler.name and not self.state_mode)
                        or (handler.name and handler.name in env)
                    ):
                        raise Unsupported()
                    if handler.name:
                        env[handler.name] = exc
                    self.caught.append(exc)
                    try:
                        self.block(handler.body, env, path)
                    finally:
                        self.caught.pop()
                        if handler.name:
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


def exception_context(engine, ctx, env, path):
    if not isinstance(ctx, ast.Call):
        raise Unsupported()
    if (len(ctx.args) == 1 and len(ctx.keywords) == 1 and ctx.keywords[0].arg == "match"):
        receiver = engine.value(ctx.func, env, path)
        if isinstance(receiver, Reference) and engine.resolve(receiver) == Reference("pytest.raises"):
            return ctx.args[0], ctx.keywords[0].value
    if (len(ctx.args) == 2 and not ctx.keywords and isinstance(ctx.func, ast.Attribute)
            and ctx.func.attr == "assertRaisesRegex" and isinstance(ctx.func.value, ast.Call)):
        constructor = ctx.func.value
        if not constructor.args and not constructor.keywords:
            fixture = engine.value(constructor.func, env, path)
            if isinstance(fixture, Reference) and engine.resolve(fixture) == Reference("unittest.TestCase"):
                return ctx.args
    raise Unsupported()


def captured_exception_context(engine, item, assertion, env, path, cause_kind=None):
    ctx, binding = item.context_expr, item.optional_vars
    if (not isinstance(binding, ast.Name) or not isinstance(ctx, ast.Call)
            or len(ctx.args) != 1 or ctx.keywords
            or not isinstance(assertion, ast.Assert) or assertion.msg is not None):
        raise Unsupported()
    target = engine.value(ctx.func, env, path)
    if not isinstance(target, Reference) or engine.resolve(target) != Reference("pytest.raises"):
        raise Unsupported()
    if cause_kind:
        check = assertion.test
        if (not isinstance(check, ast.Call) or len(check.args) != 2 or check.keywords
                or engine.value(check.func, env, path) != Reference("builtins.isinstance")
                or dotted(check.args[0]) != binding.id + ".value.__cause__"
                or engine.value(check.args[1], env, path) != Reference("builtins." + cause_kind)):
            raise Unsupported()
        return ctx.args[0], None, False
    comparison = assertion.test
    if not isinstance(comparison, ast.Compare) or len(comparison.ops) != 1:
        raise Unsupported()
    operator = comparison.ops[0]
    if isinstance(operator, ast.In):
        pattern, rendered = comparison.left, comparison.comparators[0]
    elif isinstance(operator, ast.Eq):
        rendered, pattern = comparison.left, comparison.comparators[0]
    else:
        raise Unsupported()
    if (not isinstance(pattern, ast.Constant) or not isinstance(pattern.value, str) or not pattern.value
            or not isinstance(rendered, ast.Call) or len(rendered.args) != 1 or rendered.keywords
            or engine.value(rendered.func, env, path) != Reference("builtins.str")
            or dotted(rendered.args[0]) != binding.id + ".value"):
        raise Unsupported()
    return ctx.args[0], pattern.value, isinstance(operator, ast.Eq)


@dataclass(frozen=True)
class LiteralExceptionClaim:
    call: ast.Call
    exception: str
    cause: str | None
    message: str | None


def literal_exception_claim(question):
    """Parse an explicit call and typed exception without interpreting prose qualifiers."""
    match = re.fullmatch(
        r"\s*(?:show|give|provide|find)\s+(?:the\s+)?(?:source(?:\s+code)?|implementation|code)"
        r"\s+(?:and|plus)\s+(?:the\s+)?test\s+evidence\s+that\s+"
        r"(?P<quote>`?)(?P<call>[A-Za-z_][^`\n]{0,511}\))(?P=quote)\s+raises\s+"
        r"(?P<type_quote>`?)(?P<exception>[A-Za-z_]\w*)(?P=type_quote)"
        r"(?:\s+with\s+(?:(?P<cause_quote>`?)(?P<cause>[A-Za-z_]\w*)(?P=cause_quote)\s+as\s+its\s+cause"
        r"""|(?:a\s+)?message\s+containing\s+(?P<message_quote>['"])(?P<message>[^\r\n\\]{1,160})(?P=message_quote)))?[.!?]?\s*""",
        question, re.I,
    )
    if not match or match["exception"] not in ERRORS or (match["cause"] and match["cause"] not in ERRORS):
        return None
    if match["message"] and match["message_quote"] in match["message"]:
        return None
    try:
        call = ast.parse(match["call"], mode="eval").body
    except (SyntaxError, RecursionError):
        return None
    if not isinstance(call, ast.Call) or not dotted(call.func):
        return None
    if any(not isinstance(node, ast.Constant) or not literal_field_value(node.value)
           for node in [*call.args, *(kw.value for kw in call.keywords)]):
        return None
    keywords = {kw.arg for kw in call.keywords}
    if None in keywords or len(keywords) != len(call.keywords):
        return None
    return LiteralExceptionClaim(call, match["exception"], match["cause"], match["message"])


def literal_invocation_matches(engine, claim, call, env, path):
    expected = claim.call
    if not isinstance(call, ast.Call):
        return False
    actual = engine.value(call.func, env, path)
    if isinstance(actual, Reference):
        actual = engine.resolve(actual)
    if not isinstance(actual, (Function, ClassReference)) or (isinstance(actual, Function) and actual.receiver):
        return False
    module = list(actual.path.with_suffix("").parts)
    if module[-1] == "__init__":
        module.pop()
    if dotted(expected.func) not in {actual.node.name, ".".join([*module, actual.node.name])}:
        return False
    return ([ast.dump(arg) for arg in call.args] == [ast.dump(arg) for arg in expected.args]
            and len(call.keywords) == len(expected.keywords)
            and {kw.arg: ast.dump(kw.value) for kw in call.keywords}
            == {kw.arg: ast.dump(kw.value) for kw in expected.keywords})


def initial_property_claim(question):
    match = re.fullmatch(
        r"\s*(?:show|give|provide)\s+(?:the\s+)?(?:code|source|implementation)\s+and\s+"
        r"(?:the\s+)?test\s+(?:demonstrating|showing|proving|that\s+checks)\s+(?:that\s+)?"
        r"(?:the\s+)?(?P<subject>[A-Za-z][\w -]{1,70}?)\s+starts\s+"
        r"(?:in\s+(?:the\s+)?)?`?(?P<value>[A-Za-z][\w-]{0,40})`?(?:\s+state)?[.?!]?\s*",
        question, re.I,
    )
    return (set(words(match["subject"])), match["value"]) if match else None


def initial_property_result(engine, claim, test, path, source, env):
    subject, initial = claim
    if len(test.body) != 2:
        raise Unsupported()
    assignment, assertion = test.body
    if (not isinstance(assignment, ast.Assign) or len(assignment.targets) != 1
            or not isinstance(assignment.targets[0], ast.Name) or not isinstance(assignment.value, ast.Call)
            or not isinstance(assertion, ast.Assert) or assertion.msg is not None):
        raise Unsupported()
    comparison = assertion.test
    if (not isinstance(comparison, ast.Compare) or len(comparison.ops) != 1
            or not isinstance(comparison.ops[0], ast.Eq) or not isinstance(comparison.left, ast.Attribute)
            or dotted(comparison.left.value) != assignment.targets[0].id
            or not isinstance(comparison.comparators[0], ast.Constant)
            or comparison.comparators[0].value != initial):
        raise Unsupported()
    instance = engine.value(assignment.value, env, path)
    if (not isinstance(instance, Instance) or not instance.node.decorator_list
            or not subject <= set(source_words(instance.node.name))):
        raise Unsupported()
    target = engine.load(instance.path)
    getter = initial_getters(target, instance.node).get(comparison.left.attr)
    if getter is None:
        raise Unsupported()
    method, field = getter
    writes = instance.writes.get(field, [])
    if len(writes) != 1 or instance.fields.get(field) != initial:
        raise Unsupported()
    line = writes[0]
    return dict(
        status="supported_relationship", truncated=False,
        matches=[
            dict(path=str(path), blob=source[0], start_line=assertion.lineno,
                 required_span=(test.lineno, test.end_lineno)),
            dict(path=str(instance.path), blob=target[0], start_line=line,
                 required_span=(instance.node.decorator_list[0].lineno, instance.node.end_lineno)),
        ],
        behavior_proof=dict(
            kind="dataclass_initial_property", test_path=str(path), assertion_line=assertion.lineno,
            target_path=str(instance.path), guard_line=line, property_line=method.lineno,
            property=comparison.left.attr, backing_field=field, observed_value=initial,
            dependencies=[dict(path=p, blob=oid) for p, oid in sorted(engine.dependencies.items())],
            runtime_verified=False,
            explanation="The static fixture follows the constructor's initialization and the read-only property to the same backing field asserted by the test.",
        ),
    )


def normalization_claim(question):
    number = r"[-+]?\d{1,20}(?:\.\d{1,20})?"
    match = re.fullmatch(
        r"\s*(?:show|give|provide)\s+(?:the\s+)?(?:implementation|source)\s+and\s+"
        r"(?:the\s+)?(?:regression|test)\s+assertion\s+for\s+normali[sz]ing\s+"
        rf"([A-Za-z_]\w*)\s*=\s*({number})\s+to\s+([A-Za-z_]\w*)\s*=\s*({number})[.?]?\s*",
        question, re.I,
    )
    if match and match[1] != match[3]:
        return match[1], float(match[2]) if "." in match[2] else int(match[2]), match[3], (
            float(match[4]) if "." in match[4] else int(match[4])
        )
    return None


def normalization_result(engine, claim, test, path, source, env):
    left, initial, right, expected = claim
    if len(test.body) != 2 or initial == expected:
        raise Unsupported()
    assignment, assertion = test.body
    if not (isinstance(assignment, ast.Assign) and len(assignment.targets) == 1
            and isinstance(assignment.targets[0], ast.Name) and isinstance(assignment.value, ast.Call)
            and isinstance(assertion, ast.Assert) and assertion.msg is None
            and isinstance(assertion.test, ast.Compare) and len(assertion.test.ops) == 1
            and isinstance(assertion.test.ops[0], ast.Eq)):
        raise Unsupported()
    name = assignment.targets[0].id
    check = assertion.test
    if {dotted(check.left), dotted(check.comparators[0])} != {f"{name}.{left}", f"{name}.{right}"}:
        raise Unsupported()
    call = assignment.value
    target = engine.value(call.func, env, path)
    if isinstance(target, Reference):
        target = engine.resolve(target)
    if not isinstance(target, ClassReference) or not target.node.decorator_list:
        raise Unsupported()
    kwargs = {kw.arg: kw.value for kw in call.keywords}
    for key, value in ((left, initial), (right, expected)):
        arg = kwargs.get(key)
        if not isinstance(arg, ast.Constant) or type(arg.value) not in (int, float) or arg.value != value:
            raise Unsupported()
    instance = engine.value(call, env, path)
    writes = instance.writes.get(left, [])
    if len(writes) != 1 or right in instance.writes or instance.fields[left] != expected:
        raise Unsupported()
    line = writes[0]
    transfer = [stmt for stmt in ast.walk(instance.node)
                if isinstance(stmt, ast.Assign) and stmt.lineno == line and len(stmt.targets) == 1
                and dotted(stmt.targets[0]) == f"self.{left}" and dotted(stmt.value) == f"self.{right}"]
    if len(transfer) != 1 or not engine.value(check, {**env, name: instance}, path):
        raise Unsupported()
    return dict(
        matches=[
            dict(path=str(path), blob=source[0], start_line=assertion.lineno, end_line=assertion.end_lineno,
                 required_span=(test.lineno, test.end_lineno)),
            dict(path=str(target.path), blob=engine.dependencies[str(target.path)], start_line=line,
                 end_line=transfer[0].end_lineno,
                 required_span=(target.node.decorator_list[0].lineno, target.node.end_lineno)),
        ],
        status="supported_relationship", truncated=False,
        behavior_proof=dict(
            kind="dataclass_field_normalization", test_path=str(path), target_path=str(target.path),
            assertion_line=assertion.lineno, guard_line=line, initial_fields={left: initial, right: expected},
            normalized_field=left, source_field=right, observed_value=instance.fields[left],
            dependencies=[dict(path=p, blob=oid) for p, oid in sorted(engine.dependencies.items())],
            runtime_verified=False,
            explanation="The static fixture binds the literal constructor inputs, follows the field transfer in the resolved initializer, and checks equality on the same instance.",
        ),
    )


def state_claim(question):
    match = re.fullmatch(
        r"\s*(?:show|give|provide)\s+(?:the\s+)?(?:implementation|source)\s+and\s+"
        r"(?:the\s+)?test\s+that\s+([A-Za-z][A-Za-z0-9 _-]{2,80}?)\s+(?:yields|returns)\s+"
        r"`?([A-Za-z_]\w*)\.([A-Za-z_]\w*)`?"
        r"(\s+and\s+includes\s+the\s+diagnostic\s+in\s+the\s+returned\s+receipt)?[.?]?\s*",
        question, re.I,
    )
    return match.groups() if match else None


def state_result(engine, claim, test, path, source, env):
    diagnostic, owner, member, requires_diagnostic = claim
    if len(test.body) not in ({3} if requires_diagnostic else {1, 2}):
        raise Unsupported()
    receipt_name = None
    if len(test.body) == 1:
        assertion = test.body[0]
        invocation = None
    else:
        assignment, assertion = test.body[:2]
        if not (isinstance(assignment, ast.Assign) and len(assignment.targets) == 1
                and isinstance(assignment.targets[0], ast.Name) and isinstance(assignment.value, ast.Call)):
            raise Unsupported()
        receipt_name = assignment.targets[0].id
        invocation = assignment.value
    if not isinstance(assertion, ast.Assert) or assertion.msg is not None:
        raise Unsupported()
    check = assertion.test
    if not (isinstance(check, ast.Compare) and len(check.ops) == 1
            and isinstance(check.ops[0], (ast.Is, ast.Eq)) and isinstance(check.left, ast.Attribute)):
        raise Unsupported()
    if receipt_name is None:
        invocation = check.left.value
        if not isinstance(invocation, ast.Call):
            raise Unsupported()
    elif dotted(check.left.value) != receipt_name:
        raise Unsupported()
    # EnumMember values come only from the verified plain Enum model.
    receipt = engine.value(invocation, env, path)
    expected = engine.value(check.comparators[0], env, path)
    if not (isinstance(receipt, StateReceipt) and isinstance(expected, EnumMember)
            and (expected.owner, expected.name) == (owner, member)
            and receipt.fields.get(check.left.attr) == expected):
        raise Unsupported()
    cause = receipt.cause
    if not isinstance(cause, Raised) or words(cause.text) != words(diagnostic) or len(cause.route) != 2:
        raise Unsupported()
    diagnostic_proof = {}
    if requires_diagnostic:
        error_assertion = test.body[2]
        error = error_assertion.test if isinstance(error_assertion, ast.Assert) and error_assertion.msg is None else None
        if not (isinstance(error, ast.Compare) and len(error.ops) == 1 and isinstance(error.ops[0], ast.Eq)
                and isinstance(error.left, ast.Attribute) and dotted(error.left.value) == receipt_name
                and isinstance(error.comparators[0], ast.Constant) and type(error.comparators[0].value) is str):
            raise Unsupported()
        observed = receipt.fields.get(error.left.attr)
        if not isinstance(observed, Diagnostic) or observed.origin is not cause or observed.text != error.comparators[0].value:
            raise Unsupported()
        diagnostic_proof = dict(diagnostic_field=error.left.attr, diagnostic_assertion_line=error_assertion.lineno)
    wrapper, guard = cause.route
    if (wrapper["path"] != str(receipt.path) or wrapper["invocation_path"] != str(path)
            or wrapper["call_line"] != invocation.lineno
            or not wrapper["definition_line"] <= receipt.line <= wrapper["definition_end"]):
        raise Unsupported()
    engine.unique_guard(cause)
    return dict(
        status="supported_relationship", truncated=False,
        matches=[
            dict(path=str(path), blob=source[0], start_line=assertion.lineno, end_line=assertion.end_lineno,
                 required_span=(test.lineno, test.end_lineno)),
            dict(path=str(receipt.path), blob=engine.dependencies[str(receipt.path)], start_line=receipt.line,
                 end_line=receipt.line, required_span=(wrapper["definition_line"], wrapper["definition_end"])),
            dict(path=str(cause.path), blob=engine.dependencies[str(cause.path)], start_line=cause.line,
                 end_line=cause.line, required_span=(guard["definition_line"], guard["definition_end"])),
        ],
        behavior_proof=dict(
            kind="caught_exception_state", test_path=str(path), assertion_line=assertion.lineno,
            target_path=str(cause.path), guard_line=cause.line, wrapper_path=str(receipt.path),
            state_line=receipt.line, state=f"{owner}.{member}", enum_path=str(expected.path),
            exception=cause.kind, diagnostic=cause.text, route=cause.route,
            dependencies=[dict(path=p, blob=oid) for p, oid in sorted(engine.dependencies.items())],
            runtime_verified=False,
            explanation=("The literal test calls the guard through the resolved wrapper; its caught exception produces the returned enum state and exact diagnostic asserted on the same receipt."
                         if requires_diagnostic else
                         "The literal test calls the guard through the resolved wrapper; its caught exception produces the returned enum state asserted by that test."),
            **diagnostic_proof,
        ),
    )


def preemption_claim(question):
    match = re.fullmatch(
        r"\s*(?:show|give|provide)\s+(?:the\s+)?(?:source|implementation)\s+and\s+(?:the\s+)?test\s+that\s+"
        r"([A-Za-z][A-Za-z0-9 _-]{2,80}?)\s+fails\s+before\s+calling\s+`?([A-Za-z_]\w*)`?[.?]?\s*",
        question, re.I,
    )
    return match.groups() if match else None


def preemption_result(engine, claim, test, path, source, env):
    diagnostic, member = claim
    if len(test.body) != 1 or not isinstance(test.body[0], ast.With):
        raise Unsupported()
    outer = test.body[0]
    if len(outer.items) != 1 or len(outer.body) != 2:
        raise Unsupported()
    item = outer.items[0]
    patch = item.context_expr
    if not (isinstance(item.optional_vars, ast.Name) and isinstance(patch, ast.Call)
            and len(patch.args) == 2 and not patch.keywords and isinstance(patch.args[1], ast.Constant)
            and patch.args[1].value == member):
        raise Unsupported()
    mock = engine.value(patch.func, env, path)
    owner = engine.value(patch.args[0], env, path)
    if (not isinstance(owner, Reference) or not isinstance(mock, Reference)
            or engine.resolve(mock) != Reference("unittest.mock.patch.object")):
        raise Unsupported()
    patched = engine.resolve(Reference(owner.target + "." + member))
    if not isinstance(patched, Function):
        raise Unsupported()
    check, assert_unreached = outer.body
    if not (isinstance(assert_unreached, ast.Expr) and isinstance(assert_unreached.value, ast.Call)
            and dotted(assert_unreached.value.func) == item.optional_vars.id + ".assert_not_called"
            and not assert_unreached.value.args and not assert_unreached.value.keywords
            and isinstance(check, ast.With) and len(check.items) == len(check.body) == 1
            and check.items[0].optional_vars is None and isinstance(check.body[0], ast.Expr)
            and isinstance(check.body[0].value, ast.Call)):
        raise Unsupported()
    invocation = check.body[0].value
    entry = engine.value(invocation.func, env, path)
    if isinstance(entry, Reference):
        entry = engine.resolve(entry)
    if not isinstance(entry, Function) or invocation.args or invocation.keywords or len(entry.node.body) != 2:
        raise Unsupported()
    guard_call, launch = entry.node.body
    if not (isinstance(guard_call, ast.Expr) and isinstance(guard_call.value, ast.Call)
            and isinstance(launch, ast.Return) and isinstance(launch.value, ast.Call)
            and isinstance(launch.value.func, ast.Attribute) and launch.value.func.attr == member):
        raise Unsupported()
    receiver = engine.value(launch.value.func.value, {LOCAL_NAMES: bindings(entry.node, entry.path)[2]}, entry.path)
    if receiver != owner:
        raise Unsupported()
    kind, pattern = exception_context(engine, check.items[0].context_expr, env, path)
    kind = engine.value(kind, env, path)
    pattern = engine.value(pattern, env, path)
    if not isinstance(pattern, str) or not pattern or re.search(r"[.\\^$*+?{}\[\]|()]", pattern):
        raise Unsupported()
    engine.forbidden_call = patched
    try:
        engine.value(invocation, env, path)
    except Raised as exc:
        if (kind != Reference("builtins." + exc.kind) or pattern not in exc.text
                or words(diagnostic) != words(exc.text) or len(exc.route) != 2
                or exc.route[1]["call_line"] != guard_call.value.lineno):
            raise Unsupported()
        engine.unique_guard(exc)
        guard = exc.route[1]
        return dict(
            status="supported_relationship", truncated=False,
            matches=[
                dict(path=str(path), blob=source[0], start_line=assert_unreached.lineno,
                     required_span=(test.lineno, test.end_lineno)),
                dict(path=str(entry.path), blob=engine.dependencies[str(entry.path)], start_line=launch.lineno,
                     required_span=(entry.node.lineno, entry.node.end_lineno)),
                dict(path=str(exc.path), blob=engine.dependencies[str(exc.path)], start_line=exc.line,
                     required_span=(guard["definition_line"], guard["definition_end"])),
            ],
            behavior_proof=dict(
                kind="preempted_call", test_path=str(path), assertion_line=assert_unreached.lineno,
                target_path=str(exc.path), guard_line=exc.line, wrapper_path=str(entry.path),
                wrapper_line=launch.lineno, prevented_call=dotted(launch.value.func),
                exception=exc.kind, diagnostic=exc.text, route=exc.route,
                dependencies=[dict(path=p, blob=oid) for p, oid in sorted(engine.dependencies.items())],
                runtime_verified=False,
                explanation="The resolved guard raises before the later call to the exact mock target. The fixture asserts the diagnostic and that the mock was not called.",
            ),
        )
    raise Unsupported()


def filter_claim(question):
    match = re.fullmatch(
        r"\s*(?:show|give|provide)\s+(?:the\s+)?(?:implementation|source)\s+and\s+(?:the\s+)?test\s+that\s+"
        r"(?:items|entries|records|objects)\s+with\s+`?([A-Za-z_]\w*)`?\s+are\s+excluded\s+by\s+"
        r"`?([A-Za-z_]\w*)`?[.?]?\s*", question, re.I,
    )
    return match.groups() if match else None


def positional_parameters(fn):
    args = fn.args
    if (fn.decorator_list or args.defaults or args.posonlyargs or args.kwonlyargs
            or args.vararg or args.kwarg or args.kw_defaults):
        raise Unsupported()
    return [arg.arg for arg in args.args]


def filter_result(engine, claim, test, path, source, env):
    predicate, method = claim
    if len(test.body) != 2 or predicate.startswith("_"):
        raise Unsupported()
    fixture, assertion = test.body
    if not (isinstance(fixture, ast.Assign) and len(fixture.targets) == 1
            and isinstance(fixture.targets[0], ast.Tuple) and isinstance(fixture.value, ast.Tuple)
            and isinstance(assertion, ast.Assert) and assertion.msg is None
            and isinstance(assertion.test, ast.Compare) and len(assertion.test.ops) == 1
            and isinstance(assertion.test.ops[0], ast.Eq)):
        raise Unsupported()
    names = fixture.targets[0].elts
    constructors = fixture.value.elts
    if (not 2 <= len(names) == len(constructors) <= 8
            or any(not isinstance(name, ast.Name) for name in names)
            or len({name.id for name in names}) != len(names)):
        raise Unsupported()
    fixtures = {}
    cls = None
    for name, ctor in zip(names, constructors):
        if not (isinstance(ctor, ast.Call) and len(ctor.args) == 1 and not ctor.keywords
                and isinstance(ctor.args[0], ast.Constant) and type(ctor.args[0].value) is bool):
            raise Unsupported()
        target = engine.value(ctor.func, env, path)
        if not isinstance(target, ClassReference) or target.path != path or (cls and target.node is not cls):
            raise Unsupported()
        cls = target.node
        fixtures[name.id] = ctor.args[0].value
    if cls.decorator_list or cls.bases or cls.keywords or len(cls.body) != 2:
        raise Unsupported()
    init, read = cls.body
    if (not all(isinstance(node, ast.FunctionDef) for node in cls.body)
            or init.name != "__init__" or read.name != predicate or len(init.body) != 1 or len(read.body) != 1):
        raise Unsupported()
    params = positional_parameters(init)
    write = init.body[0]
    returned = read.body[0]
    if (len(params) != 2 or positional_parameters(read) != params[:1]
            or not isinstance(write, ast.Assign) or len(write.targets) != 1
            or not isinstance(write.targets[0], ast.Attribute) or dotted(write.targets[0].value) != params[0]
            or write.targets[0].attr.startswith("_") or write.targets[0].attr == predicate
            or dotted(write.value) != params[1] or not isinstance(returned, ast.Return)
            or dotted(returned.value) != dotted(write.targets[0])):
        raise Unsupported()
    invoke, expected = assertion.test.left, assertion.test.comparators[0]
    if not (isinstance(invoke, ast.Call) and isinstance(invoke.func, ast.Attribute) and invoke.func.attr == method
            and len(invoke.args) == 1 and isinstance(invoke.args[0], ast.List) and not invoke.keywords
            and isinstance(expected, ast.List) and isinstance(invoke.func.value, ast.Call)
            and not invoke.func.value.args and not invoke.func.value.keywords):
        raise Unsupported()
    inputs = [dotted(item) for item in invoke.args[0].elts]
    if any(not isinstance(item, ast.Name) for item in [*invoke.args[0].elts, *expected.elts]):
        raise Unsupported()
    if len(inputs) != len(fixtures) or set(inputs) != fixtures.keys():
        raise Unsupported()
    retained = [name for name in inputs if not fixtures[name]]
    if not 0 < len(retained) < len(inputs) or [dotted(item) for item in expected.elts] != retained:
        raise Unsupported()
    wrapper = engine.value(invoke.func, env, path)
    if (not isinstance(wrapper, Function) or wrapper.receiver is None
            or wrapper.receiver.fields is not None or len(wrapper.node.body) != 1):
        raise Unsupported()
    params = positional_parameters(wrapper.node)
    forwarded = wrapper.node.body[0]
    if (len(params) != 2 or not isinstance(forwarded, ast.Return) or not isinstance(forwarded.value, ast.Call)
            or len(forwarded.value.args) != 1 or forwarded.value.keywords or dotted(forwarded.value.args[0]) != params[1]):
        raise Unsupported()
    helper = engine.value(forwarded.value.func, {LOCAL_NAMES: bindings(wrapper.node, wrapper.path)[2]}, wrapper.path)
    if isinstance(helper, Reference):
        helper = engine.resolve(helper)
    if not isinstance(helper, Function) or helper.receiver is not None or len(helper.node.body) != 1:
        raise Unsupported()
    params = positional_parameters(helper.node)
    statement = helper.node.body[0]
    if len(params) != 1 or not isinstance(statement, ast.Return) or not isinstance(statement.value, ast.ListComp):
        raise Unsupported()
    comp = statement.value
    if len(comp.generators) != 1:
        raise Unsupported()
    loop = comp.generators[0]
    if (loop.is_async or not isinstance(loop.target, ast.Name) or dotted(loop.iter) != params[0]
            or dotted(comp.elt) != loop.target.id or len(loop.ifs) != 1
            or not isinstance(loop.ifs[0], ast.UnaryOp) or not isinstance(loop.ifs[0].op, ast.Not)):
        raise Unsupported()
    check = loop.ifs[0].operand
    if (not isinstance(check, ast.Call) or check.args or check.keywords
            or dotted(check.func) != f"{loop.target.id}.{predicate}"):
        raise Unsupported()
    return dict(
        status="supported_relationship", truncated=False,
        matches=[
            dict(path=str(path), blob=source[0], start_line=assertion.lineno,
                 required_span=(cls.lineno, test.end_lineno)),
            dict(path=str(wrapper.path), blob=engine.dependencies[str(wrapper.path)], start_line=forwarded.lineno,
                 required_span=(wrapper.node.lineno, wrapper.node.end_lineno)),
            dict(path=str(helper.path), blob=engine.dependencies[str(helper.path)], start_line=statement.lineno,
                 required_span=(helper.node.lineno, helper.node.end_lineno)),
        ],
        behavior_proof=dict(
            kind="identity_filter", test_path=str(path), assertion_line=assertion.lineno,
            target_path=str(helper.path), guard_line=statement.lineno, wrapper_path=str(wrapper.path),
            wrapper_line=forwarded.lineno, predicate=predicate, retained_inputs=retained,
            excluded_inputs=[name for name in inputs if fixtures[name]], runtime_verified=False,
            dependencies=[dict(path=p, blob=oid) for p, oid in sorted(engine.dependencies.items())],
            explanation="The test constructs distinct fixtures with known predicate values. The bound helper retains only input objects for which the predicate is false, and the assertion names those exact objects.",
        ),
    )


def exception_witness(sources, question, lookup):
    """Return two ranked hits plus a typed, dependency-bearing static witness.

    Discovery is bounded to 24 candidate test files. Equal successful witnesses
    abstain rather than selecting by incidental ranking. This function does not
    claim the tests were executed, or that other inputs have the same behavior.
    """
    # Compile the supported claim before candidate discovery. This check uses
    # no source text and grants no witness; it only avoids scanning tests for
    # unsupported question forms.
    normalization = normalization_claim(question)
    initial_property = initial_property_claim(question)
    state = state_claim(question)
    preemption = preemption_claim(question)
    filtering = filter_claim(question)
    literal_call = literal_exception_claim(question)
    if normalization is None and initial_property is None and state is None and preemption is None and filtering is None and literal_call is None and not (
        requested(question, question, False) or requested(question, question, True)
    ):
        return None
    focus = "path : tests AND body : (raises OR assert OR assertraisesregex)"
    if normalization is not None:
        focus = f'path : tests AND body : ("{normalization[0]}" AND "{normalization[2]}" AND assert)'
    elif initial_property is not None:
        focus = f'path : tests AND body : ("{initial_property[1]}" AND assert)'
    elif state is not None:
        focus = f'path : tests AND body : ("{state[1]}" AND "{state[2]}" AND assert)'
    elif preemption is not None:
        focus = f'path : tests AND body : ("{preemption[1]}" AND "assert not called")'
    elif filtering is not None:
        focus = f'path : tests AND body : ("{filtering[1]}" AND assert)'
    elif literal_call is not None:
        name = dotted(literal_call.call.func).rsplit(".", 1)[-1]
        focus = f'path : tests AND "{name}" AND body : (raises OR assertraisesregex)'
    rows = lookup(focus, 24)
    witnesses = []
    rejected_modules = set()
    for path, source, test in shortlisted_tests(sources, rows, limit=24, include_plain_methods=True):
        if path in rejected_modules:
            continue
        module_checked = False
        try:
            if not ancestor_setup_is_inert(sources, path):
                # Fixture injection and hooks can change imports and test dispatch.
                raise Unsupported()
            if any(
                isinstance(n, ast.FunctionDef)
                and n.name.startswith(("setup_", "teardown_", "pytest_"))
                for n in source[2].body
            ):
                raise Unsupported()
            engine = Interpreter(sources, state_mode=state is not None,
                                 initial_property_mode=initial_property is not None)
            engine.load(path)
            module_checked = True
            if (
                test.decorator_list
                or test.args.posonlyargs
                or (test.args.args and test in source[2].body)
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
            if normalization is not None:
                witnesses.append(normalization_result(engine, normalization, test, path, source, env))
                continue
            if initial_property is not None:
                witnesses.append(initial_property_result(engine, initial_property, test, path, source, env))
                continue
            if state is not None:
                witnesses.append(state_result(engine, state, test, path, source, env))
                continue
            if preemption is not None:
                witnesses.append(preemption_result(engine, preemption, test, path, source, env))
                continue
            if filtering is not None:
                witnesses.append(filter_result(engine, filtering, test, path, source, env))
                continue
            captured_assertion = None
            if (len(test.body) == 2 and isinstance(test.body[0], ast.With)
                    and len(test.body[0].items) == 1 and test.body[0].items[0].optional_vars is not None):
                captured_assertion = test.body[1]
            ordinary_body = test.body[:1] if captured_assertion is not None else test.body
            cause_kind = literal_call.cause if literal_call is not None else None
            required_message = literal_call.message if literal_call is not None else None
            if cause_kind and captured_assertion is None:
                raise Unsupported()
            if literal_call is not None and (len(ordinary_body) != 1 or not isinstance(ordinary_body[0], ast.With)):
                raise Unsupported()
            observations = []
            for stmt in ordinary_body:
                if isinstance(stmt, ast.With):
                    if (
                        len(stmt.items) != 1
                        or len(stmt.body) != 1
                        or (captured_assertion is None and stmt.items[0].optional_vars is not None)
                        or not isinstance(stmt.body[0], ast.Expr)
                    ):
                        raise Unsupported()
                    if literal_call is not None and not literal_invocation_matches(
                        engine, literal_call, stmt.body[0].value, env, path
                    ):
                        raise Unsupported()
                    exact = False
                    if captured_assertion is not None:
                        kind_expr, pattern, exact = captured_exception_context(
                            engine, stmt.items[0], captured_assertion, env, path, cause_kind,
                        )
                    else:
                        kind_expr, pattern_expr = exception_context(engine, stmt.items[0].context_expr, env, path)
                        pattern = engine.value(pattern_expr, env, path)
                        if (not isinstance(pattern, str) or not pattern
                                or re.search(r"[.\\^$*+?{}\[\]|()]", pattern)):
                            raise Unsupported()
                    if required_message is not None and required_message not in pattern:
                        raise Unsupported()
                    kind = engine.value(kind_expr, env, path)
                    if (
                        not isinstance(kind, Reference)
                        or kind.target not in {"builtins." + n for n in ERRORS}
                        or (captured_assertion is not None and not cause_kind and kind.target == "builtins.KeyError")
                    ):
                        raise Unsupported()
                    try:
                        engine.value(stmt.body[0].value, env, path)
                    except Raised as exc:
                        if cause_kind:
                            matches = (
                                exc.cause is not None and exc.cause.kind == cause_kind and exc.cause.path == exc.path
                                and len(exc.route) == 1 and exc.route[0]["definition_line"] <= exc.cause.line
                                <= exc.route[0]["definition_end"]
                            )
                        else:
                            matches = pattern == exc.text if exact else pattern in exc.text
                        if kind.target != "builtins." + exc.kind or not matches:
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
            if literal_call is None:
                selected = [(line, exc, returned) for line, exc, returned in observations
                            if requested(question, exc.text, returned)]
            else:
                selected = [(line, exc, returned) for line, exc, returned in observations
                            if not returned and exc.kind == literal_call.exception and len(exc.route) == 1]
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
            if captured_assertion is not None:
                if cause_kind:
                    proof["cause_assertion_line"] = captured_assertion.lineno
                    proof["cause"] = dict(exception=exc.cause.kind, guard_line=exc.cause.line)
                    proof["explanation"] = (
                        "The literal test call reaches the wrapper raise with the original exception as its explicit cause. "
                        "The test asserts the type of that same cause. The proof is static and Git verified."
                    )
                else:
                    proof["diagnostic_assertion_line"] = captured_assertion.lineno
                hits[0]["required_span"] = (test.lineno, test.end_lineno)
            if any("closure_owner_span" in step for step in exc.route):
                # This publisher has one implementation passage. Keep the
                # full factory and the assertion together or abstain.
                if any(step["path"] != str(exc.path) for step in exc.route):
                    raise Unsupported()
                spans = [step.get("closure_owner_span", (step["definition_line"], step["definition_end"]))
                         for step in exc.route]
                start = min(a for a, _ in spans)
                end = max(b for _, b in spans)
                if not start <= exc.line <= end or end - start >= 120:
                    raise Unsupported()
                hits[0]["required_span"] = (test.lineno, test.end_lineno)
                hits[1]["required_span"] = (start, end)
            elif any("initial_fields" in step for step in exc.route):
                if len(exc.route) != 1 or len(ordinary_body) != 1 or not isinstance(ordinary_body[0], ast.With):
                    raise Unsupported()
                step = exc.route[0]
                classes = [node for node in target_source[2].body
                           if isinstance(node, ast.ClassDef) and node.decorator_list
                           and node.lineno < step["definition_line"] <= exc.line <= node.end_lineno]
                if len(classes) != 1:
                    raise Unsupported()
                cls = classes[0]
                hits[0]["required_span"] = (test.lineno, test.end_lineno)
                hits[1]["required_span"] = (cls.decorator_list[0].lineno, cls.end_lineno)
            elif literal_call is not None:
                step = exc.route[0]
                hits[0]["required_span"] = (test.lineno, test.end_lineno)
                hits[1]["required_span"] = (step["definition_line"], step["definition_end"])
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
            elif exc.route and not cause_kind:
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
        except (Unsupported, Raised, Returned, RecursionError) as error:
            # These setup checks are identical for every candidate in the
            # same committed module under this interpreter mode.
            if not module_checked and isinstance(error, Unsupported):
                rejected_modules.add(path)
            continue
    return witnesses[0] if len(witnesses) == 1 else None
