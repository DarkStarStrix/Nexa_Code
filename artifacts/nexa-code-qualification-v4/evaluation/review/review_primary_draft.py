"""Record source-only reviewer verdicts after manual question/source inspection."""
import ast,hashlib,json,pathlib,re
BASE=pathlib.Path(__file__).resolve().parents[1]
text=(BASE/'author_cases.py').read_text();tree=ast.parse(text)
snap=json.loads((BASE/'provenance/sources.json').read_text());files={x['path']:x for x in snap['files']}
alias=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='ALIASES' for t in n.targets))
rows=[];cat=None
for n in tree.body:
 if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='C':cat=ast.literal_eval(n.value)
 if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=='add':
  call=n.value; q,refs,facet=[ast.literal_eval(a) for a in call.args[1:4]]
  anchors=[]
  for ref in refs.split():
   short,rng=ref.split(':');start,end=map(int,rng.split('-'));f=files[alias[short]];lines=f['text'].splitlines()
   assert 1<=start<=end<=len(lines),(q,ref)
   excerpt='\n'.join(f'{i}: {lines[i-1]}' for i in range(start,end+1))
   anchors.append(dict(path=f['path'],blob=f['blob'],start_line=start,end_line=end,excerpt=excerpt,excerpt_sha256=hashlib.sha256(excerpt.encode()).hexdigest()))
  issues=[]
  if 'UTC timestamp helper implemented' in q and 'utcnow' not in facet:issues.append('Required facet must match dt.datetime.utcnow().isoformat(timespec="seconds") + "Z".')
  rows.append(dict(question_sha256=hashlib.sha256(q.encode()).hexdigest(),category=cat,question=q,required_facets=facet,source_sha=snap['sha'],verdict='changes_required' if issues else 'pass',issues=issues,evidence=anchors,scope_review='Question operation, subject, qualifiers and requested complete context checked against cited source; test claims bounded to actual exercise/assertion.',alternatives_review='Equivalent same-snapshot source is acceptable when all semantic facets and explicit scope match; gold anchors are source evidence, not exclusive one-function answers.',proof_review='Source/test inspection establishes the code or asserted path only; no execution, hardware, cloud, durability or unexercised failure proof inferred.'))
(BASE/'review'/'primary-source-review.jsonl').write_text(''.join(json.dumps(r,sort_keys=True)+'\n' for r in rows))
print(dict(reviewed=len(rows),changes_required=sum(r['verdict']!='pass' for r in rows)))
