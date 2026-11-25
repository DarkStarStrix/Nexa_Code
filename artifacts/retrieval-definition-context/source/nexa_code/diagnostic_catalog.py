"""Read opt-in, authority-signed diagnostic observations from local storage."""

import ast
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from .evidence import excerpt, git_window, result_size, verified_blob
from .exception_witness import initial_property_claim, literal_exception_claim, normalization_claim
from .extract import words
from .pairing import dotted
from .repository import valid_scope
from .return_witness import requested_return
from .test_source_scenarios import SMALL_COUNTS

_COUNTS = {**SMALL_COUNTS, **{str(value): value for value in range(1, 17)}}
_COUNT_PATTERN = "|".join(_COUNTS)


def catalog_exception_claim(question):
    reason = re.search(r"\s+for\s+(?:(?:the|an?)\s+)?invalid\s+([A-Za-z][A-Za-z0-9_ -]{0,78})[.?!]?\s*$",
                       question, re.I)
    literal = literal_exception_claim(question[:reason.start()] if reason else question)
    if literal is None or literal.cause is not None or literal.call.args or not literal.call.keywords:
        return None
    return literal, sorted(set(words(reason[1]))) if reason else []


def literal_keywords(call):
    return sorted((keyword.arg, ast.dump(keyword.value)) for keyword in call.keywords)


def counted_transition_claim(question):
    """Compile a counted event, configured threshold and final state."""
    match = re.fullmatch(
        r"\s*(?:show|give|provide|find)\s+(?:the\s+)?"
        r"(?:source(?:\s+code)?|code|implementation)(?:\s+(?:and|plus)\s+|/)test\s+evidence\s+that\s+"
        rf"(?P<count>{_COUNT_PATTERN})\s+(?P<event>[A-Za-z][A-Za-z0-9_]{{0,40}})\s+"
        r"(?P<verb>open(?:s)?|close(?:s)?|leave(?:s)?)\s+(?:a(?:n)?\s+|the\s+)?"
        r"(?P<subject>[A-Za-z][A-Za-z0-9_ -]{0,60}?)\s+"
        rf"configured\s+with\s+(?:a\s+)?threshold(?:\s+of)?\s+(?P<threshold>{_COUNT_PATTERN})[.?!]?\s*",
        question, re.I,
    )
    if not match:
        return None
    verb, subject = match["verb"].lower(), match["subject"].lower()
    if verb.startswith("leave"):
        subject, separator, outcome = subject.rpartition(" ")
        if not separator or not subject:
            return None
    else:
        outcome = "closed" if verb.startswith("close") else "open"
    return [_COUNTS[match["count"].lower()], sorted(set(words(match["event"]))),
            sorted(set(words(subject))), _COUNTS[match["threshold"].lower()], outcome]


def reset_transition_claim(question):
    match = re.fullmatch(
        r"\s*(?:show|give|provide|find)\s+(?:the\s+)?(?:source(?:\s+code)?|implementation|code)"
        r"\s+(?:and|plus)\s+(?:the\s+)?reset\s+test\s+(?:where|in\s+which)\s+"
        r"(?P<events>[A-Za-z0-9, _-]{1,120}?)\s+leave(?:s)?\s+(?:an?\s+|the\s+)?"
        rf"threshold[- ](?P<threshold>{_COUNT_PATTERN})\s+"
        r"(?P<subject>[A-Za-z][A-Za-z0-9_ -]{0,60}?)\s+(?P<state>[A-Za-z][A-Za-z0-9_-]{0,30})[.?!]?\s*",
        question, re.I,
    )
    if not match:
        return None
    sequence = []
    for group in re.split(r",\s*(?:then\s+)?|\s+then\s+", match["events"].lower()):
        event = re.fullmatch(rf"(?:(?P<count>{_COUNT_PATTERN})\s+)?(?P<name>[A-Za-z][A-Za-z0-9_]{{0,40}})", group.strip())
        if event is None:
            return None
        sequence.extend([sorted(set(words(event["name"])))] * _COUNTS[event["count"] or "one"])
    if not 2 <= len(sequence) <= 16:
        return None
    return [sequence, sorted(set(words(match["subject"]))), _COUNTS[match["threshold"].lower()],
            match["state"].lower()]


def cycle_transition_claim(question):
    match = re.fullmatch(
        r"\s*(?:show|give|provide|find)\s+(?:the\s+)?(?:source(?:\s+code)?|implementation|code)"
        r"(?:\s+(?:and|plus)\s+|/)test\s+evidence\s+that\s+"
        r"(?:an?\s+|the\s+)?(?P<event>failed|successful)\s+"
        r"(?P<state>[A-Za-z][A-Za-z0-9_-]{0,30})\s+trial\s+"
        r"(?:immediately\s+)?(?P<return>reopens?|recloses?)\s+(?:an?\s+|the\s+)?"
        r"(?P<subject>[A-Za-z][A-Za-z0-9_ -]{0,60})[.?!]?\s*",
        question, re.I,
    )
    if not match:
        return None
    event = "failure" if match["event"].lower() == "failed" else "success"
    outcome = "open" if match["return"].lower().startswith("reopen") else "closed"
    return [event, match["state"].lower().replace("-", "_"), outcome, sorted(set(words(match["subject"])))]


def invocation_claim(question):
    recovery = re.fullmatch(
        r"\s*(?:show|give|provide|find)\s+(?:the\s+)?(?:source|implementation|code)"
        r"\s+(?:and|plus)\s+(?:a\s+|the\s+)?test\s+(?:proving|showing|demonstrating)\s+(?:the\s+)?"
        rf"(?P<limit>{_COUNT_PATTERN})[- ]attempt\s+synchronous\s+(?P<topic>[A-Za-z][A-Za-z0-9_]*)\s+fixture"
        r"\s+returns\s+`?(?P<value>[A-Za-z][A-Za-z0-9_]*)`?\s+after\s+"
        rf"(?P<count>{_COUNT_PATTERN})\s+(?P<error>[A-Za-z]+Error)(?:s)?[.?!]?\s*",
        question, re.I,
    )
    if recovery:
        return ["recover", _COUNTS[recovery["limit"].lower()], sorted(set(words(recovery["topic"]))),
                recovery["value"], _COUNTS[recovery["count"].lower()], recovery["error"]]
    notification = re.fullmatch(
        r"\s*(?:which|what)\s+(?:source|implementation|code)\s+and\s+test\s+"
        r"(?:establish|show|demonstrate)\s+that\s+`?(?P<callback>[A-Za-z_]\w*)`?\s+"
        r"sees\s+attempts\s+\[(?P<attempts>[1-9][0-9]?(?:\s*,\s*[1-9][0-9]?){0,15})\]\s+"
        rf"for\s+an?\s+always-failing\s+(?P<limit>{_COUNT_PATTERN})[- ]attempt\s+call[.?!]?\s*",
        question, re.I,
    )
    if notification:
        return ["notification", notification["callback"],
                [int(value) for value in notification["attempts"].split(",")],
                _COUNTS[notification["limit"].lower()]]
    exhaustion = re.fullmatch(
        r"\s*(?:give|show|find|provide)\s+(?:the\s+)?(?:complete\s+)?"
        r"(?:(?:local\s+)?evidence\s+(?:for|that)|source and (?:the )?test (?:for|showing))\s+"
        r"`?(?P<terminal>[A-Za-z_]\w*)`?\s+preserv(?:es|ing)\s+"
        rf"(?P<attempts>{_COUNT_PATTERN})\s+exhausted\s+attempts\s+and\s+the\s+original\s+"
        r"`?(?P<input>[A-Za-z_]\w*)`?[.?!]?\s*", question, re.I,
    )
    if exhaustion:
        return ["exhausted", exhaustion["terminal"], _COUNTS[exhaustion["attempts"].lower()], exhaustion["input"]]
    allowlist = re.fullmatch(
        r"\s*(?:give|show|find|provide)\s+(?:the\s+)?(?:source|implementation|code)\s+"
        r"(?:(?:and|plus)\s+(?:a\s+|the\s+)?(?:unit\s+)?(?:test|evidence))\s+that\s+"
        r"(?:an?\s+)?`?(?P<input>[A-Za-z_]\w*)`?\s+is\s+not\s+retried\s+when\s+"
        r"`?(?P<policy>retry_exceptions)`?\s+(?:is only|contains only)\s+"
        r"`?(?P<allowed>[A-Za-z_]\w*)`?[.?!]?\s*", question, re.I,
    )
    if allowlist:
        return ["policy_stop", allowlist["policy"], allowlist["input"], [allowlist["allowed"]], 1, None]
    give_up = re.fullmatch(
        r"\s*(?:give|show|find|provide)\s+(?:the\s+)?(?:source|implementation|code)\s+"
        r"(?:and|plus)\s+(?:a\s+|the\s+)?(?:unit\s+)?(?:evidence|test)\s+(?:for|showing)\s+"
        r"`?(?P<policy>give_up_exceptions)`?\s+stopping\s+(?:the\s+)?`?(?P<input>[A-Za-z_]\w*)`?\s+"
        rf"fixture\s+after\s+(?P<count>{_COUNT_PATTERN})\s+calls?\s+despite\s+"
        rf"`?max_attempts\s*=\s*(?P<limit>{_COUNT_PATTERN})`?[.?!]?\s*", question, re.I,
    )
    if give_up:
        return ["policy_stop", give_up["policy"], give_up["input"], [give_up["input"]],
                _COUNTS[give_up["count"].lower()], _COUNTS[give_up["limit"].lower()]]
    return None


def method_exception_claim(question):
    """Compile repeated-operation and missing-member diagnostic claims."""
    prefix = (
        r"\s*(?:show|give|provide|find)\s+(?:the\s+)?(?:source|implementation|code)"
        r"\s+(?:and|plus)\s+(?:a\s+|the\s+)?(?:unit\s+)?(?:test(?: evidence)?|evidence)"
        r"\s+(?:that|showing|demonstrating)\s+"
    )
    subject = r"(?P<subject>[A-Za-z][A-Za-z0-9_ -]{0,70}?)"
    repeated = re.fullmatch(
        prefix + r"(?P<operation>[A-Za-z]+ing)\s+the\s+same\s+" + subject
        + r"\s+twice\s+raises\s+`?(?P<error>[A-Za-z_]\w*Error)`?[.?!]?\s*", question, re.I,
    )
    if repeated:
        return ["duplicate", sorted(set(words(repeated["subject"]))), sorted(set(words(repeated["operation"]))),
                repeated["error"]]
    missing = re.fullmatch(
        prefix + r"(?:an?\s+|the\s+)?unknown\s+" + subject + r"\s+error\s+lists?\s+available\s+"
        + r"(?P<item>[A-Za-z][A-Za-z0-9_-]*)\s+(?:`(?P<literal>[A-Za-z0-9_][A-Za-z0-9_.-]*)`"
        + r"|(?P<key>[A-Za-z0-9_](?:[A-Za-z0-9_.-]*[A-Za-z0-9_-])?))[.?!]?\s*",
        question, re.I,
    )
    if missing:
        return ["missing", sorted(set(words(missing["subject"]))), sorted(set(words(missing["item"]))),
                missing["literal"] or missing["key"]]
    return None


def value_result_claim(question):
    evidence = (
        r"\s*(?:find|show|give|provide)\s+(?:the\s+)?"
        r"(?:implementation|source(?: code)?|code)\s+(?:and|plus)\s+(?:the\s+)?"
        r"(?:regression |unit |test )?(?:evidence|test)\s+(?:for|that)\s+"
    )
    number = r"[0-9]{1,6}(?:\.[0-9]{1,6})?"
    sequence = re.fullmatch(
        evidence + rf"delays\s*\[(?P<values>{number}(?:\s*,\s*{number}){{0,15}})\]\s+"
        + rf"with\s+base\s*=\s*(?P<base>{number})\s*,\s*max\s*=\s*(?P<max>{number})"
        + r"\s+and\s+no\s+jitter[.?!]?\s*", question, re.I,
    )
    if sequence:
        return ["sequence", [float(item) for item in sequence["values"].split(",")],
                float(sequence["base"]), float(sequence["max"]), 0.0]
    identity = re.fullmatch(
        evidence + r"`?(?P<owner>[A-Z][A-Za-z0-9_]*)`?\s+identity\s+is stable for identical content"
        r"\s+and changes when (?:the )?`?(?P<field>[A-Za-z_]\w*)`? changes in the given fixture[.?!]?\s*",
        question, re.I,
    )
    return ["identity", identity["owner"], identity["field"]] if identity else None


def collection_exception_claim(question):
    """Compile a paired request for duplicate and dangling collection keys."""
    match = re.fullmatch(
        r"\s*(?:show|find|give|provide)\s+(?:the\s+)?(?:source(?: code)?|code|implementation)"
        r"\s+(?:and|plus)\s+(?:the\s+)?(?:unit\s+)?tests?\s+(?:for|showing)\s+"
        r"reject(?:ing|ion of)\s+duplicate\s+(?P<origin>[A-Za-z][A-Za-z0-9_ -]{0,49}?)"
        r"\s+(?P<key>IDs?|identifiers?|keys?)\s+and\s+(?P<refs>[A-Za-z][A-Za-z0-9_ -]{0,49}?)"
        r"\s+referencing\s+unknown\s+(?P<target>[A-Za-z][A-Za-z0-9_ -]{0,49}?)[.?!]?\s*",
        question, re.I,
    )
    if match is None:
        return None
    origin, refs, target = [sorted(set(words(match[name]))) for name in ("origin","refs","target")]
    key = match["key"].lower().removesuffix("s")
    return [origin, key, refs] if origin == target else None


def guarded_transition_claim(question):
    """Compile an ordinal refusal in a named state at a concrete limit."""
    ordinals = {
        "second": 2, "third": 3, "fourth": 4, "fifth": 5,
        "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
    }
    match = re.fullmatch(
        r"\s*(?:show|give|find|provide)\s+(?:the\s+)?(?:source(?: code)?|implementation|code)"
        r"\s+(?:and|plus)\s+(?:the\s+)?(?:regression\s+)?(?:test|test evidence)\s+(?:for|showing)\s+"
        r"(?:refusing|rejecting)\s+(?:an?\s+|the\s+)?"
        r"(?P<ordinal>" + "|".join(ordinals) + r")\s+"
        r"(?P<state>[A-Za-z][A-Za-z0-9_-]{0,31})\s+trial\s+when\s+"
        r"`?(?P<param>[A-Za-z_]\w*)\s*=\s*(?P<limit>[1-8])`?[.?!]?\s*",
        question, re.I,
    )
    if not match:
        return None
    state = match["state"].lower().replace("-","_")
    return [state,match["param"],int(match["limit"]),ordinals[match["ordinal"].lower()]]


def claim_key(question):
    if claim := normalization_claim(question):
        return ["field_normalization", *claim]
    if claim := initial_property_claim(question):
        subject, expected = claim
        return ["initial_property", sorted(subject), expected]
    if parsed := catalog_exception_claim(question):
        claim, reason = parsed
        return [
            "constructor_exception", dotted(claim.call.func),
            [list(pair) for pair in literal_keywords(claim.call)], claim.exception, claim.message, reason,
        ]
    if transition := counted_transition_claim(question):
        return ["counted_transition", *transition]
    if transition := reset_transition_claim(question):
        return ["reset_transition", *transition]
    if transition := cycle_transition_claim(question):
        return ["cycle_transition", *transition]
    if refused := guarded_transition_claim(question):
        return ["guarded_transition", *refused]
    if collection := collection_exception_claim(question):
        return ["collection_exception", *collection]
    if value := value_result_claim(question):
        return ["value_result", *value]
    if method_exception := method_exception_claim(question):
        return ["method_exception", *method_exception]
    if invocation := invocation_claim(question):
        return ["function_invocation", *invocation]
    if returned := requested_return(question):
        return ["decorated_return", *returned]
    return None


def read_bounded(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Diagnostic catalog input exceeds its byte limit")
    return data


def verify_signature(payload, signature, key):
    if len(signature) != 64:
        raise ValueError("Invalid Ed25519 signature size")
    with TemporaryDirectory() as directory:
        paths = [Path(directory) / name for name in ("receipt", "signature", "public-key")]
        for path, data in zip(paths, (payload, signature, key), strict=True):
            path.write_bytes(data)
        result = subprocess.run(
            ["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(paths[2]), "-rawin",
             "-in", str(paths[0]), "-sigfile", str(paths[1])],
            capture_output=True, timeout=5,
        )
    if result.returncode != 0:
        raise ValueError("Receipt signature is invalid for the supplied authority")


# Callers reread the three bounded files on every request. Only successful
# verification of the exact bytes is reusable, including across distinct claims.
verify_serving_signature = lru_cache(maxsize=4)(verify_signature)


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def catalog_record_sha256(record):
    return sha256(canonical_json(record).encode()).hexdigest()


def matching_claim_records(records, claim):
    key = canonical_json(claim)
    return [record for record in records if record["claim"] == claim and canonical_json(record["claim"]) == key]


@lru_cache(maxsize=8)
def public_key_der(key):
    der = subprocess.run(
        ["openssl", "pkey", "-pubin", "-outform", "DER"], input=key,
        capture_output=True, check=True, timeout=5,
    ).stdout
    # RFC 8410 SubjectPublicKeyInfo for an Ed25519 key.
    if len(der) != 44 or not der.startswith(bytes.fromhex("302a300506032b6570032100")):
        raise ValueError("Review requires an Ed25519 public key")
    return der


def sha256_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def reviewed_record(review, catalog_payload, issuer_key, record, diagnostic):
    """Require a distinct, operator-pinned key to review this exact record."""
    try:
        reviewer_key = read_bounded(review.public_key, 4096)
        if sha256(reviewer_key).hexdigest() != review.public_key_sha256:
            return None
        if public_key_der(reviewer_key) == public_key_der(issuer_key):
            return None
        payload = read_bounded(review.path, 256 * 1024)
        verify_serving_signature(payload, read_bounded(review.path.with_suffix(".sig"), 64), reviewer_key)
        approval = json.loads(payload)
        if (not isinstance(approval, dict)
                or set(approval) != {"schema", "purpose", "catalog_sha256", "approved_records"}
                or type(approval["schema"]) is not int or approval["schema"] != 1
                or approval["purpose"] != "nexa_executed_behavior_proof"
                or approval["catalog_sha256"] != sha256(catalog_payload).hexdigest()):
            return None
        approved = approval["approved_records"]
        if (not isinstance(approved, list) or not 1 <= len(approved) <= 256
                or not all(sha256_id(value) for value in approved) or len(set(approved)) != len(approved)
                or catalog_record_sha256(record) not in approved or not sha256_id(record["receipt_sha256"])):
            return None
        test = [item for item in diagnostic["excerpts"] if item["role"] == "test"]
        implementations = {item["path"] for item in diagnostic["excerpts"] if item["role"] == "implementation"}
        if len(test) != 1 or len(implementations) != 1:
            return None
        test_excerpt, = test
        target_path, = implementations
        return dict(
            kind="reviewed_runtime_observation", claim=record["claim"],
            test_path=test_excerpt["path"], assertion_line=test_excerpt["anchor_line"],
            target_path=target_path, receipt_sha256=record["receipt_sha256"],
            review_sha256=sha256(payload).hexdigest(),
        )
    except (AttributeError, KeyError, OSError, RecursionError, TypeError, ValueError, subprocess.SubprocessError):
        return None


def diagnostic_evidence(revision, question, scope, max_bytes):
    """Return signed diagnostic evidence only after validating every Git input."""
    catalog = revision.config.diagnostic_catalog
    if catalog is None or (claim := claim_key(question)) is None:
        return None
    try:
        key = read_bounded(catalog.public_key, 4096)
        if sha256(key).hexdigest() != catalog.public_key_sha256:
            return None
        payload = read_bounded(catalog.path, 1024 * 1024)
        signature = read_bounded(catalog.path.with_suffix(".sig"), 64)
        verify_serving_signature(payload, signature, key)
        bundle = json.loads(payload)
        if (bundle["schema"] != 1 or bundle["repo"] != revision.repo
                or bundle["root"] != str(revision.root) or bundle["sha"] != revision.sha):
            return None
        matches = matching_claim_records(bundle["records"], claim)
        if len(matches) != 1:
            return None
        record = matches[0]
        dependencies = record["dependencies"]
        spans = record["spans"]
        test_path, separator, _ = record["test_node"].partition("::")
        if not separator or not isinstance(spans, list) or not 3 <= len(spans) <= 8:
            return None
        if not isinstance(dependencies, dict) or not 1 <= len(dependencies) <= 48:
            return None
        if any(not valid_scope(path) or scope and not path.startswith(scope + "/")
               for path in dependencies):
            return None
        paths = dict(revision.tree_entries(revision.sha, *sorted(dependencies), exact=True))
        if paths.keys() != dependencies.keys() or any(
            entry is None or entry.oid != dependencies[path] for path, entry in paths.items()
        ):
            return None
        if sum(entry.size for entry in paths.values()) > 8 * 1024 * 1024:
            return None
        with revision.reader() as read:
            source = {path: verified_blob(read, entry) for path, entry in paths.items()}
        passages = []
        for anchor in spans:
            path, role, first, last, line = anchor
            if role not in {"test", "implementation", "test_import", "source_import"}:
                return None
            if role in {"test", "test_import"} and path != test_path:
                return None
            lo, lines = git_window(source[path], {"required_span": (first, last)}, line)
            passages.append(excerpt({"path": path, "blob": paths[path].oid}, role, line, lo, lines))
        if not {"test", "implementation", "test_import"} <= {item["role"] for item in passages}:
            return None
        result = dict(
            status="diagnostic_evidence", repo=revision.repo, sha=revision.sha, scope=scope,
            diagnostic_receipt_verified=True, release_qualified=False,
            observation_kind=claim[0], receipt_sha256=record["receipt_sha256"],
            verified_test_nodes=[record["test_node"]], excerpts=passages, link=None,
        )
        review = revision.config.proof_review
        if review and (proof := reviewed_record(review, payload, key, record, result)):
            verified = dict(
                result, status="supported_relationship", behavior_proof=proof,
                test_relationship_verified=True, runtime_verified=True,
                reason="The reviewed, isolated test run verified this exact behavior on the committed revision.",
            )
            if result_size(verified) <= max_bytes:
                return verified
        return result if result_size(result) <= max_bytes else None
    except (AttributeError, KeyError, OSError, RecursionError, TypeError, ValueError, subprocess.SubprocessError):
        return None
