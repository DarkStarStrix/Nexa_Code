from pathlib import Path
import json

script = Path(__file__).with_name('run_batch.py')
namespace = {'__file__': str(script), '__name__': 'frozen_runner'}
exec(compile(script.read_text().split("run('before',", 1)[0], str(script), 'exec'), namespace)
command = ['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp']
namespace['run']('final-regression-first', command)
namespace['CASES'] = json.loads(script.with_name('independent-questions.json').read_text())
namespace['run']('final-regression-second', command)
namespace['CASES'] = json.loads(script.with_name('final-independent-questions.json').read_text())
namespace['run']('final-independent', command)
