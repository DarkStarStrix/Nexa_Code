"""Rank a bounded set of tests that unpack a fixture and call its returned receiver."""

import ast
import os
import re
from collections import Counter

from .pairing import bindings, dotted, local_nodes, tokens
from .receivers import receiver_class, shortlisted_tests, unique_best

NUMBERS = "zero one two three four five six seven eight nine ten".split()


def diagnostic_terms(text):
    return {"oom"} if re.search(r"\b(?:oom|out[- ]of[- ]memory)\b", text.replace("_", " "), re.I) else set()


def features(text):
    words = tokens(text)
    words.update(diagnostic_terms(text))
    digits = set(re.findall(r"\b\d+\b", text))
    for word in list(words):
        stem = re.sub(r"(.)\1(?:ed|ing)$", r"\1", word)
        if stem != word:
            words.add(stem)
        elif len(word) >= 7 and word.endswith(("able", "ed")):
            words.add(word.removesuffix("able").removesuffix("ed"))
    for i, word in enumerate(NUMBERS):
        if word in words or str(i) in digits:
            words.add(f"number{i}")
    return words


def constant_hook(test, replacement, before, path):
    if isinstance(replacement, ast.Lambda):
        value = replacement.body
    elif isinstance(replacement, ast.Name):
        defs = [node for node in test.body if isinstance(node, ast.FunctionDef)
                and node.name == replacement.id and not node.decorator_list and node.end_lineno < before]
        if len(defs) != 1 or replacement.id not in bindings(test, path)[1]:
            return None
        returns = [n for n in local_nodes(defs[0]) if isinstance(n, ast.Return)]
        if len(returns) != 1 or returns[0] is not defs[0].body[-1]:
            return None
        value = returns[0].value
    else:
        return None
    return value.value if isinstance(value, ast.Constant) and type(value.value) is bool else None


def hook_ranges(test, call, conditions, path):
    hooks = {}
    unconditional = {id(s.value) for s in test.body if isinstance(s, ast.Expr)}
    for patch in local_nodes(test):
        if (isinstance(patch, ast.Attribute) and isinstance(patch.ctx, (ast.Store, ast.Del))
                and patch.lineno < call.lineno and dotted(patch.value) == dotted(call.func.value)):
            hooks[patch.attr] = None
        if not (isinstance(patch, ast.Call) and patch.lineno < call.lineno and
                dotted(patch.func) in {"monkeypatch.setattr", "setattr"} and len(patch.args) == 3 and
                dotted(patch.args[0]) == dotted(call.func.value) and isinstance(patch.args[1], ast.Constant)):
            continue
        name = patch.args[1].value
        hooks[name] = constant_hook(test, patch.args[2], patch.lineno, path) if id(patch) in unconditional else None
    preferred, excluded = [], []
    for cond in conditions:
        if not isinstance(cond.test, ast.Call):
            continue
        head, _, name = dotted(cond.test.func).partition(".")
        outcome = hooks.get(name)
        if head != "self" or outcome is None:
            continue
        for block, ranges in ((cond.body, preferred if outcome else excluded),
                              (cond.orelse, excluded if outcome else preferred)):
            if block:
                ranges.append((block[0].lineno, block[-1].end_lineno))
    return preferred, excluded


def method_anchor(fn, source, test, question, call, path):
    lines = source[1]
    context = tokens(test.name)
    vocab = [features(line) for line in lines[fn.lineno - 1 : fn.end_lineno]]
    counts = Counter(w for terms in vocab for w in terms)

    def strength(words):
        return sum((2 * (w in question) + (w in context)) / counts[w] ** 0.5 for w in sorted(words) if w in counts)

    # Conditions describe effects below them. Only carry that context into the
    # true branch. For a multiline call score its keyword computations separately.
    conditions = [n for n in local_nodes(fn) if isinstance(n, ast.If)]
    regions = [(n.body[0].lineno, n.body[-1].end_lineno, tokens(ast.unparse(n.test))) for n in conditions]
    branches, excluded = hook_ranges(test, call, conditions, path)
    scored = []
    for node in local_nodes(fn):
        if not isinstance(node, (ast.Assign, ast.AugAssign, ast.keyword, ast.Return, ast.Expr)):
            continue
        line = node.lineno
        if any(lo <= line <= hi for lo, hi in excluded):
            continue
        if branches and not any(lo <= line <= hi for lo, hi in branches):
            continue
        own = vocab[line - fn.lineno]
        inherited = set()
        for lo, hi, terms in regions:
            if lo <= line <= hi:
                inherited |= terms
        value = getattr(node, "value", None)
        # Prefer state writes and computed arguments over bookkeeping/diagnostic calls.
        if (
            isinstance(node, ast.Expr)
            and isinstance(value, ast.Call)
            and dotted(value.func).split(".")[0].lower() in {"log", "logger", "logging"}
        ):
            continue
        score = strength(own) + strength(inherited) * 0.65
        if isinstance(value, ast.BinOp) and isinstance(node, ast.keyword):
            score += strength(own | inherited) * 0.45
        if branches and isinstance(node, ast.Assign) and isinstance(value, ast.Constant) and value.value in (0, None):
            score += 2
        if score > 0:
            scored.append((score, line))
    if not scored:
        return None
    return max(scored, key=lambda item: item[0])[1]


def fixture_candidates(path, src, test, question, expanded, requested_numbers):
    setup_numbers = set()
    receivers = {}
    checks_after = {}
    checks = []
    for stmt in reversed(test.body):
        expr = getattr(stmt, "value", None)
        if (isinstance(stmt, ast.Assert) or (isinstance(stmt, ast.Expr) and isinstance(expr, ast.Call)
                and dotted(expr.func).split(".")[-1].startswith("assert_"))):
            checks.append(stmt)
        elif isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute):
            checks_after[stmt.lineno] = tuple(reversed(checks))
            checks = []
    shared = None
    for stmt in test.body:
        if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call):
            positional = {
                f"number{n.value}" for n in stmt.value.args if isinstance(n, ast.Constant) and type(n.value) is int
            }
            setup_numbers.update(positional)
            if len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Tuple):
                for item in stmt.targets[0].elts:
                    if isinstance(item, ast.Name):
                        receivers[item.id] = positional
        call = getattr(stmt, "value", None)
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
            continue
        name = dotted(call.func.value)
        if name not in receivers:
            continue
        if shared is None:
            shared = features("\n".join(src[1][test.lineno - 1:test.end_lineno])) & question
            named = features(test.name) & question
            if len(shared) < 2 or (not named and len(shared) < 4):
                return
        checks = checks_after.get(stmt.lineno, ())
        if checks:
            score = (
                len(shared)
                + 3 * len(named)
                + 4 * len(named & expanded)
                + 3 * len(requested_numbers & setup_numbers)
                + 3 * len(requested_numbers & receivers[name])
            )
            if len(requested_numbers) >= 2 and requested_numbers <= setup_numbers:
                score += 4
            yield score, path, src, test, call, checks


def observation(check, test, call, fn, path):
    """Describe the visible value being checked; proximity alone is insufficient."""
    expr = check.test if isinstance(check, ast.Assert) else check.value
    reads = {n.id for n in ast.walk(expr) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    assignment = next((s for s in test.body if isinstance(s, ast.Assign) and s.value is call), None)
    stable = bindings(test, path)[1]
    if assignment and any(isinstance(t, ast.Name) and t.id in reads & stable for t in assignment.targets):
        return "return value"
    receiver = dotted(call.func.value)
    intervening = [s for s in test.body if call.end_lineno < s.lineno < check.lineno]
    writes = {n.attr for n in local_nodes(fn) if isinstance(n, ast.Attribute)
              and dotted(n.value) == "self" and isinstance(n.ctx, ast.Store)}
    attrs = [n for n in ast.walk(expr) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load)]
    overwritten = {dotted(n) for s in intervening for n in ast.walk(s)
                   if isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del))}
    if any(dotted(n.value) == receiver and n.attr in writes and dotted(n) not in overwritten for n in attrs):
        return "receiver field written by the method"
    params = [arg.arg for arg in (*fn.args.posonlyargs, *fn.args.args)][1:]
    inputs = [(formal, actual) for formal, actual in zip(params, call.args)]
    inputs.extend((kw.arg, kw.value) for kw in call.keywords if kw.arg)
    writes = {dotted(n) for n in local_nodes(fn) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
    for formal, actual in inputs:
        if isinstance(actual, ast.Name) and actual.id in stable:
            for field in attrs:
                if (dotted(field.value) == actual.id and f"{formal}.{field.attr}" in writes
                        and dotted(field) not in overwritten):
                    return "argument field written by the method"
    return None


def fixture_pair(sources, rows, query, existing=None):
    required = set()
    if existing:
        required = diagnostic_terms(query)
        if not required:
            return None
    question = features(query)
    numbers = {w for w in question if w.startswith("number")}
    expanded = question - tokens(query) - numbers
    candidates = []
    for path, src, test in shortlisted_tests(sources, rows):
        if required and not required <= features(test.name):
            continue
        candidates.extend(fixture_candidates(path, src, test, question, expanded, numbers))
    # Only resolve the most topical tests. Ambiguous paths retain lexical fallback.
    matches = []
    candidates.sort(key=lambda c: -c[0])
    for score, path, src, test, call, checks in candidates[:4]:
        if matches and score < matches[0][0]:
            break
        receiver = receiver_class(sources, call.func.value, test, call.lineno, path, call.func.attr)
        if not receiver:
            continue
        impl, cls = receiver
        if existing:
            # A true call in another subsystem can mention the same failure. Displace
            # it only for a receiver explicitly named in the question and absent there.
            previous = features(" ".join(os.fsdecode(r[0]) + " " + r[3] + " " + r[6] for r in existing[:2]))
            if not (tokens(cls.name) & question) - previous:
                continue
        if cls.decorator_list or cls.keywords or call.func.attr not in bindings(cls, impl)[1]:
            continue
        fn = next((n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == call.func.attr), None)
        if not fn or fn.decorator_list:
            continue
        if required and not any(
            isinstance(cond, ast.If)
            and isinstance(cond.test, ast.Call)
            and required <= features(dotted(cond.test.func))
            for cond in local_nodes(fn)
        ):
            continue
        data = sources.load(impl)
        line = method_anchor(fn, data, test, question, call, path)
        if not line:
            continue
        supported = [(s, relationship) for s in checks if (relationship := observation(s, test, call, fn, path))]
        if not supported and existing:
            continue
        check, relationship = (
            max(supported, key=lambda item: len(features(ast.unparse(item[0])) & question))
            if supported else (call, None)
        )
        anchor = check.lineno if relationship else call.end_lineno
        hit = (os.fsencode(path), src[0], "text", test.name, anchor, anchor, src[1][anchor - 1])
        body = (os.fsencode(impl), data[0], "text", fn.name, line, line, data[1][line - 1])
        proof = dict(
            kind="fixture_method" if relationship else "fixture_call",
            test_path=str(path),
            target_path=str(impl),
            guard_line=line,
            expression=dotted(call.func),
            call_line=call.lineno,
            definition_line=fn.lineno,
        )
        if not relationship:
            proof["call_end_line"] = call.end_lineno
        if relationship:
            proof.update(assertion_line=check.lineno, observation=relationship)
        matches.append((score, hit, body, proof))
    if matches and len(candidates) > 4 and candidates[4][0] >= matches[0][0]:
        return None
    return unique_best(matches)
