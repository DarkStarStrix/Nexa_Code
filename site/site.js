'use strict';
const byId = id => document.getElementById(id);
const element = (tag, text) => {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  return el;
};
const integer = n => Math.round(n).toLocaleString('en-US');
const sourceRoot = 'https://github.com/DarkStarStrix/Nexa_Code/blob/0deffd12ad8836a74a3fa2f345c452ca9ced2090/experimental/';
const menu = byId('menu');
function showMenu(open) {
  menu.setAttribute('aria-expanded', String(open));
  byId('links').classList.toggle('open', open);
}
menu.onclick = () => showMenu(menu.getAttribute('aria-expanded') !== 'true');
document.addEventListener('click', e => { if (!menu.contains(e.target)) showMenu(false); });
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && byId('links').classList.contains('open')) {
    showMenu(false);
    menu.focus();
  }
});

for (const button of document.querySelectorAll('[data-copy]')) {
  const initial = '<svg aria-hidden="true"><use href="#copy"/></svg>Copy';
  button.innerHTML = initial;
  const target = byId(button.dataset.copy);
  button.setAttribute('aria-label', 'Copy ' + target.textContent.split('\n')[0]);
  let reset;
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(target.textContent);
      button.textContent = 'Copied';
    } catch {
      const range = document.createRange();
      range.selectNodeContents(target);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      button.textContent = 'Selected';
    }
    clearTimeout(reset);
    reset = setTimeout(() => button.innerHTML = initial, 1800);
  };
}

const walkthrough = [
  {
    file: 'refresh-hook', highlight: [16],
    rows: [
      [13, 'set -- refresh --workspace "$workspace" --sha "$sha" --if-current'],
      [14, '# A checkout explicitly selects a revision. Commits in idle trees only'],
      [15, '# maintain the shared source until someone asks for navigation.'],
      [16, '[ "${0##*/}" = post-checkout ] || set -- "$@" --when-active']
    ],
    note: byId('explanation').textContent
  },
  {
    file: 'navigator/maintenance.py', highlight: [271,272],
    rows: [
      [271, 'if when_active and not recently_used(current_workspace, path.parent):'],
      [272, '    return dict(result, navigation_deferred=True, reused=False)'],
      [273, 'if state["navigation"] != "ready":'],
      [274, '    reason = "navigation_failed"'],
      [275, '    prepared = prepare(rev.config, repo=rev.repo, sha=rev.sha)']
    ],
    note: 'For a new snapshot, the worker can stop after updating source. The early return skips navigation preparation when the checkout has been idle.'
  },
  {
    file: 'navigator/retention.py', highlight: [20,45],
    rows: [
      [20, 'WARM_SECONDS = 1800'],
      [36, '        age = time.time() - info.st_mtime'],
      [37, '    except FileNotFoundError:'],
      [38, '        age = WARM_SECONDS'],
      [45, '    return 0 <= age < WARM_SECONDS']
    ],
    note: 'A checkout counts as recent for less than 1,800 seconds, or 30 minutes. At the threshold, or without a marker, the return value is false.'
  }
];
const steps = document.querySelectorAll('[data-step]');
function selectStep(index) {
  const {file, highlight, rows, note} = walkthrough[index];
  steps.forEach((step, i) => step.setAttribute('aria-pressed', String(index === i)));
  byId('filename').textContent = file.split('/').pop();
  byId('permalink').href = sourceRoot + file + '#L' + rows[0][0] + '-L' + rows.at(-1)[0];
  const snippet = byId('snippet');
  snippet.replaceChildren();
  snippet.scrollLeft = 0;
  let prev;
  for (const [num, code] of rows) {
    if (prev && num > prev + 1) snippet.append(element('span', '…'));
    const line = element('span');
    if (highlight.includes(num)) line.className = 'spot';
    line.append(element('b', num), code);
    snippet.append(line);
    prev = num;
  }
  byId('explanation').textContent = note;
}
steps.forEach((step, i) => step.onclick = () => selectStep(i));
selectStep(0);

const methods = {candidate:'0.6.4.dev1', stable:'0.6.3', grep:'grep', git_grep:'git grep'};
function makeTable(data) {
  const container = element('div');
  container.className = 'scroll';
  container.tabIndex = 0;
  const table = element('table');
  table.setAttribute('aria-label', 'One request per question, first-read results');
  const head = table.createTHead().insertRow();
  for (const title of ['Method', 'Exact lines', 'All files', 'Complete', 'Mean bytes', 'Bytes / hit', 'Median', 'p95']) {
    const th = element('th', title);
    if (title === 'Exact lines') th.className = 'hit';
    head.append(th);
  }
  const body = table.createTBody();
  for (const [method, label] of Object.entries(methods)) {
    const stats = data.summary[method];
    const row = body.insertRow();
    row.append(element('th', label));
    const cell = row.insertCell();
    cell.className = 'hit';
    const hit = element('div');
    const meter = element('meter');
    meter.max = data.pin_count;
    meter.value = stats.hits;
    meter.setAttribute('aria-label', label + ' required lines');
    hit.append(meter, stats.hits + '/' + data.pin_count);
    cell.append(hit);
    const bytes = data.cases.reduce((n,c) => n + c.methods[method].result.bytes, 0);
    for (const value of [stats.all_files + '/' + data.case_count,
      stats.complete + '/' + data.case_count, integer(stats.mean_bytes),
      stats.hits ? integer(bytes / stats.hits) : '—',
      stats.median_ms.toFixed(2) + ' ms', stats.p95_ms.toFixed(2) + ' ms']) {
      row.append(element('td', value));
    }
  }
  container.append(table);
  return container;
}

function renderCase(entry) {
  const detail = element('details');
  const title = element('summary', entry.question);
  title.append(element('b', '0.6.4.dev1 · ' + entry.methods.candidate.result.hits + '/' + entry.required.length));
  const pattern = element('p', 'Grep expression  ');
  pattern.append(element('code', entry.grep_pattern));
  const keys = element('p', 'Required lines  ');
  for (const [i,[path, num]] of entry.required.entries()) {
    const a = element('a', path.split('/').pop() + ':' + num);
    a.href = sourceRoot + path.slice('experimental/'.length) + '#L' + num;
    keys.append(i ? ', ' : '', a);
  }
  detail.append(title, pattern, keys);
  for (const [method, label] of Object.entries(methods)) {
    const r = entry.methods[method].result;
    const p = element('p');
    p.append(element('strong', label + '  '), r.hits + '/' + entry.required.length + ' lines in ' + integer(r.bytes) + ' bytes.');
    if (r.missing.length) p.append(' Missed ' + r.missing.map(([path,n]) => path.split('/').pop()+':'+n).join(', ') + '.');
    if (r.truncated && r.raw_hits !== undefined) p.append(' Full output contained ' + r.raw_hits + ' required lines in ' + integer(r.raw_bytes) + ' bytes.');
    detail.append(p);
  }
  return detail;
}
let sequence = 0;
async function selectReport() {
  const ticket = ++sequence;
  const panel = document.querySelector('[name=panel]:checked').value;
  const cap = Number(document.querySelector('[name=cap]:checked').value);
  const url = 'data/' + panel + '-' + cap + '.json';
  byId('benchcmd').textContent = './benchmark --compare ' + panel + ' --kib ' + (cap / 1024);
  byId('raw').href = url;
  byId('casebook').href = 'https://github.com/DarkStarStrix/Nexa_Code/blob/interactive-v0.6.4.dev1/benchmarks/public/' +
    (panel === 'original' ? 'cases.json' : 'panels/' + panel + '.json');
  byId('conditions').textContent = '';
  byId('measures').textContent = 'Loading measured results…';
  byId('cases').replaceChildren();
  byId('setupTimes').textContent = '';
  byId('overall').textContent = cap === 8192
    ? 'At 8 KiB, 0.6.4.dev1 returned 88/131 required lines and completed 17/30 questions. Both grep commands returned 67/131 and completed 11/30. The preview kept all 3,151 source lines returned by 0.6.3, counted once per question. Its median was 27.56 ms against 23.57 ms for grep. Its p95 was 36.56 ms against 63.15 ms for grep.'
    : 'At 16 KiB, 0.6.4.dev1 returned 91/131 required lines and completed 17/30 questions. Grep returned 68/131 and git grep returned 67/131. Both completed 11/30. The preview kept all 3,540 source lines returned by 0.6.3, counted once per question. Its median was 31.78 ms against 23.41 ms for grep. Its p95 was 37.50 ms against 63.59 ms for grep.';
  try {
    const response = await fetch(url);
    if (!response.ok) throw Error(response.status);
    const data = await response.json();
    if (ticket !== sequence) return;
    if (data.cap_bytes !== cap || data.suite !== panel ||
        data.versions.candidate !== '0.6.4.dev1' || data.versions.stable !== '0.6.3') throw Error('Wrong report');
    byId('conditions').textContent = data.case_count + ' questions · ' + data.file_count + ' Python files · ' +
      data.pin_count + ' required lines. ' + (panel === 'fresh'
        ? 'Held back until the preview was frozen.' : 'Used during development.') +
      ' Nexa_Code gets the question. Both grep commands get a hand-written expression.';
    const note = element('p');
    if (panel === 'fresh') {
      note.append(element('strong','Five of six single-file questions were complete. '),
        'All four methods missed evidence on every cross-file question. The preview found ' +
        (cap === 8192 ? '10' : '13') + ' of 30 required lines across those six questions.');
    } else if (panel === 'original') {
      note.append(element('strong','The preview recovered all ten previously missing lines. '),
        'Grep remained faster on this small set. Both grep commands missed two required lines.');
    } else {
      note.append(element('strong','The preview more than doubled coverage from 11 to 23 lines. '),
        'Grep had the lowest median. None of the four methods completed a cross-file question on this set.');
    }
    byId('measures').replaceChildren(makeTable(data),note);
    byId('cases').replaceChildren(...data.cases.map(renderCase));
    const t = data.setup_ms;
    byId('setupTimes').textContent = 'Recorded on macOS with Python ' + data.python + '. Setup took ' +
      integer(t.bootstrap) + ' ms for bootstrap, ' + integer(t.fixture) + ' ms for fixture creation, ' +
      integer(t.index) + ' ms for preparation and ' + integer(t.startup) + ' ms for both servers.';
  } catch {
    if (ticket === sequence) byId('measures').textContent = 'The report could not be loaded. Download the JSON or run the command below to inspect the measurements.';
  }
}
document.querySelectorAll('.settings input').forEach(el => el.onchange = selectReport);
selectReport();
