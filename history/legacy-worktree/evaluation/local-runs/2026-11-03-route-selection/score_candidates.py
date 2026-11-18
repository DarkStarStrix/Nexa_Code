exec(open('trace_routes.py').read().split('for name in [')[0])
import nexa_code.guards as guards
orig=guards.pair_candidates
def wrapped(*args,**kw):
 for x in orig(*args,**kw):
  print('SCORE',x[0],x[1][3],x[3]['expression'],x[3]['call_line']);yield x
guards.pair_candidates=wrapped
q='A catalog binds batch size three but the stage command already says two. Find the conflict guard and the test of that exact collision.'
print(read_evidence(cfg,'nexa',spec['base_sha'],q)['status'])
