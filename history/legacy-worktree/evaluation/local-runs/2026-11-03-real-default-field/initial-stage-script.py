from pathlib import Path
import shutil,tempfile
old=Path(Path('/private/tmp/nexa-real-subject-head-current').read_text());p=Path(tempfile.mkdtemp(prefix='nexa-real-default-field-'))
for arm in ['baseline','candidate']:
 shutil.copytree(old/'candidate',p/arm,ignore=shutil.ignore_patterns('__pycache__','*.pyc'));f=p/(arm+'-mcp');f.write_text('#!/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/python\nimport sys\nsys.path.insert(0,'+repr(str(p/arm))+')\nfrom nexa_code.cli import serve\nserve()\n');f.chmod(0o755)
for f in old.iterdir():
 if f.name.endswith('.py') or f.name.endswith('.tsv') or f.name.startswith('real_workflows_'):shutil.copy2(f,p/f.name)
(p/'scale').symlink_to('/private/tmp/nexa-quality.lDCGih/scale',target_is_directory=True)
q=Path(Path('/private/tmp/nexa-real-qualification-v7-current').read_text());shutil.copy2(q/'workflow_replay.py',p/'workflow_replay.py');shutil.copy2(q/'real_workflows_v7.json',p/'real_workflows_v7.json')
f=p/'candidate/nexa_code/owner_candidates.py';s=f.read_text();s+='''

def default_field_candidates(sources, rows, topic):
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
                if not isinstance(expected,ast.Constant) or not isinstance(value,ast.Constant) or type(expected.value)!=type(value.value) or expected.value!=value.value:
                    continue
                line=fields[0].lineno
                found.add(((row[0],src[0],"text",test.name,check.lineno,check.lineno,src[1][check.lineno-1]),
                           (os.fsencode(ip),data[0],"text",name,line,line,data[1][line-1])))
    return next(iter(found)) if len(found)==1 else None
''';f.write_text(s)
f=p/'candidate/nexa_code/retrieval.py';s=f.read_text().replace('import named_class_candidates','import default_field_candidates, named_class_candidates');needle='''            early = named_class_candidates''';assert needle in s;s=s.replace(needle,'''            if "default" in question:
                early = default_field_candidates(sources, lookup(f'path : tests AND name : default AND ({match})',6),question)
                if early:
                    route_reason = "The test constructs an imported class with no arguments and checks a matching literal field default. Validators and runtime behavior are unverified; these are unlinked candidates."
            if not early:
                early = named_class_candidates''');f.write_text(s);Path('/private/tmp/nexa-real-default-field-current').write_text(str(p));print(p)
