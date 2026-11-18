from pathlib import Path
import json

script = Path(__file__).with_name('run_batch.py')
namespace = {'__file__': str(script), '__name__': 'frozen_runner'}
source = script.read_text().split("run('before',", 1)[0]
exec(compile(source, str(script), 'exec'), namespace)
namespace['run']('regression-final', ['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp'])
namespace['CASES'] = json.loads(script.with_name('independent-questions.json').read_text())
namespace['run']('independent-after', ['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp'])
