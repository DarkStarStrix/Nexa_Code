"""Experiment-only, CPU MiniLM retrieval. Model loading is strictly offline."""
import json,os,time
from pathlib import Path
os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',HF_HUB_DISABLE_IMPLICIT_TOKEN='1',TOKENIZERS_PARALLELISM='false')
import numpy as np
import torch
from transformers import AutoModel,AutoTokenizer


class LocalSemantic:
    def __init__(self):
        start=time.perf_counter();torch.set_num_threads(2);torch.set_num_interop_threads(1)
        root=Path('/tmp/nexa-redesign/semantic');self.rows=json.loads((root/'metadata.json').read_text());self.vectors=np.load(root/'vectors.npy',allow_pickle=False)
        self.receipt=json.loads((Path(__file__).parent/'semantic-preparation.json').read_text())
        model='/tmp/nexa-redesign/embedding-model';self.tokenizer=AutoTokenizer.from_pretrained(model,local_files_only=True);self.model=AutoModel.from_pretrained(model,local_files_only=True,trust_remote_code=False,use_safetensors=True).to('cpu').eval();self.load_ms=(time.perf_counter()-start)*1000

    def __call__(self,revision,question,scope):
        if revision.repo!='nexa' or revision.sha!=self.receipt['sha']:
            raise ValueError('Semantic experiment index identity differs from query revision')
        with torch.inference_mode():
            batch=self.tokenizer([question],padding=True,truncation=True,max_length=192,return_tensors='pt');hidden=self.model(**batch).last_hidden_state;mask=batch['attention_mask'].unsqueeze(-1);pooled=(hidden*mask).sum(1)/mask.sum(1).clamp(min=1);vector=torch.nn.functional.normalize(pooled,p=2,dim=1).numpy()[0]
        scores=self.vectors@vector
        eligible=[i for i,r in enumerate(self.rows) if not scope or r[0].startswith(scope+'/')]
        selected=sorted(eligible,key=lambda i:(-float(scores[i]),self.rows[i][0],self.rows[i][4]))[:16]
        additions=[(os.fsencode(r[0]),*r[1:]) for i in selected for r in [self.rows[i]]]
        return additions,{(self.rows[i][0],self.rows[i][3]):float(scores[i]) for i in eligible}
