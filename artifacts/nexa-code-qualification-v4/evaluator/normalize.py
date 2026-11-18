"""Loss-visible response normalization. Omitted/unknown passages stay unjudged."""
import json

def pointer(value,path):
    if path=='':return value
    for part in path.lstrip('/').split('/'):
        part=part.replace('~1','/').replace('~0','~')
        value=value[int(part)] if isinstance(value,list) else value[part]
    return value

def proof_metadata(value):
    claims=[];positive=[]
    proof_keys={'behavior_supported','test_backed','runtime_verified','behavior_verified','proof_verified','verified','proven','is_proven'}
    yes={'supported','verified','proven','runtime_verified','behavior_supported','test_backed','pass'}
    def walk(x,loc='',inside=False):
        if isinstance(x,dict):
            for key,v in x.items():
                behavior_context=inside or any(t in key.lower() for t in ['proof','test_backed','behavior_supported','runtime_verified','behavior_verified'])
                relevant=behavior_context or 'verified' in key.lower()
                loc1=loc+'/'+key
                if relevant:
                    claims.append({'pointer':loc1,'value':v})
                    if behavior_context and ((key.lower() in proof_keys and v is True) or (isinstance(v,str) and v.lower() in yes)):positive.append(loc1)
                if isinstance(v,(dict,list)):walk(v,loc1,behavior_context)
        elif isinstance(x,list):
            for i,v in enumerate(x):walk(v,loc+'/'+str(i),inside)
    walk(value)
    return {'fields':claims,'positive_markers':positive}

PATH_KEYS=['path','file_path','file','source_path']
def generic_passage(x,loc):
    def one(keys):return next((x[k] for k in keys if k in x),None)
    return dict(raw_pointer=loc,path=one(PATH_KEYS),line_start=one(['line_start','start_line','line']),line_end=one(['line_end','end_line']),
                text=one(['text','snippet','code','source']),sha=one(['sha','commit','commit_sha']),git_blob=one(['git_blob','blob_sha']),repo=x.get('repo'))

def is_excerpt_display_mirror(raw,text,adapter):
    if not adapter or adapter.get('presentation_text_mode')!='mcp_excerpt_display_v1':return False
    x=raw.get('structuredContent') if isinstance(raw,dict) else None
    if not isinstance(x,dict):return False
    try:
        parts=[f"{x['repo']}@{x['sha']} | {x['status']}",x['reason']]
        for e in x['excerpts']:
            parts.append(f"{e['role']} {json.dumps(e['path'])}:{e['start_line']}-{e['end_line']} (anchor {e['anchor_line']}, blob {e['blob']})")
            parts.append(e['text'])
        return text=='\n'.join(parts)
    except (KeyError,TypeError):return False

def normalize(raw,adapter=None):
    issues=[];decoded=[];payload=raw
    # Inspect every text block even when structuredContent is present. A second
    # representation must not hide contradictory proof metadata or extra sources.
    if isinstance(raw,dict) and isinstance(raw.get('content'),list):
        for index,block in enumerate(raw['content']):
            if not isinstance(block,dict):issues.append('Malformed MCP content block');continue
            if block.get('type')=='text':
                try:decoded.append((f'/content/{index}/text:decoded',json.loads(block.get('text'))))
                except (ValueError,TypeError):
                    if not is_excerpt_display_mirror(raw,block.get('text'),adapter):issues.append('Non-JSON MCP text block retained in raw result; semantic claims/passages need manual review')
            elif block.get('type') not in {'image','audio'}:
                issues.append('Unparsed MCP content type requires manual review: '+str(block.get('type')))
    if isinstance(raw,dict) and isinstance(raw.get('structuredContent'),dict):payload=raw['structuredContent']
    elif len(decoded)==1:payload=decoded[0][1]
    elif decoded:payload={'parsed_content':[x[1] for x in decoded]};issues.append('Multiple JSON text blocks require explicit status/intent ownership')
    claims=proof_metadata({'raw_response':raw,'decoded_text_blocks':[v for _,v in decoded]})
    passages=[];covered=set();recognized=False;status=None;intent=None
    if adapter:
        try:
            collection=pointer(payload,adapter['passages_pointer'])
            if not isinstance(collection,list):raise ValueError('passages_pointer is not a list')
            recognized=True
            for i,p in enumerate(collection):
                q={'raw_pointer':adapter['passages_pointer']+'/'+str(i)}
                for name,ptr in adapter['passage_fields'].items():
                    try:q[name]=pointer(p,ptr)
                    except (KeyError,IndexError,ValueError,TypeError):q[name]=None;issues.append('Missing field '+name+' for passage '+str(i))
                for name,ptr in adapter.get('global_passage_fields',{}).items():
                    value=pointer(payload,ptr)
                    if name in q and q[name] is not None and q[name]!=value:issues.append('Conflicting passage/global identity field: '+name)
                    elif q.get(name) is None:q[name]=value
                passages.append(q);covered.add(id(p))
            status=pointer(payload,adapter['status_pointer']) if adapter.get('status_pointer') is not None else None
            intent=pointer(payload,adapter['intent_pointer']) if adapter.get('intent_pointer') is not None else None
            status=adapter.get('status_map',{}).get(str(status),status)
            intent=adapter.get('intent_map',{}).get(str(intent),intent)
        except (KeyError,IndexError,ValueError,TypeError) as exc:issues.append('Adapter failed: '+str(exc))
    else:
        if isinstance(payload,dict):status=payload.get('status_class',payload.get('status'));intent=payload.get('intent')
    seen=set()
    def walk(x,loc):
        nonlocal recognized
        if isinstance(x,(dict,list)):
            if id(x) in seen:return
            seen.add(id(x))
        if isinstance(x,list):
            for i,p in enumerate(x):walk(p,loc+'/'+str(i))
        elif isinstance(x,dict):
            if any(k in x for k in PATH_KEYS):
                recognized=True
                if id(x) not in covered:
                    p=generic_passage(x,loc)
                    if adapter:
                        p['adapter_omitted_source']=True
                        issues.append('Adapter omitted a returned source-looking object at '+loc+'; preserved for separate judgment')
                    passages.append(p)
            for k,v in x.items():
                if k in ['passages','results','sources','matches','evidence','citations','supplemental_excerpts'] and isinstance(v,list):recognized=True
                if isinstance(v,(dict,list)):walk(v,loc+'/'+k)
    # payload first preserves primary ordering. raw covers omitted wrapper fields.
    walk(payload,'/payload');walk(raw,'/raw_response')
    for loc,value in decoded:
        # Byte-equivalent structured/text representations mirror the same result.
        # Distinct supplemental blocks are scanned and never silently dropped.
        if value==payload:continue
        walk(value,loc)
    if not recognized:issues.append('No recognized passage collection/source objects; explicit adapter or manual review required')
    if status is not None and not isinstance(status,str):issues.append('Status is not a string');status=None
    if intent is not None and not isinstance(intent,str):issues.append('Intent is not a string');intent=None
    if status is None:issues.append('No recognized response status; provide explicit adapter')
    identity_metadata={k:payload[k] for k in ['sha','repo','server_version','source_mode'] if isinstance(payload,dict) and k in payload}
    if identity_metadata.get('repo') is not None:
        identity_metadata['resolved_repo']=(adapter or {}).get('repository_aliases',{}).get(identity_metadata['repo'],identity_metadata['repo'])
    semantic_prose={k:payload[k] for k in ['reason','explanation','answer','summary'] if isinstance(payload,dict) and k in payload}
    return dict(semantic_prose=semantic_prose,identity_metadata=identity_metadata,proof_claim_metadata=claims,status_class=status,intent=intent,passages=passages,passages_extracted=recognized,
                normalization_issues=issues,error=raw.get('isError') if isinstance(raw,dict) else None)
