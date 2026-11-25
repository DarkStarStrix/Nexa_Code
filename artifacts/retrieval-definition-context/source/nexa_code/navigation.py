"""Small, static navigation queries over policy-eligible Git blobs."""

import ast
import io
import os
import subprocess
import tokenize
from collections import OrderedDict
from contextlib import ExitStack, contextmanager
from pathlib import PurePosixPath

from .evidence import result_size, verified_blob
from .pairing import bindings, dotted, local_nodes
from .receivers import assigned_value, replaced_method
from .repository import Revision, valid_scope

FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
DEFINITION = (*FUNCTION, ast.ClassDef)


class Stop(Exception):
    """An expected boundary in the static evidence."""


class File:
    def __init__(self, entry, data):
        self.entry = entry
        self.path = PurePosixPath(entry.path)
        self.lines = data.split(b"\n")
        self.tree = None
        if self.path.suffix == ".py":
            try:
                encoding = tokenize.detect_encoding(io.BytesIO(data).readline)[0]
                text = data.decode(encoding)
                if "\r" not in text.replace("\r\n", ""):
                    self.tree = ast.parse(text)
                    self.tree._indexed_nodes = None
            except (SyntaxError, ValueError, LookupError, RecursionError):
                pass

    def cite(self, line, role, end=None):
        raw = b"\n".join(self.lines[line - 1:(end or line)])
        try:
            text = raw.decode()
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        return dict(role=role, path=str(self.path), blob=self.entry.oid, start_line=line,
                    end_line=end or line, text=text)


class Query:
    def __init__(self, config, repo, sha, scope, max_bytes, *, revision=None, verified=None):
        self.rev = revision or Revision(config, repo, sha)
        self.verified = verified or {}
        self.scope = valid_scope(scope)
        if type(max_bytes) is not int or not 1024 <= max_bytes <= 65536:
            raise ValueError("max_bytes must be between 1024 and 65536")
        self.limit = max_bytes
        self.excerpts = []
        self.entries = {}
        self._batch_read = None
        self._loaded = OrderedDict()

    @contextmanager
    def batch_blobs(self):
        """Reuse one lazy Git reader within a traversal."""
        if self._batch_read is not None:
            yield
            return
        with ExitStack() as stack:
            reader = None

            def read(entry):
                nonlocal reader
                if reader is None:
                    reader = stack.enter_context(self.rev.reader())
                return reader(entry)

            self._batch_read = read
            try:
                yield
            finally:
                self._batch_read = None

    def locate(self, *paths):
        missing = {p for p in paths if p not in self.entries and
                   (not self.scope or p.startswith(self.scope + "/"))}
        if missing:
            found = {e.path: e for e in self.rev.entries(*sorted(missing)) if e.path in missing}
            self.entries.update((p, found.get(p)) for p in missing)

    def load(self, path):
        if path in self._loaded:
            self._loaded.move_to_end(path)
            return self._loaded[path]
        value = self._load(path)
        self._loaded[path] = value
        if len(self._loaded) > 48:
            self._loaded.popitem(last=False)
        return value

    def _file(self, entry, data):
        return File(entry, data)

    def _read_blob(self, entry):
        if self._batch_read is not None:
            return self._batch_read(entry)
        return self.rev.git("cat-file", "blob", entry.oid)

    def _read_verified_entry(self, entry):
        return verified_blob(self._read_blob, entry)

    def _load(self, path):
        if self.scope and not path.startswith(self.scope + "/"):
            return None
        if path in self.verified:
            return self._file(*self.verified[path])
        self.locate(path)
        entry = self.entries[path]
        if entry:
            return self._file(entry, self._read_verified_entry(entry))
        return None

    def origin(self, path, line, *, python=True):
        if not isinstance(path, str) or any(x in {"", ".", ".."} for x in path.split("/")):
            raise ValueError("Provide a repository-relative path")
        if type(line) is not int or line < 1:
            raise ValueError("line must be a positive integer")
        src = self.load(path)
        if not src:
            raise ValueError("No eligible file in scope at this revision")
        if line > len(src.lines) - int(src.lines[-1] == b""):
            raise ValueError("Line outside the file")
        if python and src.tree is None:
            raise Stop("The origin has no supported Python syntax tree.")
        return src

    def add(self, src, line, role, end=None):
        self.excerpts.append(src.cite(line, role, end))

    def finish(self, status, reason, **fields):
        out = dict(repo=self.rev.repo, sha=self.rev.sha, scope=self.scope, status=status,
                   reason=reason, excerpts=self.excerpts, **fields)
        if result_size(out) > self.limit:
            identity = {key: fields[key] for key in
                        ("server_version", "source_mode", "retrieval_route", "search_intent")
                        if key in fields}
            evidence_flags = {key: False for key in
                              ("runtime_verified", "test_relationship_verified", "coverage_complete")
                              if key in fields}
            out = dict(repo=self.rev.repo, sha=self.rev.sha, scope=self.scope, status="budget_exceeded",
                       reason="Evidence exceeds max_bytes. Request a larger budget.", excerpts=[],
                       **identity, **evidence_flags)
            if result_size(out) > self.limit:
                raise ValueError("Result metadata exceeds max_bytes")
        return out


def owner_at(src, line):
    owners = [n for n in ast.walk(src.tree) if isinstance(n, DEFINITION) and n.lineno <= line <= n.end_lineno]
    return max(owners, key=lambda n: (n.lineno, -n.end_lineno), default=src.tree)


def _guarded_import(owner, head, use_line):
    """Find a prior import in the same enclosing if arm as the use."""
    statements = owner.body
    candidate = None
    while statements:
        enclosing_if = None
        for statement in statements:
            if statement.end_lineno < use_line:
                if isinstance(statement, ast.ImportFrom) and any(
                    (alias.asname or alias.name) == head for alias in statement.names
                ):
                    candidate = statement
                continue
            if statement.lineno <= use_line <= statement.end_lineno:
                if isinstance(statement, DEFINITION):
                    return None
                if isinstance(statement, ast.If) and statement.lineno < use_line:
                    enclosing_if = statement
            break
        if enclosing_if is None:
            break
        statements = next(
            (arm for arm in (enclosing_if.body, enclosing_if.orelse)
             if arm and arm[0].lineno <= use_line <= arm[-1].end_lineno),
            (),
        )
    return candidate


def imported(src, owner, name, use_line=None):
    head, _, tail = name.partition(".")
    if not head:
        raise Stop("Dynamic receiver construction.")
    for frame in (owner, src.tree) if owner is not src.tree else (src.tree,):
        imports, stable, names = bindings(frame, src.path)
        if any(isinstance(n, (ast.Global, ast.Nonlocal)) and head in n.names for n in local_nodes(frame)):
            raise Stop("Scoped name is externally rebound.")
        if any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names) for n in frame.body):
            raise Stop("Wildcard import prevents unique resolution.")
        if head in imports:
            stmt = next(s for s in frame.body if isinstance(s, (ast.Import, ast.ImportFrom))
                        and any((a.asname or a.name.split(".")[0]) == head for a in s.names))
            return ".".join(filter(None, [imports[head], tail])), stmt
        if frame is owner and frame is not src.tree and head in stable and use_line is not None:
            if stmt := _guarded_import(frame, head, use_line):
                branch = ast.Module(body=[stmt], type_ignores=[])
                target = bindings(branch, src.path)[0].get(head)
                if target:
                    return ".".join(filter(None, (target, tail))), stmt
        if head in names:
            if head in stable and frame is src.tree and not tail:
                return None, None
            raise Stop("Name is local, ambiguous or rebound.")
    raise Stop("No explicit binding in this file.")


def redirect(src):
    """Recognize only a complete import-only module with one final literal redirect."""
    body = src.tree.body
    if not body or not isinstance(body[-1], ast.Assign):
        return None
    stmt = body[-1]
    if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Subscript):
        return None
    target, call = stmt.targets[0], stmt.value
    if dotted(target.value) != "sys.modules" or dotted(target.slice) != "__name__":
        return None
    if not isinstance(call, ast.Call) or len(call.args) != 1 or call.keywords:
        return None
    imports, _, _ = bindings(src.tree, src.path)
    if imports.get("sys") != "sys" or imports.get(dotted(call.func)) != "importlib.import_module":
        return None
    if any(not isinstance(s, (ast.Import, ast.ImportFrom)) for s in body[int(ast.get_docstring(src.tree) is not None):-1]):
        return None
    arg = call.args[0]
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and all(p.isidentifier() for p in arg.value.split(".")):
        return arg.value, stmt.lineno
    return None


def symbol_origin(q, src, owner, name, use_line=None, *, cite_imports=True, allow_direct_reexport=False):
    with q.batch_blobs():
        return _symbol_origin(q, src, owner, name, use_line, cite_imports=cite_imports,
                              allow_direct_reexport=allow_direct_reexport)


def _symbol_origin(q, src, owner, name, use_line, *, cite_imports, allow_direct_reexport):
    target, stmt = imported(src, owner, name, use_line)
    if stmt and use_line is not None and stmt.end_lineno >= use_line and (owner is src.tree or stmt in owner.body):
        raise Stop("Binding does not precede this source use.")
    symbol = name
    seen = set()
    while target:
        if target in seen or len(seen) == 6:
            raise Stop("Import chain cycles or exceeds six hops.")
        seen.add(target)
        if stmt and cite_imports:
            q.add(src, stmt.lineno, "import", stmt.end_lineno)
        module, _, symbol = target.rpartition(".")
        if not module or not all(p.isidentifier() for p in module.split(".")):
            raise Stop("No supported repository-relative module.")
        stem = module.replace(".", "/")
        candidates = (stem + ".py", stem + "/__init__.py")
        parent_path = stem.rpartition("/")[0] + "/__init__.py" if "/" in stem else None
        q.locate(*candidates, *([parent_path] if parent_path else []))
        files = [f for p in candidates if (f := q.load(p))]
        if len(files) != 1 or files[0].tree is None:
            raise Stop("Target module is missing, ambiguous, unparseable or outside scope.")
        src = files[0]
        parent = q.load(parent_path) if parent_path else None
        if parent and parent.tree:
            pi, _, names = bindings(parent.tree, parent.path)
            leaf = stem.rsplit("/", 1)[-1]
            direct_reexport = (
                allow_direct_reexport and isinstance(stmt, ast.ImportFrom) and "." not in name
                and "__getattr__" not in names and pi.get(leaf) == f"{module}.{leaf}"
            )
            if (leaf in names or "__getattr__" in names) and pi.get(leaf) != module and not direct_reexport:
                raise Stop("Package attribute can shadow the module.")
        if route := redirect(src):
            dest, line = route
            if cite_imports:
                q.add(src, line, "module_redirect")
            target, stmt = dest + "." + symbol, None
        else:
            if any(isinstance(n, ast.Subscript) and dotted(n.value) == "sys.modules" and
                   isinstance(n.ctx, (ast.Store, ast.Del)) for n in local_nodes(src.tree)):
                raise Stop("Conditional or unrecognized module redirect.")
            target, stmt = imported(src, src.tree, symbol)
    return src, symbol


def static_target(q, src, owner, name, method=None, use_line=None, *, cite_imports=True):
    src, symbol = symbol_origin(q, src, owner, name, use_line, cite_imports=cite_imports)
    defs = [n for n in src.tree.body if isinstance(n, DEFINITION) and n.name == symbol]
    if method:
        if len(defs) != 1 or not isinstance(defs[0], ast.ClassDef) or defs[0].decorator_list or defs[0].keywords:
            raise Stop("Receiver has no unique plain class definition.")
        cls = defs[0]
        if replaced_method(src.tree, method, float("inf"), cls.name):
            raise Stop("Source contains an explicit replacement of this method.")
        defs = [n for n in cls.body if isinstance(n, FUNCTION) and n.name == method
                and method in bindings(cls, src.path)[1]]
    if len(defs) != 1 or defs[0].decorator_list:
        raise Stop("No unique undecorated definition.")
    return src, defs[0]


def target_for_call(q, src, call, *, cite_bindings=True):
    owner = owner_at(src, call.lineno)
    if any(isinstance(n, FUNCTION) and n is not owner and n.lineno <= call.lineno <= n.end_lineno
           for n in ast.walk(src.tree)):
        raise Stop("Nested lexical scope is unsupported.")
    if any(isinstance(n, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
           and n.lineno <= call.lineno <= n.end_lineno for n in ast.walk(owner)):
        raise Stop("Expression-local binding is unsupported.")
    name = dotted(call.func)
    if not name:
        raise Stop("Dynamic call target.")
    if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name) and isinstance(owner, FUNCTION):
        receiver = call.func.value.id
        if receiver in bindings(owner, src.path)[2]:
            ctor = assigned_value(owner, receiver, call.lineno, src.path)
            if not isinstance(ctor, ast.Call) or replaced_method(owner, call.func.attr, call.lineno, receiver):
                raise Stop("The receiver or method binding is dynamic.")
            if replaced_method(owner, call.func.attr, call.lineno, dotted(ctor.func)):
                raise Stop("Class method is replaced before use.")
            if cite_bindings:
                q.add(src, ctor.lineno, "receiver_assignment")
            return static_target(q, src, owner, dotted(ctor.func), method=call.func.attr,
                                 use_line=ctor.lineno, cite_imports=cite_bindings)
    return static_target(q, src, owner, name, use_line=call.lineno, cite_imports=cite_bindings)


def factory_delegate(q, source, wrapper):
    """Bind a module wrapper's final method call through a direct factory return."""
    if wrapper not in source.tree.body or wrapper.name not in bindings(source.tree, source.path)[1]:
        return []
    invocation = wrapper.body[-1]
    if (not isinstance(invocation, (ast.Return, ast.Expr))
            or not isinstance(method_call := invocation.value, ast.Call)
            or not isinstance(method_call.func, ast.Attribute)):
        return []
    method = method_call.func.attr
    receiver = method_call.func.value
    if isinstance(receiver, ast.Name):
        factory_call = assigned_value(wrapper, receiver.id, invocation.lineno, source.path)
        if replaced_method(wrapper, method, invocation.lineno, receiver.id):
            return []
    else:
        factory_call = receiver
    if not isinstance(factory_call, ast.Call):
        return []
    try:
        with q.batch_blobs():
            factory_source, factory = target_for_call(q, source, factory_call, cite_bindings=False)
            if (not isinstance(factory, ast.FunctionDef) or factory is wrapper
                    or factory not in factory_source.tree.body
                    or factory.name not in bindings(factory_source.tree, factory_source.path)[1]):
                return []
            body = factory.body[int(ast.get_docstring(factory) is not None):]
            if (not body or not isinstance(returned := body[-1], ast.Return)
                    or not isinstance(constructor := returned.value, ast.Call)
                    or any(not isinstance(statement, ast.Assign) or len(statement.targets) != 1
                           or not isinstance(statement.targets[0], ast.Name) for statement in body[:-1])):
                return []
            dest, definition = static_target(q, factory_source, factory, dotted(constructor.func),
                                             method=method, use_line=returned.lineno, cite_imports=False)
    except Stop:
        return []
    container = next((node for node in dest.tree.body
                      if isinstance(node, ast.ClassDef) and definition in node.body), None)
    if (container is None or container.bases or container.name not in bindings(dest.tree, dest.path)[1]
            or replaced_method(factory, method, returned.lineno, dotted(constructor.func))
            or any(isinstance(node, FUNCTION) and node.name in {"__new__", "__getattribute__", "__getattr__"}
                   for node in container.body)):
        return []
    return [(wrapper.name, source, wrapper), (factory.name, factory_source, factory),
            (f"{container.name}.{method}", dest, definition)]


def choose_call(src, line, symbol):
    calls = [n for n in ast.walk(src.tree) if isinstance(n, ast.Call) and n.lineno <= line <= n.end_lineno
             and (not symbol or symbol in (dotted(n.func), dotted(n.func).split(".")[-1]))]
    if len(calls) != 1:
        raise Stop("No unique call on this line. Select its dotted symbol when several calls share it.")
    return calls[0]


def cite_guard_helper(q, dest, fn):
    """A direct self guard can lead from a method excerpt to the policy it applies."""
    if type(fn) is not ast.FunctionDef or not fn.args.args:
        return
    receiver = fn.args.args[0].arg
    container = next((n for n in ast.walk(dest.tree) if isinstance(n, ast.ClassDef) and fn in n.body), None)
    if not container or container.decorator_list or container.keywords:
        return
    candidates = []
    for cond in local_nodes(fn):
        if not isinstance(cond, ast.If) or cond.lineno > fn.lineno + 11:
            continue
        call = cond.test.operand if isinstance(cond.test, ast.UnaryOp) and isinstance(cond.test.op, ast.Not) else cond.test
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and dotted(call.func.value) == receiver:
            candidates.append(call)
    if len(candidates) != 1:
        return
    call = candidates[0]
    name = call.func.attr
    if name not in bindings(container, dest.path)[1] or replaced_method(fn, name, call.lineno, receiver):
        return
    if replaced_method(dest.tree, name, float("inf"), container.name):
        return
    if any(replaced_method(m, name, float("inf"), m.args.args[0].arg) for m in container.body
           if isinstance(m, FUNCTION) and m.args.args):
        return
    helpers = [n for n in container.body if type(n) is ast.FunctionDef and n.name == name and not n.decorator_list]
    if len(helpers) == 1 and helpers[0] is not fn:
        helper = helpers[0]
        q.add(dest, helper.lineno, "candidate_guard_helper", min(helper.lineno + 11, helper.end_lineno))


def follow_symbol(config, repo, sha, path, line, symbol="", relation="definition", scope="", max_bytes=8192):
    """Follow a Python call or definition. References are bounded, statically resolved call sites."""
    q = Query(config, repo, sha, scope, max_bytes)
    return follow_in_query(q, path, line, symbol, relation)


def follow_in_query(q, path, line, symbol, relation):
    if relation not in {"definition", "implementation", "references"}:
        raise ValueError("Unknown symbol relation")
    try:
        src = q.origin(path, line)
        q.add(src, line, "origin")
        defs = [n for n in ast.walk(src.tree) if isinstance(n, DEFINITION) and n.lineno == line
                and (not symbol or n.name == symbol)]
        if len(defs) == 1:
            dest, node = src, defs[0]
        else:
            dest, node = target_for_call(q, src, choose_call(src, line, symbol))
        q.add(dest, node.lineno, "definition", min(node.end_lineno, node.lineno + (11 if relation == "implementation" else 0)))
        if relation == "implementation":
            cite_guard_helper(q, dest, node)
        if relation == "references":
            return static_references(q, src, dest, node)
        return q.finish("static_target", "Source-level candidate. Runtime dispatch is unverified.")
    except Stop as exc:
        return q.finish("unresolved", str(exc))


def static_references(q, origin, dest, node):
    """Git filters by spelling; return only calls resolved to the exact definition."""
    args = ["git", "--literal-pathspecs", "grep", "-I", "-w", "-l", "-z", "--no-textconv",
            "-F", "-e", node.name, q.rev.sha, "--"]
    if q.scope:
        args.append(q.scope)
    try:
        proc = subprocess.run(args, cwd=q.rev.root, env=q.rev.env, capture_output=True, timeout=5)
    except subprocess.TimeoutExpired:
        raise Stop("Reference search exceeded its five-second Git budget.") from None
    if proc.returncode not in (0, 1):
        raise Stop("Local Git reference search failed.")
    files = [str(origin.path)]
    for record in proc.stdout.split(b"\0"):
        if record.startswith((q.rev.sha + ":").encode()):
            path = os.fsdecode(record[len(q.rev.sha) + 1:])
            if path != files[0] and path.endswith(".py"):
                files.append(path)
    examined = matches = 0
    for path in files[:32]:
        src = q.load(path)
        if not src or not src.tree:
            continue
        for call in (n for n in ast.walk(src.tree) if isinstance(n, ast.Call)):
            examined += 1
            if examined > 256 or matches >= 8:
                return q.finish("partial_references", "Stopped at the call or match limit.")
            prev = len(q.excerpts)
            try:
                found = target_for_call(q, src, call)
            except Stop:
                found = None
            del q.excerpts[prev:]
            if found and (found[0].path, found[1].lineno) == (dest.path, node.lineno):
                matches += 1
                q.add(src, call.lineno, "static_call_reference")
    status = "partial_references" if len(files) > 32 else "references"
    return q.finish(status, "Scoped calls with verified static bindings. Spelling-based discovery can miss alias chains or dynamic references.")
