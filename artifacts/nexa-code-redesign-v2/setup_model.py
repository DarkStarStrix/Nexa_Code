"""Fetch only the pinned public model artifacts; never send repository content."""
import hashlib,json,os
from pathlib import Path
os.environ.update(HF_HOME='/tmp/nexa-redesign/hf-cache',HF_HUB_DISABLE_TELEMETRY='1',HF_HUB_DISABLE_IMPLICIT_TOKEN='1')
from huggingface_hub import snapshot_download
out=Path(__file__).parent;receipt=json.loads((out/'model-receipt.json').read_text());root=Path('/tmp/nexa-redesign/embedding-model')
snapshot_download(receipt['model'],revision=receipt['revision'],local_dir=root,allow_patterns=list(receipt['files']),token=False)
for name,digest in receipt['files'].items():assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,name
print('Pinned public model files verified. All inference is performed separately with offline/local-only loading.')
