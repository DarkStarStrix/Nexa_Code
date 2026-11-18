"""Bounded source-only walkthrough for the checkpoint payload restoration contract.

A broad implementation question is not a request for a test/implementation pair.
This route admits only an explicit request vocabulary and a witnessed AST contract;
it never promotes test candidates or claims execution. Unknown payload layouts,
missing operations, changed guards and multiple implementations abstain.
"""
import ast
import os
import re
from pathlib import PurePosixPath

from .navigation import Query
from .pairing import bindings, dotted, local_nodes
from .retrieval import MEMBERS, SCOPE, revision_snapshot
from .receivers import replaced_method


def restoration_request(question):
    words = re.findall(r"[a-z_]+|\d+", question.lower())
    vocabulary = set('how does checkpoint checkpoints restoration restore restores restoring the model optimizer scheduler and training global step steps when resuming resume state states what happens if is missing or incompatible work works'.split())
    required = {'checkpoint', 'model', 'optimizer', 'scheduler'}
    return (bool(words) and words[0] == 'how' and set(words) <= vocabulary
            and required <= set(words) and bool({'step', 'steps'} & set(words))
            and bool({'restore', 'restores', 'restoring', 'restoration'} & set(words)))


def matching_statements(owner, text):
    expected = ast.dump(ast.parse(text).body[0])
    return [node for node in local_nodes(owner)
            if isinstance(node, ast.stmt) and ast.dump(node) == expected]


def one(owner, text):
    matches = matching_statements(owner, text)
    return matches[0] if len(matches) == 1 else None


def method(cls, name):
    methods = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == name]
    # Reject descriptors, duplicate methods and class-level rebinding.
    if len(methods) != 1 or methods[0].decorator_list or name not in bindings(cls, PurePosixPath('source.py'))[1]:
        return None
    return methods[0]


def validated_restore(cls):
    resume = method(cls, 'resume_from_checkpoint')
    fit = method(cls, 'fit')
    if not resume or not fit:
        return None
    if [a.arg for a in resume.args.args] != ['self', 'model', 'payload']:
        return None
    strict = dict(zip((a.arg for a in resume.args.kwonlyargs), resume.args.kw_defaults)).get('strict')
    if not isinstance(strict, ast.Constant) or strict.value is not True:
        return None
    # Parameters must not be rebound before the witnessed reads/calls.
    if not {'self', 'model', 'payload', 'strict'} <= bindings(resume, PurePosixPath('source.py'))[1]:
        return None
    patterns = [
        'state_dict = payload.get("model_state")',
        'if state_dict is not None:\n    model.load_state_dict(state_dict, strict=strict)',
        'trainer_state = payload.get("trainer_state") or {}',
        'last_epoch = trainer_state.get("epoch", -1)',
        'self.state.epoch = max(0, last_epoch + 1)',
        'self.state.global_step = trainer_state.get("global_step", 0)',
        'self.state.best_metric = trainer_state.get("best_metric")',
        'self.state.should_stop = False',
        'if not self.config.training.checkpoint.reset_optimizer_on_resume:\n    self._stashed_optimizer_state = payload.get("optimizer_state")\n    self._stashed_scheduler_state = payload.get("scheduler_state")',
    ]
    witnesses = [one(resume, pattern) for pattern in patterns]
    # All witnesses must be unconditional top-level statements in source order.
    if any(node is None or node not in resume.body for node in witnesses):
        return None
    if [n.lineno for n in witnesses] != sorted(n.lineno for n in witnesses):
        return None
    allowed = {id(node) for witness in witnesses for node in ast.walk(witness)}
    protected = {'state_dict', 'trainer_state', 'last_epoch', 'self.state', 'self.state.epoch',
                 'self.state.global_step', 'self.state.best_metric', 'self.state.should_stop',
                 'self._stashed_optimizer_state', 'self._stashed_scheduler_state'}
    for node in ast.walk(resume):
        if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, (ast.Store, ast.Del)):
            if dotted(node) in protected and id(node) not in allowed:
                return None
        if isinstance(node, (ast.Return, ast.Raise, ast.Try)):
            return None
    fit_patterns = [
        'optimizer = self._build_optimizer(model)',
        'if self._stashed_optimizer_state is not None:\n    optimizer.load_state_dict(self._stashed_optimizer_state)',
        'scheduler = self._build_scheduler(optimizer)',
        'if self._stashed_scheduler_state is not None and scheduler is not None:\n    scheduler.load_state_dict(self._stashed_scheduler_state)',
    ]
    fit_witnesses = [one(fit, pattern) for pattern in fit_patterns]
    if any(node is None or node not in fit.body for node in fit_witnesses):
        return None
    if [n.lineno for n in fit_witnesses] != sorted(n.lineno for n in fit_witnesses):
        return None
    # Nothing between build and load can replace the constructed objects/state.
    start, end = fit.body.index(fit_witnesses[0]), fit.body.index(fit_witnesses[-1])
    if fit.body[start:end + 1] != fit_witnesses:
        return None
    return resume, fit_witnesses


def restoration_evidence(revision, question, scope, max_bytes):
    if not restoration_request(question):
        return None
    q = Query(revision.config, revision.repo, revision.sha, scope, max_bytes, revision=revision)
    # Indexes select candidate files only. ASTs are parsed from Git-verified blobs.
    with revision_snapshot(revision, scope, 1) as (db, params, _):
        paths = db.execute(
            f'''SELECT DISTINCT v.path FROM variants v {MEMBERS}
                JOIN spans s ON s.key=v.key WHERE {SCOPE} AND s.kind='definition'
                AND (s.name='resume_from_checkpoint' OR s.name LIKE '%.resume_from_checkpoint')
                ORDER BY v.path LIMIT 17''', params,
        ).fetchall()
    if len(paths) > 16:
        return q.finish('insufficient_evidence', 'Too many checkpoint restoration candidates for the bounded source walkthrough.', link=None)
    candidates = []
    for (raw_path,) in paths:
        path = os.fsdecode(raw_path)
        rel = PurePosixPath(path)
        if rel.suffix != '.py' or 'tests' in rel.parts or rel.name.startswith('test_'):
            continue
        src = q.load(path)
        if not src or src.tree is None:
            continue
        for cls in src.tree.body:
            if not isinstance(cls, ast.ClassDef) or cls.decorator_list or cls.keywords:
                continue
            if cls.name not in bindings(src.tree, rel)[1]:
                continue
            if any(replaced_method(src.tree, name, float('inf'), cls.name) for name in ('resume_from_checkpoint', 'fit')):
                continue
            if any(replaced_method(node, name, float('inf'), 'self') for node in cls.body if isinstance(node, ast.FunctionDef) for name in ('resume_from_checkpoint', 'fit')):
                continue
            validated = validated_restore(cls)
            if validated:
                candidates.append((src, cls, *validated))
    if len(candidates) != 1:
        return q.finish('insufficient_evidence', 'No unique checkpoint payload restoration implementation satisfies the source contract in scope.', link=None)
    src, cls, resume, fit_witnesses = candidates[0]
    q.add(src, resume.lineno, 'implementation', resume.end_lineno)
    q.add(src, fit_witnesses[0].lineno, 'implementation', fit_witnesses[-1].end_lineno)
    for hit in q.excerpts:
        hit['anchor_line'] = hit['start_line']
        raw = b'\n'.join(src.lines[hit['start_line'] - 1:hit['end_line']])
        try:
            raw.decode('utf-8')
            hit['encoding'] = 'utf-8'
        except UnicodeDecodeError:
            hit['encoding'] = 'iso-8859-1'
    return q.finish(
        'partial_evidence',
        'Static source walkthrough of ' + cls.name + '.resume_from_checkpoint and its same-class fit state loads; not runtime or test proof. '
        'Optimizer/scheduler state is stashed only when reset_optimizer_on_resume is false. '
        'Missing-file handling and the outcome of incompatible state loading are not established by these excerpts; other checkpoint APIs may differ.',
        link=None,
        coverage={'model': 'strict_flag_forwarded_default_true', 'optimizer': 'conditional_stash_and_fit_load',
                  'scheduler': 'conditional_stash_and_fit_load', 'training_step': 'payload_global_step_assignment',
                  'missing_checkpoint': 'unresolved', 'incompatible_checkpoint': 'strict_load_call_only'},
    )
