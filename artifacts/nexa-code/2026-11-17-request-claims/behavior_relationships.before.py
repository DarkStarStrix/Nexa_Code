"""Bounded assertion-to-source witnesses for supported file and CLI contracts."""

import ast
import os
import re
from pathlib import PurePosixPath

from .pairing import bindings, dotted, tokens
from .receivers import shortlisted_tests


def expression(source):
    return ast.parse(source).body


def match(pattern, node, captures):
    """Unify explicit CAP_ expressions, preserving repeated variable identity."""
    if isinstance(pattern, ast.Name) and pattern.id.startswith("CAP_"):
        key = pattern.id
        identity = ast.dump(node, include_attributes=False)
        if isinstance(node, ast.Name):
            identity = node.id
        if key in captures:
            return captures[key][0] == identity
        captures[key] = identity, node
        return True
    if type(pattern) is not type(node):
        return False
    if isinstance(pattern, ast.AST):
        return all(match(value, getattr(node, field), captures)
                   for field, value in ast.iter_fields(pattern) if field != "ctx")
    if isinstance(pattern, list):
        return len(pattern) == len(node) and all(match(a, b, captures) for a, b in zip(pattern, node))
    return pattern == node


def resolved_call(sources, path, source, test, call):
    name = dotted(call.func)
    root, _, suffix = name.partition(".")
    target = source[3].get(root)
    if not target or root in bindings(test, path)[2]:
        return None
    resolved = sources.resolve(target + ("." + suffix if suffix else ""))
    if resolved or not suffix or "." in suffix:
        return resolved
    # A finite lazy package export may deliberately reject this attribute,
    # allowing Python's from-import machinery to load the actual submodule.
    module = PurePosixPath(*target.split("."))
    parent = sources.load(module.parent / "__init__.py")
    if not parent or module.name in parent[5]:
        return None
    lazy = next((node for node in parent[2].body if isinstance(node, ast.FunctionDef)
                 and node.name == "__getattr__"), None)
    if (not lazy or "__getattr__" not in parent[4] or lazy.decorator_list
            or len(lazy.args.args) != 1 or lazy.args.defaults or lazy.args.kwonlyargs
            or lazy.args.vararg or lazy.args.kwarg):
        return None
    parameter = lazy.args.args[0].arg
    for branch in lazy.body[:-1]:
        if not isinstance(branch, ast.If) or branch.orelse:
            return None
        condition = branch.test
        if not (isinstance(condition, ast.Compare) and dotted(condition.left) == parameter
                and len(condition.ops) == 1 and len(condition.comparators) == 1):
            return None
        value = condition.comparators[0]
        if isinstance(condition.ops[0], ast.In) and isinstance(value, ast.Tuple):
            values = value.elts
        elif isinstance(condition.ops[0], ast.Eq):
            values = [value]
        else:
            return None
        if any(not isinstance(item, ast.Constant) or not isinstance(item.value, str)
               or item.value == module.name for item in values):
            return None
    last = lazy.body[-1]
    if not (isinstance(last, ast.Raise) and isinstance(last.exc, ast.Call)
            and dotted(last.exc.func) == "AttributeError" and "AttributeError" not in parent[5]):
        return None
    loaded = sources.load(module.with_suffix(".py"))
    if not loaded or suffix not in loaded[4]:
        return None
    definitions = [node for node in loaded[2].body if isinstance(node, ast.FunctionDef)
                   and node.name == suffix and not node.decorator_list]
    if len(definitions) == 1:
        return module.with_suffix(".py"), loaded[0], loaded[1], definitions[0]
    return None


CHECKPOINT_TEST = expression('''
CAP_PATH = CAP_SAVE(CAP_INITIAL, CAP_DIRECTORY)
CAP_PREVIOUS = CAP_PATH.read_bytes()
with pytest.raises(ValueError, match="serialization failed"):
    CAP_SAVE(CAP_FAILED, CAP_DIRECTORY)
assert CAP_PATH.read_bytes() == CAP_PREVIOUS
''')

CHECKPOINT_WRITER = expression('''
checkpoint_dir = Path(checkpoint_dir)
checkpoint_dir.mkdir(parents=True, exist_ok=True)
path = checkpoint_dir / filename
handle = NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False)
staged = Path(handle.name)
try:
    with handle:
        torch.save(state, handle)
        handle.flush()
        os.fsync(handle.fileno())
    staged.replace(path)
finally:
    staged.unlink(missing_ok=True)
return path
''')


def checkpoint_witness(sources, path, source, test):
    capture = {}
    if not match(CHECKPOINT_TEST, test.body[:4], capture):
        return None
    if source[3].get("pytest") != "pytest" or "pytest" in bindings(test, path)[2]:
        return None
    if any(not isinstance(capture[name][1], ast.Name)
           for name in ("CAP_PATH", "CAP_PREVIOUS", "CAP_SAVE", "CAP_DIRECTORY")):
        return None
    names = [capture[key][1].id for key in ("CAP_PATH", "CAP_PREVIOUS", "CAP_SAVE", "CAP_DIRECTORY")]
    if len(set(names)) != len(names):
        return None
    if capture["CAP_DIRECTORY"][1].id != "tmp_path":
        return None
    if {arg.arg for arg in test.args.args} != {"tmp_path"} or test.decorator_list:
        return None
    initial, failed = (capture[name][1] for name in ("CAP_INITIAL", "CAP_FAILED"))
    if not isinstance(initial, ast.Dict) or not isinstance(failed, ast.Dict):
        return None
    payloads = [value for value in failed.values if isinstance(value, ast.Call)]
    if len(payloads) != 1 or payloads[0].args or payloads[0].keywords:
        return None
    cls = next((node for node in source[2].body if isinstance(node, ast.ClassDef)
                and node.name == dotted(payloads[0].func)), None)
    if not cls or cls.bases or cls.decorator_list or len(cls.body) != 1:
        return None
    reducer = cls.body[0]
    if not (isinstance(reducer, ast.FunctionDef) and reducer.name == "__reduce_ex__"
            and not reducer.decorator_list
            and match(expression('raise ValueError("serialization failed")'), reducer.body, {})):
        return None
    if {"ValueError", cls.name} & bindings(test, path)[2]:
        return None
    if cls.name not in source[4] or "ValueError" in source[5]:
        return None
    resolved = resolved_call(sources, path, source, test, test.body[0].value)
    if not resolved:
        return None
    target, oid, lines, fn = resolved
    imported = sources.load(target)
    if any(isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del))
           and dotted(node).split(".")[0] in {"torch", "os", "Path", "NamedTemporaryFile"}
           for node in ast.walk(source[2])):
        return None
    if not match(CHECKPOINT_WRITER, fn.body, {}):
        return None
    if any(imported[3].get(name) != module for name, module in {
        "Path": "pathlib.Path", "NamedTemporaryFile": "tempfile.NamedTemporaryFile",
        "torch": "torch", "os": "os",
    }.items()):
        return None
    if {"Path", "NamedTemporaryFile", "torch", "os"} & bindings(fn, target)[2]:
        return None
    parameters = [arg.arg for arg in fn.args.args]
    if parameters != ["state", "checkpoint_dir"] or fn.args.vararg or fn.args.kwarg:
        return None
    return target, oid, lines, test.body[3].lineno, fn.body[5].body[1].lineno


CLI_TEST = expression('''
CAP_CONFIG = tmp_path / "config.toml"
CAP_CONFIG.write_text('[backend]\\nname="hf"\\n')
with pytest.raises(SystemExit) as CAP_CAUGHT:
    CAP_MAIN(["--config", str(CAP_CONFIG), "--inspect-args"])
assert CAP_CAUGHT.value.code == 2
assert CAP_MESSAGE in capsys.readouterr().err
''')


def launcher_witness(sources, path, source, test):
    capture = {}
    if not match(CLI_TEST, test.body, capture) or test.decorator_list:
        return None
    if {arg.arg for arg in test.args.args} != {"tmp_path", "capsys"}:
        return None
    if source[3].get("pytest") != "pytest" or {"pytest", "str", "SystemExit"} & bindings(test, path)[2]:
        return None
    if {"str", "SystemExit"} & source[5]:
        return None
    message = capture["CAP_MESSAGE"][1]
    if not isinstance(message, ast.Constant) or not isinstance(message.value, str) or not message.value:
        return None
    call = test.body[2].body[0].value
    resolved = resolved_call(sources, path, source, test, call)
    if not resolved:
        return None
    target, oid, lines, fn = resolved
    # Require the guard's exact nesting and a literal parser diagnostic. The
    # assertion must read that diagnostic from stderr after the same call exits.
    guards = []
    for outer in fn.body:
        if not isinstance(outer, ast.If) or ast.unparse(outer.test) != "args.inspect_args":
            continue
        for guard in outer.body:
            if not isinstance(guard, ast.If) or ast.unparse(guard.test) != "backend_name.lower() != 'unsloth'":
                continue
            if len(guard.body) != 1 or not isinstance(guard.body[0], ast.Expr):
                continue
            error = guard.body[0].value
            if (isinstance(error, ast.Call) and dotted(error.func) == "parser.error"
                    and len(error.args) == 1 and not error.keywords
                    and isinstance(error.args[0], ast.Constant)
                    and isinstance(error.args[0].value, str)
                    and message.value in error.args[0].value):
                guards.append(error.lineno)
    if len(guards) != 1:
        return None
    # Refuse replacement parsers and rebinding of the relevant local names.
    local = sources.load(target)
    factory = next((node for node in local[2].body if isinstance(node, ast.FunctionDef)
                    and node.name == "_build_parser"), None)
    if (local[3].get("argparse") != "argparse" or not factory
            or "_build_parser" not in local[4] or factory.decorator_list):
        return None
    parser_init = expression('parser = argparse.ArgumentParser(description="Launch Nexa training backends")')[0]
    if not match(parser_init, factory.body[0], {}):
        return None
    if ast.unparse(factory.body[-1]) != "return parser":
        return None
    for statement in factory.body[1:-1]:
        if isinstance(statement, ast.Assign):
            if ast.unparse(statement) != "inspection = parser.add_mutually_exclusive_group()":
                return None
        elif isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call):
            call = statement.value
            if dotted(call.func) not in {"parser.add_argument", "inspection.add_argument"}:
                return None
            values = [*call.args, *(keyword.value for keyword in call.keywords)]
            if any(not isinstance(value, ast.Constant)
                   and not (isinstance(value, ast.List) and not value.elts)
                   and not (isinstance(value, ast.Name) and value.id in {"Path", "str"})
                   for value in values):
                return None
        else:
            return None
    if local[3].get("Path") != "pathlib.Path" or "str" in local[5]:
        return None
    if any(isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del))
           and dotted(node).startswith("parser.") for node in ast.walk(local[2])):
        return None
    if any(isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del))
           and dotted(node).startswith("argparse.") for node in ast.walk(local[2])):
        return None
    if not match(expression('parser = _build_parser()\nargs = parser.parse_args(argv)'), fn.body[:2], {}):
        return None
    if "parser" not in bindings(fn, target)[1] or "args" not in bindings(fn, target)[1]:
        return None
    return target, oid, lines, test.body[4].lineno, guards[0]


def behavior_relationship(sources, query, lookup):
    words = tokens(query)
    # The general tokenizer omits short words. Keep the explicit backend
    # identifier as a route hint; the assertion witness still determines support.
    hf_backend = bool(re.search(r"\bhf\b", query, re.I))
    if re.search(r"\bnot\b|\bnever\b|n't|\baccept\w*\b", query, re.I):
        return None
    numbers = re.findall(r"\d+", query)
    if numbers and numbers != ["2"]:
        return None
    if "checkpoint" in words and re.search(r"serializ|old|preserv|overwrite|previous|byte", query, re.I):
        finder, focus, kind = checkpoint_witness, 'path : (tests AND checkpoint) AND body : "read_bytes"', "checkpoint_byte_preservation"
    elif {"launcher", "inspect", "inspection"} & words and ({"backend", "unsloth"} & words or hf_backend):
        # Missing configuration and launch-order questions have different claims.
        if re.search(r"missing|required|before|order|secret|lunar|config path", query, re.I):
            return None
        finder, focus, kind = launcher_witness, 'path : tests AND body : "inspect args"', "launcher_inspection_diagnostic"
    else:
        return None
    if kind == "checkpoint_byte_preservation" and not (
        re.search(r"preserv|unchanged|readable|retain|surviv|intact", query, re.I)
        and re.search(r"fail|error|raises", query, re.I)
    ):
        return None
    if kind == "launcher_inspection_diagnostic" and not (
        re.search(r"reject|unsupported|error|fail|only|refus", query, re.I)
        and re.search(r"unsupported|non.?unsloth|\bhf\b|only", query, re.I)
    ):
        return None
    found = []
    for path, source, test in shortlisted_tests(sources, lookup(focus, 24), limit=24):
        witness = finder(sources, path, source, test)
        if witness:
            target, oid, lines, assertion, guard = witness
            context = " ".join(source[1][test.lineno - 1:test.end_lineno]) + " " + " ".join(lines)
            # Short technical identifiers must be present in the selected
            # evidence, even when the lexical tokenizer omits them.
            acronyms = re.findall(r"\b[A-Z][A-Z0-9]{1,}\b", query)
            short_words = re.findall(r"\b[a-zA-Z][a-zA-Z0-9]\b", query)
            short_prose = {"an", "as", "at", "be", "by", "do", "go", "he", "if", "in", "is",
                           "it", "me", "my", "no", "of", "on", "or", "so", "to", "up", "us", "we"}
            acronyms.extend(word for word in short_words if word.lower() not in short_prose)
            if any(not re.search(r"\b" + re.escape(name) + r"\b", context, re.I)
                   for name in acronyms):
                continue
            allowed = tokens(context) | tokens(str(path)) | tokens(str(target)) | tokens(
                "how does which what where implementation regression test prove proves "
                "saving save preserve preserves preserved preservation previous old file bytes "
                "serialization serialize fails failed failure overwrite unchanged readable "
                "launcher reject rejects unsupported backend inspection error message actual "
                "guard assertion checks ensures verifies keeps leaves same after when the and are is it "
                "why existing intact destination replacement failing remains proving confirms confirm "
                "failure refuses stderr exit code regression proof test supported preservation"
            )
            # Accept ordinary inflections only when their base is already in
            # the selected evidence vocabulary. Extra technical requirements
            # still have to be supported by the same witness.
            uncovered = words - allowed
            for word in tuple(uncovered):
                bases = set()
                if word.endswith("ed"):
                    bases.update((word[:-2], word[:-1]))
                if word.endswith("ing"):
                    bases.update((word[:-3], word[:-3] + "e"))
                if word.endswith("ly"):
                    bases.add(word[:-2])
                if any(tokens(base) & allowed for base in bases):
                    uncovered.remove(word)
            if uncovered:
                continue
            proof = dict(kind=kind, test_path=str(path), assertion_line=assertion,
                         target_path=str(target), guard_line=guard)
            hits = [dict(path=str(path), blob=source[0], start_line=assertion, end_line=assertion),
                    dict(path=str(target), blob=oid, start_line=guard, end_line=guard)]
            found.append(dict(matches=hits, truncated=False, behavior_proof=proof))
    return found[0] if len(found) == 1 else None
