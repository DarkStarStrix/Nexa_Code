"""Bounded claims backed by a direct test call and its resolved source."""

import ast
import re
from dataclasses import dataclass

from .behavior_relationships import expression, match, resolved_call
from .composed_proofs import broker, embedding, outbox, weighted
from .direct_claims import direct_claim
from .pairing import bindings, dotted
from .receivers import shortlisted_tests
from .registry_proof import registry_witness


@dataclass(frozen=True)
class Contract:
    claim: str
    search: str
    function: str
    exception: str
    message: str
    condition: str
    reason: str


# Each witness searches test assertions for one supported claim.
DIRECT_ERRORS = (
    Contract(
        "missing_override_separator",
        'path : (tests AND config) AND body : ("missing equals" OR "missing separator")', "_parse_override", "ValueError",
        "must be in key=value format", '"=" not in override',
        "The test calls the imported override parser without an equals sign and expects its format error.",
    ),
    Contract(
        "low_destination_space",
        'path : tests AND body : "insufficient disk space"', "_check_disk_space", "StorageError",
        "Insufficient disk space", "free < required * 1.1",
        "The test supplies low free space and checks the error raised by the resolved headroom guard.",
    ),
    Contract(
        "changed_local_artifact_size",
        'path : tests AND body : "size changed"', "load_input_manifest", "ValueError",
        "local input artifact size changed", "candidate.stat().st_size != artifact.bytes",
        "The test changes the local artifact and reloads its manifest, expecting the size-mismatch error.",
    ),
)

def regex_literal(pattern, message):
    # A literal diagnostic substring is sufficient. Regex metacharacters can
    # match a different branch, so leave those assertions to other routes.
    return isinstance(pattern, str) and bool(pattern) and not re.search(r"[.\\^$*+?{}\[\]|()]", pattern) and pattern in message


def guard_line(fn, contract, test_message):
    condition = ast.parse(contract.condition, mode="eval").body
    candidates = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.If) or not match(condition, node.test, {}) or len(node.body) != 1:
            continue
        statement = node.body[0]
        if not isinstance(statement, ast.Raise) or not isinstance(statement.exc, ast.Call):
            continue
        raise_call = statement.exc
        if dotted(raise_call.func) != contract.exception or len(raise_call.args) != 1 or raise_call.keywords:
            continue
        argument = raise_call.args[0]
        fragments = argument.values if isinstance(argument, ast.JoinedStr) else [argument]
        if any(isinstance(part, ast.Constant) and isinstance(part.value, str)
               and contract.message in part.value and regex_literal(test_message, part.value)
               for part in fragments):
            candidates.append((node, statement.lineno))
    if len(candidates) != 1:
        return None
    guard, line = candidates[0]
    if contract.function == "_parse_override" and fn.body[:1] != [guard]:
        return None
    if contract.function == "_check_disk_space" and guard not in fn.body:
        return None
    if contract.function == "load_input_manifest":
        prelude = expression("""
payload = json.loads(path.read_text(encoding="utf-8"))
manifest = cast(InputManifest, InputManifest.model_validate(payload))
""")
        if not match(prelude, fn.body[:2], {}) or len(fn.body) < 3:
            return None
        shape = expression("""
for artifact in manifest.artifacts:
    candidate = Path(artifact.uri)
    if candidate.is_absolute():
        if not candidate.is_file():
            CAP_MISSING
        if candidate.stat().st_size != artifact.bytes:
            CAP_SIZE
        digest = _sha256_file(candidate)
        if digest != artifact.sha256:
            CAP_DIGEST
""")[0]
        # Compare the loop skeleton while retaining the actual raise nodes.
        cap = {}
        for parent in ast.walk(shape):
            if isinstance(parent, ast.If):
                body = parent.body
                if len(body) == 1 and isinstance(body[0], ast.Expr):
                    body[0] = body[0].value
        # Match handles placeholders in statement positions as well.
        if not any(match(shape, stmt, cap := {}) and cap["CAP_SIZE"][1] is guard.body[0]
                   for stmt in fn.body[2:3]):
            return None
    return line


def raises_blocks(test, contract):
    for node in ast.walk(test):
        if not isinstance(node, ast.With) or len(node.body) != 1 or not isinstance(node.body[0], ast.Expr):
            continue
        call = node.body[0].value
        if not isinstance(call, ast.Call):
            continue
        for item in node.items:
            ctx = item.context_expr
            if (not isinstance(ctx, ast.Call) or dotted(ctx.func) != "pytest.raises"
                    or len(ctx.args) != 1 or len(ctx.keywords) != 1 or len(node.items) != 1):
                continue
            if dotted(ctx.args[0]) != contract.exception:
                continue
            message = next((kw.value.value for kw in ctx.keywords if kw.arg == "match" and isinstance(kw.value, ast.Constant)), None)
            if regex_literal(message, contract.message) or regex_literal(contract.message, message or ""):
                yield node, call, message


def checks_input(test, check, call, contract):
    if contract.function == "_parse_override":
        return (len(call.args) == 1 and not call.keywords and isinstance(call.args[0], ast.Constant)
                and isinstance(call.args[0].value, str) and "=" not in call.args[0].value)
    if contract.function == "_check_disk_space":
        if not match(expression("""
src = tmp_path / "ckpt"
src.mkdir()
(src / "weights.bin").write_bytes(b"x" * 4096)
"""), test.body[:3], {}):
            return False
        return any(
            isinstance(node, ast.With) and match(expression("""
with mock.patch("nexa_compute.core.storage.shutil.disk_usage", return_value=mock.Mock(free=128)):
    pass
""")[0].items, node.items, {})
            and node.body == [check]
            for node in test.body[3:]
        ) and match(ast.parse("CAP_CALL(src, tmp_path)", mode="eval").body, call, {})
    return (
        len(test.body) >= 2 and test.body[-1] is check
        and match(expression('Path(manifest.artifacts[0].uri).write_bytes(b"changed")')[0], test.body[-2], {})
        and match(ast.parse('CAP_CALL(tmp_path / "input.json")', mode="eval").body, call, {})
        and match(expression("""
job_path = _write_job(tmp_path)
job, manifest, _ = load_job(job_path)
first = plan_partitions(job, manifest)
second = plan_partitions(job, manifest)
assert [item.partition_id for item in first] == [item.partition_id for item in second]
assert [item.ordinal for item in first] == [0, 1, 2]
assert all("{attempt_id}" in item.output_manifest for item in first)
"""), test.body[:-2], {})
    )


def override_value(test, resolve):
    capture = {}
    if not match(expression("""
CAP_RESULT = CAP_PARSE(CAP_INPUT)
assert CAP_RESULT["experiment"]["notes"] == CAP_VALUE
"""), test.body, capture):
        return None
    input_node, value = (capture[key][1] for key in ("CAP_INPUT", "CAP_VALUE"))
    if not (isinstance(input_node, ast.Constant) and isinstance(input_node.value, str)
            and isinstance(value, ast.Constant) and isinstance(value.value, str)
            and "=" in value.value and input_node.value == "experiment.notes=" + value.value):
        return None
    target = resolve(test.body[0].value)
    if not target or target[3].name != "_parse_override":
        return None
    split = expression('key, raw_value = override.split("=", 1)')[0]
    fallback = expression("""
try:
    value = json.loads(raw_value)
except json.JSONDecodeError:
    value = raw_value
""")[0]
    rest = expression("""
nested_keys = key.split(".")
_validate_override_path(nested_keys)
current: Dict[str, Any] = {}
cursor = current
for nested_key in nested_keys[:-1]:
    cursor[nested_key] = {}
    cursor = cursor[nested_key]
cursor[nested_keys[-1]] = value
return current
""")
    body = target[3].body
    if (len(body) < 3 or not match(split, body[1], {}) or not match(fallback, body[2], {})
            or not match(rest, body[3:], {})):
        return None
    return target, test.body[1].lineno, body[1].lineno


COMPOSED = {
    "embedding_batch_shape": ('path : tests AND body : "vector output is one embedding"', embedding,
        "The test submits two rows to a single-vector embedding model. The resolved adapter forwards the predictions to the runtime shape guard."),
    "weighted_rate_bootstrap": ('path : tests AND body : "rate bootstrap uses same weights"', weighted,
        "The imported aggregate uses the same weighted reducer for the point value and resampled records. The test checks the point and upper bound."),
    "late_lease_release": ('path : tests AND body : "late release cannot revoke replacement"', lambda *args: broker(*args, unknown=False),
        "The test releases the original lease ID after reallocation and checks both surviving IDs. The broker filters persisted leases by the released ID."),
    "unknown_lease_release": ('path : tests AND body : "unknown release preserves expired reservation"', lambda *args: broker(*args, unknown=True),
        "The test releases an unknown ID then reads the same inventory from the broker. The filter removes only matching IDs."),
    "bounded_outbox_order": ('path : tests AND body : "bounded priority retains old work"', outbox,
        "The test records upload order with one worker. The outbox places a priority prefix before ordinary entries and caps the resulting batch."),
}


def direct_behavior_proof(sources, question, lookup):
    claim = direct_claim(question)
    contract = next((c for c in DIRECT_ERRORS if c.claim == claim), None)
    composed = COMPOSED.get(claim)
    if composed:
        focus = composed[0]
    elif contract:
        focus = contract.search
    elif claim == "extra_equals_in_value":
        focus = 'path : tests AND body : "value with equals sign"'
    elif claim == "unknown_spectral_architecture":
        focus = 'path : tests AND body : "unknown architecture"'
    else:
        return None
    findings = {}
    for path, source, test in shortlisted_tests(sources, lookup(focus, 16), limit=16):
        if test.decorator_list:
            continue

        def resolve(call):
            return resolved_call(sources, path, source, test, call)

        proofs = []
        if contract:
            local = bindings(test, path)[2]
            if source[3].get("pytest") != "pytest" or "pytest" in local or contract.exception in local:
                continue
            for check, call, message in raises_blocks(test, contract):
                target = resolve(call)
                if not target or target[3].name != contract.function or not checks_input(test, check, call, contract):
                    continue
                implementation = sources.load(target[0])
                if contract.exception == "ValueError":
                    if contract.exception in source[5] or contract.exception in implementation[5]:
                        continue
                elif (source[3].get(contract.exception) != ".".join((*target[0].with_suffix("").parts, contract.exception))
                      or source[3].get("mock") != "unittest.mock" or "mock" in local):
                    continue
                line = guard_line(target[3], contract, message)
                if line:
                    test_line = check.lineno
                    proofs.append((target, test_line, line))
        elif composed:
            result = composed[1](sources, path, source, test)
            if result:
                proofs.append(result)
        elif claim == "unknown_spectral_architecture":
            result = registry_witness(sources, path, source, test)
            if result:
                proofs.append(result)
        else:
            result = override_value(test, resolve)
            if result:
                proofs.append(result)
        for (target, oid, _, _), assertion, guard in proofs:
            key = str(path), assertion, str(target), guard
            findings[key] = dict(
                matches=[
                    dict(path=str(path), blob=source[0], start_line=assertion, end_line=assertion),
                    dict(path=str(target), blob=oid, start_line=guard, end_line=guard),
                ],
                truncated=False,
                behavior_proof=dict(
                    kind=claim,
                    test_path=str(path), assertion_line=assertion,
                    target_path=str(target), guard_line=guard,
                    explanation=composed[2] if composed else contract.reason if contract else {
                        "extra_equals_in_value": "The test asserts that the parsed value keeps the extra equals sign.",
                        "unknown_spectral_architecture": "The test passes the unknown checkpoint model name through the spectral constructor to the shared registry, where the membership guard raises KeyError.",
                    }[claim],
                ),
            )
    return next(iter(findings.values())) if len(findings) == 1 else None
