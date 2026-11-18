"""Retrieve negative-test evidence through a named package and one declared import."""

import ast
import os
from pathlib import PurePosixPath
import re

from .pairing import bindings, dotted, local_nodes, tokens


def package_term(query):
    names = {
        n.lower()
        for n in re.findall(r"(?<!\w)[A-Z][a-z][A-Za-z0-9_]{2,}\b", query)
        if n.lower()
        not in {
            "where",
            "what",
            "which",
            "find",
            "loading",
            "python",
            "before",
            "after",
            "return",
            "given",
        }
    }
    return next(iter(names)) if len(names) == 1 else None


def from_module(sources, target):
    package, sep, name = target.rpartition(".")
    if not sep or not all(s.isidentifier() for s in target.split(".")):
        return None
    stem = PurePosixPath(*package.split("."))
    found = [
        (path, src) for path in (stem.with_suffix(".py"), stem / "__init__.py") if (src := sources.load(path))
    ]
    if len(found) != 1:
        return None
    path, src = found[0]
    funcs = [f for f in src[2].body if isinstance(f, ast.FunctionDef) and f.name == name]
    if len(funcs) == 1 and name in src[4] and not funcs[0].decorator_list:
        return path, src, funcs[0]
    return None


def local_import_targets(fn):
    nodes = list(local_nodes(fn))
    calls = {dotted(n.func) for n in nodes if isinstance(n, ast.Call)}
    for n in nodes:
        if isinstance(n, ast.ImportFrom) and n.module and not n.level:
            for alias in n.names:
                if (alias.asname or alias.name) in calls:
                    yield n.module + "." + alias.name


def negative_observations(path, src, owner):
    if src[3].get("pytest") != "pytest":
        return
    for test in src[2].body:
        if not isinstance(test, ast.FunctionDef) or not test.name.startswith("test_"):
            continue
        nodes = list(local_nodes(test))
        untouched = [
            n for n in nodes if isinstance(n, ast.Call) and dotted(n.func).endswith(".assert_not_called")
        ]
        if len(untouched) != 1:
            continue
        local = bindings(test, path)[2]
        check = untouched[0]
        mock = dotted(check.func).removesuffix(".assert_not_called")
        stable = bindings(test, path)[1]
        patches = []
        for node in nodes:
            if not isinstance(node, ast.With) or len(node.items) != 1:
                continue
            item = node.items[0]
            expr = item.context_expr
            if not (
                isinstance(expr, ast.Call)
                and len(expr.args) >= 2
                and dotted(item.optional_vars) == mock
                and mock in stable
                and node.lineno <= check.lineno <= node.end_lineno
            ):
                continue
            patcher, _, method = dotted(expr.func).partition(".")
            receiver = dotted(expr.args[0])
            if (
                method == "object"
                and src[3].get(patcher) == "unittest.mock.patch"
                and patcher not in local
                and receiver not in local
                and owner in tokens(src[3].get(receiver, ""))
            ):
                patches.append(node)
        if len(patches) != 1:
            continue
        patch = patches[0]
        for ctx in nodes:
            if (
                not isinstance(ctx, ast.With)
                or len(ctx.items) != 1
                or len(ctx.body) != 1
                or not patch.lineno < ctx.lineno < check.lineno
            ):
                continue
            expected = ctx.items[0].context_expr
            call = getattr(ctx.body[0], "value", None)
            if not (
                isinstance(expected, ast.Call)
                and dotted(expected.func) == "pytest.raises"
                and len(expected.args) == 1
                and isinstance(call, ast.Call)
                and "pytest" not in local
            ):
                continue
            head, sep, tail = dotted(call.func).partition(".")
            if head in src[3] and head not in local:
                yield (
                    test.name,
                    untouched[0].lineno,
                    src[3][head] + sep + tail,
                    dotted(expected.args[0]),
                )


def owner_guard_candidates(sources, query, lookup):
    owner = package_term(query)
    if not owner or not re.search(r"\b(?:before|never|without|launcher|backend|workload)\b", query, re.I):
        return None
    candidates = lookup(f'path : tests AND path : "{owner}" AND body : "assert_not_called"')
    matches = set()
    for path in {PurePosixPath(os.fsdecode(r[0])) for r in candidates}:
        src = sources.load(path)
        if not src:
            continue
        for name, assertion, wrapper, exception in negative_observations(path, src, owner):
            entry = from_module(sources, wrapper)
            if not entry:
                continue
            for target in set(local_import_targets(entry[2])):
                if owner not in tokens(target):
                    continue
                impl = from_module(sources, target)
                if not impl:
                    continue
                ip, data, fn = impl
                for node in local_nodes(fn):
                    if not (
                        isinstance(node, ast.Raise)
                        and isinstance(node.exc, ast.Call)
                        and dotted(node.exc.func) == exception
                    ):
                        continue
                    if not any(
                        isinstance(l, ast.Constant) and isinstance(l.value, str) and owner in tokens(l.value)
                        for arg in node.exc.args
                        for l in ast.walk(arg)
                    ):
                        continue
                    n = node.lineno
                    matches.add(
                        (
                            (
                                os.fsencode(path),
                                src[0],
                                "text",
                                name,
                                assertion,
                                assertion,
                                src[1][assertion - 1],
                            ),
                            (
                                os.fsencode(ip),
                                data[0],
                                "text",
                                fn.name,
                                n,
                                n,
                                data[1][n - 1],
                            ),
                        )
                    )
    return list(next(iter(matches))) if len(matches) == 1 else None


def named_class_candidates(sources, query, match, definitions, lookup):
    """Use a named class and an assertion on a method's conditional return."""
    from .receivers import receiver_class
    words = re.findall(r"[A-Za-z][A-Za-z0-9_]*", query)
    stop = {"where", "which", "what", "does", "that", "this", "after", "before", "from", "with", "when", "then", "and", "the"}
    names = {word.lower() for word in words if re.search(r"[a-z][A-Z]", word)}
    for size in (2, 3):
        for i in range(len(words)-size+1):
            part = words[i:i+size]
            if all(len(w)>2 and w.lower() not in stop for w in part):
                names.add("".join(part).lower())
    if not names:
        return None
    found = definitions('body : class AND name : (' + ' OR '.join('"'+n+'"' for n in sorted(names)) + ')')
    owners = {(PurePosixPath(os.fsdecode(r[0])),r[3]) for r in found
              if r[6].lstrip().startswith('class ') and r[3].lower() in names and len(tokens(r[3])) >= 2}
    if len(owners) != 1:
        return None
    ip, class_name = next(iter(owners))
    topic = tokens(query) - tokens(class_name)
    rows = lookup(f'path : tests AND body : "{class_name}" AND ({match})')
    choices = {}
    visited = set()
    for row in rows:
        path=PurePosixPath(os.fsdecode(row[0]));src=sources.load(path)
        if not src or not path.name.startswith('test_'):
            continue
        for test in src[2].body:
            if not isinstance(test,ast.FunctionDef) or not test.name.startswith('test_') or not test.lineno<=row[4]<=test.end_lineno:
                continue
            if (path,test.lineno) in visited:
                continue
            visited.add((path,test.lineno))
            for check in local_nodes(test):
                if not (isinstance(check,ast.Assert) and isinstance(check.test,ast.Compare)
                        and len(check.test.ops)==1 and isinstance(check.test.ops[0],(ast.Is,ast.Eq))):
                    continue
                call,want=check.test.left,check.test.comparators[0]
                if not (isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute) and isinstance(want,ast.Constant)):
                    continue
                resolved=receiver_class(sources,call.func.value,test,call.lineno,path,call.func.attr)
                if not resolved or resolved[0]!=ip or resolved[1].name!=class_name:
                    continue
                cls=resolved[1];data=sources.load(ip)
                methods=[fn for fn in cls.body if isinstance(fn,ast.FunctionDef) and fn.name==call.func.attr
                         and fn.name in bindings(cls,ip)[1] and not fn.decorator_list]
                if len(methods)!=1:
                    continue
                for branch in local_nodes(methods[0]):
                    if not isinstance(branch,ast.If) or not any(isinstance(n,ast.Return)
                            and isinstance(n.value,ast.Constant) and n.value.value==want.value for n in branch.body):
                        continue
                    shared=tokens(ast.unparse(branch.test)) & topic
                    if not shared:
                        continue
                    n=branch.lineno
                    pair=((row[0],src[0],'text',test.name,check.lineno,check.lineno,src[1][check.lineno-1]),
                          (os.fsencode(ip),data[0],'text',class_name+'.'+methods[0].name,n,n,data[1][n-1]))
                    choices[pair]=(len(shared),len(tokens(src[1][check.lineno-1]) & topic),len(tokens(test.name) & topic))
    order=sorted(choices,key=choices.get,reverse=True)
    if order and (len(order)==1 or choices[order[0]]>choices[order[1]]):
        return list(order[0])


def default_field_candidates(sources, rows, topic, query):
    found=set()
    for row in rows:
        path=PurePosixPath(os.fsdecode(row[0]));src=sources.load(path)
        if not src or not path.name.startswith("test_"):
            continue
        for test in src[2].body:
            if not isinstance(test,ast.FunctionDef) or not test.lineno<=row[4]<=test.end_lineno:
                continue
            stable,local=bindings(test,path)[1:]
            assigned={n.targets[0].id:n.value for n in test.body if isinstance(n,ast.Assign) and len(n.targets)==1
                      and isinstance(n.targets[0],ast.Name) and n.targets[0].id in stable and isinstance(n.value,ast.Call)
                      and not n.value.args and not n.value.keywords}
            for check in test.body:
                if not (isinstance(check,ast.Assert) and isinstance(check.test,ast.Compare) and len(check.test.ops)==1
                        and isinstance(check.test.ops[0],ast.Eq) and isinstance(check.test.left,ast.Attribute)
                        and isinstance(check.test.left.value,ast.Name)):
                    continue
                expr=check.test.left;call=assigned.get(expr.value.id)
                if not call or not isinstance(call.func,ast.Name) or call.func.id in local:
                    continue
                target=src[3].get(call.func.id,"");module,_,name=target.rpartition(".")
                if not module or not tokens(name)&topic:
                    continue
                ip=PurePosixPath(*module.split(".")).with_suffix(".py");data=sources.load(ip)
                if not data:
                    continue
                classes=[n for n in data[2].body if isinstance(n,ast.ClassDef) and n.name==name and not n.decorator_list]
                if len(classes)!=1:
                    continue
                fields=[n for n in classes[0].body if isinstance(n,ast.AnnAssign) and dotted(n.target)==expr.attr]
                if len(fields)!=1:
                    continue
                value=fields[0].value
                if isinstance(value,ast.Call) and data[3].get(dotted(value.func))=="pydantic.Field" and value.args:
                    value=value.args[0]
                expected=check.test.comparators[0]
                if isinstance(expected,ast.Call) and dotted(expected.func)=="pytest.approx" and src[3].get("pytest")=="pytest" and "pytest" not in local and len(expected.args)==1:
                    expected=expected.args[0]
                numeric = [float(x) for x in re.findall(r"(?<![\w.])[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?(?![\w.])",query)]
                if numeric and (not isinstance(expected,ast.Constant) or type(expected.value) not in {int,float} or expected.value not in numeric):
                    continue
                if not isinstance(expected,ast.Constant) or not isinstance(value,ast.Constant) or type(expected.value)!=type(value.value) or expected.value!=value.value:
                    continue
                line=fields[0].lineno
                found.add(((row[0],src[0],"text",test.name,check.lineno,check.lineno,src[1][check.lineno-1]),
                           (os.fsencode(ip),data[0],"text",name,line,line,data[1][line-1])))
    return next(iter(found)) if len(found)==1 else None
