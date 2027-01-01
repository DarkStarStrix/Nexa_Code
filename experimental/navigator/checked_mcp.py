"""Local MCP adapter. Never trust a caller-supplied file, revision or excerpt."""

import json
import secrets
from nexa_code.index import identity
from experimental.navigator.server import SESSION

TOOL = dict(
    name="check_decision",
    description=(
        "After discover read=seed or inspect, pass session alone for visible file labels. "
        "Then submit session, packet and draft. Checks citations and certain contradictions, "
        "not semantic truth. No new source reads. Report unresolved outcomes."
    ),
    inputSchema=dict(
        type="object",
        additionalProperties=False,
        required=["session"],
        properties=dict(
            session=SESSION,
            packet=dict(
                type="string", description="Exact packet from this session's label map."
            ),
            draft=dict(
                type="string",
                maxLength=8192,
                description='JSON string {"outcomes":{"name":[["A3"],["A3-A5"],"One sentence."],"missing":null}}. First list limits, second list public proof.',
            ),
            correction=dict(
                type="string",
                maxLength=8192,
                description="Optional JSON string replacing only gaps in the same draft. Follow the returned repair instructions.",
            ),
        ),
    ),
    annotations=dict(readOnlyHint=True, openWorldHint=False, idempotentHint=False),
)


def remember(s, name, args, data):
    if name == "discover" and "session" not in args:
        s.decision_question = args["question"]
        s.opened_rows = []
    if not hasattr(s, "opened_rows"):
        return
    rows = []
    if name == "discover" and data.get("read"):
        rows.extend(data["items"])
    elif name == "inspect":
        for item in data["items"]:
            if isinstance(item, dict):
                rows.append(
                    [item["path"], item["start_line"], item["end_line"], item["text"]]
                )
            else:
                i, a, b, text, _ = item
                ref = args["refs"][i]
                key = ref["ref"] if isinstance(ref, dict) else ref
                rows.append([s.locations[key].path, a, b, text])
        for item in data.get("expansion", {}).get("items", []):
            rows.append([item["path"], item["start"], item["end"], item["text"]])
    if rows:
        s.opened_rows.extend(rows)
        s.decision_packet = None


def _include_required(raw, required):
    """Put omissions through the same validation and repair as explicit gaps."""
    from experimental.checked_decision import _named
    from experimental.decision_answer import _fields

    rows = _named(json.loads(raw, object_pairs_hook=_fields))
    if rows is None:
        raise ValueError("Use named outcomes for a managed decision")
    omitted = [name for name in required if name not in rows]
    rows.update(dict.fromkeys(omitted))
    return json.dumps({"outcomes": rows}), omitted


def _managed_audit(audit, required, omitted):
    # The checker can disqualify specific claims, but never establish entailment.
    reasons = [] if required else ["no_required_outcomes"]
    missing = []
    for (name, slot), check in zip(audit["requirements"], audit["checks"], strict=True):
        if slot is not None:
            continue
        if check and check["issue"]:
            reason = "claim_rejected"
            step = "Recheck the claim against the cited lines. " + check["issue"]
        elif name in omitted and "rechecked" not in audit:
            reason = "omitted_outcome"
            step = "Add this outcome with its direct proof or leave an explicit gap."
        else:
            reason = "missing_evidence"
            step = "Inspect the source for this outcome and request fresh labels."
        missing.append(dict(outcome=name, reason=reason, next_step=step))
        if reason not in reasons:
            reasons.append(reason)
    audit.update(
        required_outcomes=list(required),
        citation_status="valid" if audit["links"] else "none",
        support_status="not_assessed",
        uncertainty_reasons=reasons,
        missing_facts=missing,
    )


def check(sessions, args):
    if not isinstance(args, dict) or not isinstance(args.get("session"), str):
        raise ValueError("Expected a discovery session")
    s = sessions.get(args["session"])
    if s is None:
        raise ValueError("Unknown or expired session")
    s.check_time()
    if identity(s.rev) != s.key:
        raise ValueError("Changed policy")
    s.catalog.validate(s.rev)
    if not getattr(s, "opened_rows", None):
        raise ValueError(
            "Use discover read=seed or inspect first. Previews cannot be cited."
        )
    pin = dict(repo=s.rev.repo, sha=s.rev.sha, scope=s.scope)
    required = getattr(s, "required_outcomes", None)
    if "citations" in args or "review_claim" in args:
        claim = args.get("review_claim", "")
        if (
            required is None
            or "citations" not in args
            or args.keys() - {"session", "citations", "review_claim"}
            or not isinstance(claim, str)
            or len(claim) > 4096
            or ("review_claim" in args and not claim.strip())
        ):
            raise ValueError(
                "Use an investigation session, citations and optional review_claim"
            )
        from .citation_ranges import plan_ranges

        result = plan_ranges(s, args["citations"])
        if claim:
            from .proof_edges import review_boundaries

            result["review"] = review_boundaries(s, result["citations"], claim)
        s.check_time()
        if identity(s.rev) != s.key:
            raise ValueError("Changed policy")
        s.catalog.validate(s.rev)
        return dict(**pin, **result)
    if set(args) == {"session"}:
        from experimental.decision_context import prepare
        from experimental.checked_decision import FORMAT

        if s.decision_packet is None:
            view = prepare(
                s.decision_question,
                s.opened_rows,
                root=s.rev.root,
                opened_only=True,
                # The internal label map can cover larger managed reads. Its
                # public coordinates still have to fit the remaining ledger.
                max_bytes=65536 if required is not None else 16384,
                **pin,
            ).checked_decision()
            s.decision_packet = secrets.token_hex(10), view
        packet, view = s.decision_packet
        # The source is already in the conversation. Return only its coordinates.
        labels = [
            [view.context.refs.files[path], path, a, b]
            for path, a, b, _ in json.loads(view.payload)["source"]
        ]
        plan = dict(
            **pin,
            packet=packet,
            question=s.decision_question,
            ranges=labels,
            draft_format=FORMAT,
        )
        if required is not None:
            plan["required_outcomes"] = list(required)
            if required:
                plan["draft_format"] += "\nUse each required_outcomes name verbatim."
        return plan
    if (
        set(args) - {"session", "packet", "draft", "correction"}
        or not s.decision_packet
        or args.get("packet") != s.decision_packet[0]
    ):
        raise ValueError("Request current labels with session alone before submitting")
    raw = args.get("draft")
    for text in (raw, args.get("correction", "")):
        if not isinstance(text, str) or len(text.encode()) > 8192:
            raise ValueError("Expected JSON text of at most 8192 bytes")
    view = s.decision_packet[1]
    try:
        omitted = []
        if required:
            raw, omitted = _include_required(raw, required)
        if "correction" in args:
            review = view.unresolved(raw)
            if review is None:
                raise ValueError("No gaps to correct")
            decision, audit = review.submit(args["correction"])
        else:
            decision, audit = view.submit(raw)
        if required is not None:
            _managed_audit(audit, required, omitted)
        result = dict(**pin, decision=decision, audit=audit)
        if audit["gaps"] and "correction" not in args:
            review = view.unresolved(raw)
            result["repair"] = review.prompt.removesuffix(view.payload).rstrip()
        return result
    except (KeyError, IndexError, RecursionError, AttributeError) as exc:
        raise ValueError("Invalid decision draft") from exc
