"""Synthetic sealed replies only. No private study or server."""

from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.audit.view_replay import _task, check_control_display, replay
from benchmarks.inputs import digest
from benchmarks.store import save
from experimental.decision_view import DecisionView


def reply(rows, name="git_read", **page):
    text = json.dumps({"items": rows, **page}, ensure_ascii=False)
    req = dict(returned_bytes=len(text.encode()), ok=True)
    return dict(name=name, result=text, rows=rows, request=req)


class ControlDisplayTests(unittest.TestCase):
    def test_equal_length_substitution_fails(self):
        rows = [["a.py", 1, 1, "pass"]]
        item = dict(
            event=dict(arm="git", repo="demo", sha="a" * 40), events=[reply(rows)]
        )
        check_control_display(item)
        rows[0][-1] = "else"
        with self.assertRaisesRegex(ValueError, "Different rows"):
            check_control_display(item)

    def test_stable_inspection_bound_to_prior_offer(self):
        pin = dict(repo="demo", sha="a" * 40, scope="")
        offer = dict(path="a.py", request=dict(ref="r"))
        seed = reply([], "start_source", session="s", suggestions=[offer], **pin)
        inspect = reply([[0, 2, 2, "pass", "utf-8"]], "inspect", session="s", **pin)
        inspect.update(args=dict(ref="r"), rows=[["a.py", 2, 2, "pass"]])
        item = dict(event=dict(arm="stable", **pin), events=[seed, inspect])
        check_control_display(item)
        inspect["rows"][0][0] = "b.py"
        with self.assertRaisesRegex(ValueError, "Wrong offer path"):
            check_control_display(item)
        inspect["args"]["ref"] = "unseen"
        with self.assertRaisesRegex(ValueError, "Unknown offer"):
            check_control_display(item)


def record(calls, raw=""):
    event = dict(
        id="q",
        arm="managed",
        repo="demo",
        sha="a" * 40,
        requests=[c["request"] for c in calls],
        limits=dict(budget_bytes=16384),
        answer_sha256=sha256(raw.encode()).hexdigest(),
    )
    return dict(
        event=event,
        events=calls,
        raw_answer=raw,
        raw_group_inspect_bytes=[
            len(c["trace"]["wire"].encode())
            for c in calls
            if c.get("name") == "inspect" and "wire" in c.get("trace", {})
        ],
    )


def labeled():
    """Handwritten display, unrelated to the candidate renderer."""
    pin = dict(repo="demo", sha="a" * 40, scope="")
    seed = [["a.py", 5, 6, "β\n    return"]]
    first = dict(
        **pin,
        session="s",
        items=seed,
        deferred=[["b.py", 7, 7, "run", "r1"]],
        suggestions=[
            dict(path="c.py", match="other", request=dict(ref="r2", start=3, end=3))
        ],
    )
    shown = dict(
        **pin,
        at=[0, ["A5-6"]],
        inspect=[["@1", "b.py", 7, 7, "run"], ["@2", "c.py", 3, 3, "other"]],
    )
    selection = dict(
        session="s",
        compact=True,
        refs=[dict(ref="r2", start=3, end=3), dict(ref="r1", start=7, end=7)],
    )
    inspection = dict(
        **pin,
        session="s",
        operation="inspect",
        items=[[1, 7, 7, "effect", "utf-8"]],
        omitted_indices=[0],
        omitted=["r2"],
    )
    shown_inspection = dict(
        operation="inspect", omitted_indices=[0], unread=["@2"], at=[1, ["B7-7"]]
    )
    calls = [
        dict(
            name="start_source",
            args={},
            rows=seed,
            trace=dict(wire=json.dumps(first)),
            result=json.dumps(shown, separators=(",", ":"))
            + '\nA "a.py"\nA5|β\nA6>\treturn',
        ),
        dict(
            name="inspect",
            args=dict(labels=["@2", "@1"]),
            rows=[["b.py", 7, 7, "effect"]],
            trace=dict(inspection=selection, wire=json.dumps(inspection)),
            result=json.dumps(shown_inspection, separators=(",", ":"))
            + '\nB "b.py"\nB7|effect',
        ),
    ]
    for call in calls:
        call["request"] = dict(ok=True, returned_bytes=len(call["result"].encode()))
    return calls


class ReplayTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cell = self.root / "attempts/001.gz"
        self.cell.parent.mkdir()
        self.schedule = self.root / "schedule.json"
        self.schedule.write_text('[["q","git"],["q","managed"]]')

    def seal(self, calls, raw=""):
        save(self.cell, record(calls, raw))
        # Deliberately do not create the git attempt, grades or answer keys.
        files = {
            "attempts/001.gz": digest(self.cell),
            "schedule.json": digest(self.schedule),
            "keys.json": "unavailable",
        }
        manifest = self.root / "decision-seal.json"
        manifest.write_text(json.dumps(dict(sha256=files)))
        return digest(manifest)

    def test_overlap_inspection_errors_and_unavailable_citations(self):
        rows = [["a.py", 1, 2, "β\n     two"]]
        inspect = reply(
            [["a.py", 2, 2, "     two"]],
            "inspect",
            items=[[0, 2, 2, "     two", "utf-8"]],
        )
        error = dict(request=dict(ok=False, returned_bytes=3), result="bad", rows=[])
        calls = [reply(rows), inspect, error, reply([["a.py", 4, 4, "\tfour"]])]
        citations = [["a.py", 1, 2], ["a.py", 2, 4], ["absent", 1, 1], None]
        r = replay(
            self.root,
            self.seal(calls, json.dumps(dict(citations=citations))),
            compare_display=True,
            same_invocation=True,
        )
        self.assertNotIn("display_comparison", r)
        self.assertEqual(
            (r["calls"], r["rendered_calls"], r["failed_bytes"]), (4, 3, 3)
        )
        self.assertEqual(
            (r["delivered_lines"], r["unique_lines"], r["retained_lines"]), (4, 3, 3)
        )
        self.assertEqual((r["citation_hits"], r["invalid_citations"]), (1, 3))
        self.assertEqual(
            r["original_bytes"], sum(len(c["result"].encode()) for c in calls)
        )
        self.assertEqual(r["delta_bytes"], r["view_bytes"] - r["original_bytes"])
        self.assertEqual(r["wire_bytes"], r["original_bytes"] - r["failed_bytes"])

    def test_claims_preserve_open_proof_and_record_invalid_submissions(self):
        raw = json.dumps(
            dict(
                claims=[
                    dict(fact="First", proof=["A5", "B7"]),
                    dict(fact="Second", proof=["A5-6"]),
                ],
                gaps=[],
            )
        )
        good = _task(record(labeled(), raw), "q", [])
        self.assertEqual(good["citations"], 2)
        self.assertEqual(good["citation_hits"], 2)
        bad = _task(record(labeled(), raw.replace("B7", "C3")), "q", [])
        self.assertEqual(bad["invalid_answers"], 1)

    def test_labeled_measurement_and_candidate_change(self):
        calls = labeled()
        calls.append(
            dict(
                name="review_claim",
                trace={},
                rows=[],
                result="{}",
                request=dict(ok=True, returned_bytes=2),
            )
        )
        calls.append(
            dict(
                name="git_read",
                trace=dict(wire='{"items":[]}'),
                rows=[],
                result="bad",
                request=dict(ok=False, returned_bytes=3),
            )
        )
        raw = '```json\n{"answer":"ok","citations":["A5-6","B7","A6-8","C3",null]}\n```'
        seal = self.seal(calls, raw)
        r = replay(self.root, seal, compare_display=True, same_invocation=True)
        signal = r["display_comparison"]["001"]
        self.assertFalse(signal["identical_display"])
        self.assertTrue(
            {"error", "unhandled_call", "missing_wire"}.issubset(signal["reasons"])
        )
        self.assertEqual(
            (r["labeled_tasks"], r["wire_calls"], r["rendered_calls"]), (1, 3, 2)
        )
        self.assertEqual(
            r["wire_bytes"],
            sum(len(c["trace"].get("wire", "").encode()) for c in calls),
        )
        self.assertEqual((r["citation_hits"], r["invalid_citations"]), (2, 3))
        self.assertEqual(
            (r["review_calls"], r["failed_bytes"], r["retained_lines"]), (1, 3, 3)
        )

        class Alternative(DecisionView):
            def deliver(self, page):
                return " " + super().deliver(page)

        other = replay(self.root, seal, view_factory=Alternative)
        self.assertEqual(other["view_bytes"], r["view_bytes"] + 2)
        self.assertEqual(other["original_bytes"], r["original_bytes"])

    def test_comparison_requires_identical_metadata_and_invocation(self):
        seal = self.seal(labeled())
        unknown = replay(self.root, seal, compare_display=True)["display_comparison"][
            "001"
        ]
        self.assertFalse(unknown["identical_display"])
        self.assertIn("invocation_unconfirmed", unknown["reasons"])
        kwargs = dict(compare_display=True, same_invocation=True)
        same = replay(self.root, seal, **kwargs)["display_comparison"]["001"]
        self.assertTrue(same["identical_display"])
        self.assertEqual(same["equal_pages"], 2)

        class DifferentMetadata(DecisionView):
            def deliver(self, page):
                return super().deliver(page).replace('"run"', '"RUN"')

        r = replay(self.root, seal, view_factory=DifferentMetadata, **kwargs)
        self.assertEqual(r["delta_bytes"], 0)
        changed = r["display_comparison"]["001"]
        self.assertFalse(changed["identical_display"])
        self.assertEqual((changed["equal_pages"], changed["changed_pages"]), (1, 1))

    def test_no_calls_are_unresolved(self):
        r = replay(self.root, self.seal([]), compare_display=True, same_invocation=True)
        case = r["display_comparison"]["001"]
        self.assertFalse(case["identical_display"])
        self.assertEqual(case["reasons"], ["no_calls"])

    def test_missing_page_prevents_complete_measurement(self):
        calls = labeled()
        calls[1]["trace"].pop("wire")
        seal = self.seal(calls)
        r = replay(self.root, seal, compare_display=True, same_invocation=True)
        case = r["display_comparison"]["001"]
        self.assertFalse(case["identical_display"])
        self.assertIn("missing_wire", case["reasons"])
        self.assertTrue(r["incomplete"])
        self.assertNotIn("view_bytes", r)
        with self.assertRaisesRegex(ValueError, "missing source wire"):
            replay(self.root, seal)

    def test_labeled_source_must_match_the_wire(self):
        for before, after in [
            ("β", "λ"),
            ("A6>", "A7>"),
            ('A "a.py"', 'A "x.py"'),
            ('"@1"', '"@2"'),
            ('"at":[0', '"at":[9'),
            ("\nA5|β", ""),
        ]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                calls = labeled()
                first = calls[0]
                first["result"] = first["result"].replace(before, after)
                first["request"]["returned_bytes"] = len(first["result"].encode())
                _task(record(calls), "q", [])

    def test_labeled_stale_or_rebound_inspection(self):
        for damage in (
            lambda c: c["trace"].pop("wire"),
            lambda c: c["trace"]["inspection"].update(session="old"),
            lambda c: c["args"]["labels"].reverse(),
            lambda c: c["rows"][0].__setitem__(0, "c.py"),
            lambda c: c["trace"].update(
                wire=c["trace"]["wire"].replace("[1, 7", "[2, 7")
            ),
        ):
            with self.subTest(damage=damage), self.assertRaises(ValueError):
                calls = labeled()
                damage(calls[1])
                _task(record(calls), "q", [])

    def test_git_rows_do_not_advance_the_mcp_index(self):
        calls = labeled()
        rows = [["a.py", 5, 5, "β"]]
        for name, args, page, metadata in (
            ("git_read", {}, {}, {}),
            ("investigate", {"at": 0}, {"session": "s"}, {"at": [2, ["A5-5"]]}),
        ):
            shown = json.dumps(dict(already_opened=True, **metadata))
            calls.append(
                dict(
                    name=name,
                    args=args,
                    rows=rows,
                    trace=dict(wire=json.dumps(dict(items=rows, **page))),
                    request=dict(ok=True, returned_bytes=len(shown.encode())),
                    result=shown,
                )
            )
        self.assertEqual(_task(record(calls), "q", [])["unique_lines"], 3)
        calls[-1]["args"]["at"] = 2
        with self.assertRaisesRegex(ValueError, "Stale MCP index"):
            _task(record(calls), "q", [])

    def test_candidate_cannot_rebind_answer_labels(self):
        class Misbound(DecisionView):
            def citations(self, labels):
                return [["a.py", 5, 5]]

        item = record(labeled(), '{"answer":"ok","citations":["B7"]}')
        with self.assertRaisesRegex(ValueError, "citation binding"):
            _task(item, "q", [], Misbound)

    def test_cost_includes_metadata_and_utf8_even_over_budget(self):
        rows = [["a.py", 1, 1, "β" * 8192]]
        r = replay(self.root, self.seal([reply(rows)]))
        self.assertGreater(r["view_bytes"], 16384)
        self.assertEqual((r["view_over_16k"], r["empty_answers"]), (1, 1))

    def test_mismatched_pin_before_normalization(self):
        seal = self.seal([reply([], scope="other")])
        with self.assertRaisesRegex(ValueError, "page pin"):
            replay(self.root, seal)

    def test_normalized_inspection_cannot_replace_returned_text(self):
        call = reply(
            [["a.py", 1, 1, "other"]], "inspect", items=[[0, 1, 1, "original", "utf-8"]]
        )
        with self.assertRaisesRegex(ValueError, "Different inspection"):
            replay(self.root, self.seal([call]))

    def test_corrupt_display_even_with_intact_client_state(self):
        seal = self.seal([reply([["a.py", 1, 1, "original"]])])
        deliver = DecisionView.deliver

        def corrupt(view, page):
            return deliver(view, page).replace("original", "changed")

        with patch.object(DecisionView, "deliver", corrupt):
            with self.assertRaisesRegex(ValueError, "coverage changed"):
                replay(self.root, seal)

    def test_stale_seal_and_modified_attempt(self):
        seal = self.seal([reply([])])
        with self.assertRaisesRegex(ValueError, "decision-seal"):
            replay(self.root, "0" * 64)
        self.cell.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "001.gz"):
            replay(self.root, seal)

    def test_post_replay_guard(self):
        seal = self.seal([reply([])])

        def change(page):
            self.schedule.write_text("[]")
            return "{}"

        with patch.object(DecisionView, "deliver", side_effect=change):
            with self.assertRaisesRegex(ValueError, "schedule.json"):
                replay(self.root, seal)
