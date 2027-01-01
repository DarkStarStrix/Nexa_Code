"""Proof labels must preserve identity, gaps and every delivered byte."""

from copy import deepcopy
import json
import unittest
from unittest.mock import Mock

from experimental.decision_view import DecisionView, show_call_limit

PIN = dict(repo="demo", sha="a" * 40, scope="pkg")
PATH = "pkg/train.py"


def page(rows, **fields):
    return dict(PIN, session="first", items=rows, **fields)


class Display(unittest.TestCase):
    def setUp(self):
        self.view = DecisionView(**PIN)

    def test_recheck_is_triggered_by_invalid_or_incomplete_proof_only(self):
        self.view.deliver(page([[PATH, 8, 9, "if ok:\n    save()"]]))
        raw = json.dumps(
            dict(claims=[dict(fact="Saves when ready.", proof=["A8-9"])], gaps=[])
        )
        self.assertIsNone(self.view.recheck("When?", raw))
        invalid = raw.replace("A8-9", "A8-10")
        self.assertIsNone(self.view.recheck("When?", invalid, stopped=True))
        remaining = self.view.remaining
        retry = self.view.recheck("When?", invalid)
        self.assertLessEqual(len(retry.packet.encode()), 16384)
        self.assertIn("A8|if ok:", retry.packet)
        self.assertNotIn("Saves when ready.", retry.prompt)
        self.assertEqual(self.view.remaining, remaining)
        self.view.deliver(page([[PATH, 10, 10, "return"]]))
        with self.assertRaises(ValueError):
            retry.submit('{"needs":["effect"],"answers":[["Returns",["A10"]]]}')
        result, audit = retry.submit(
            '{"needs":["effect"],"answers":[["Saves when ready.",["A8-9"]]]}'
        )
        self.assertEqual(result, self.view.submit(raw)[0])
        self.assertEqual(audit["reason"], "invalid_draft")

    def test_review_reuses_compact_source_without_new_reads(self):
        view = DecisionView(**PIN, max_bytes=200)
        text = "\n".join([" " * 40 + "run()"] * 4)
        view.deliver(page([[PATH, 1, 4, text]]))
        retry = view.recheck("Does it run?", '{"claims":[],"gaps":["run"]}')
        self.assertLessEqual(len(retry.packet.encode()), 200)
        self.assertIn("A4>", retry.packet)
        self.assertNotIn("A5", retry.packet)

    def test_recheck_cannot_assume_a_guarded_package_is_the_runtime(self):
        raw = '{"claims":[],"gaps":["which implementation is imported"]}'
        for path in ("driver/reader.py", "src/driver/reader.py", "driver.py"):
            with self.subTest(path=path):
                view = DecisionView(repo="demo", sha=PIN["sha"])
                guard = "from driver.build import revision as api\nif api != 2:\n    raise ImportError()"
                view.deliver(
                    dict(
                        view.pin,
                        items=[
                            ["client/__init__.py", 5, 7, guard],
                            [path, 6, 7, "def load(path):\n    return path"],
                        ],
                    )
                )
                self.assertIsNone(view.recheck("Does the call fail?", raw))
                self.assertTrue(view.submit(raw)[0]["abstain"])

    def test_ordinary_initializer_does_not_disable_recheck(self):
        self.view.deliver(page([["pkg/__init__.py", 1, 1, "from .reader import load"]]))
        self.assertIsNotNone(
            self.view.recheck("Which import?", '{"claims":[],"gaps":["import"]}')
        )

    def test_recheck_preserves_unresolved_outcome_and_original_gap_in_audit(self):
        self.view.deliver(page([[PATH, 2, 2, "save()"]]))
        review = self.view.recheck(
            "Did this run?", '{"claims":[],"gaps":["runtime proof"]}'
        )
        self.assertNotIn("runtime proof", review.prompt)
        answer, audit = review.submit('{"needs":["execution"],"answers":[null]}')
        self.assertTrue(answer["abstain"])
        self.assertEqual(audit["gaps"], ["execution"])
        self.assertEqual(audit["prior_gaps"], ("runtime proof",))

    def test_recheck_cannot_bypass_the_per_fact_limit(self):
        self.view.deliver(page([[PATH, 1, 18, "call()\n" * 17 + "call()"]]))
        review = self.view.recheck("Results?", '{"claims":[],"gaps":["calls"]}')
        raw = json.dumps(
            dict(needs=["calls"], answers=[["Runs", [f"A{i}" for i in range(1, 18)]]])
        )
        with self.assertRaisesRegex(ValueError, "citation limits"):
            review.submit(raw)

    def test_outcomes_preserve_the_link_and_report_an_unresolved_boundary(self):
        self.view.deliver(page([[PATH, 8, 10, "if ok:\n    save()\n    return True"]]))
        body = dict(
            claims=[
                dict(fact="A valid input triggers a save.", proof=["A8-9"]),
                dict(fact="It then returns true.", proof=["A9-10"]),
            ],
            gaps=["whether the launcher permits this input"],
        )
        before = self.view.remaining
        answer, audit = self.view.submit(json.dumps(body))
        self.assertEqual(answer["citations"], [[PATH, 8, 10]])
        self.assertTrue(answer["abstain"])
        self.assertIn(body["gaps"][0], answer["answer"])
        self.assertEqual(audit["subranges"], [[0, 0, 8, 9], [1, 0, 9, 10]])
        self.assertEqual(self.view.remaining, before)
        body["gaps"] = []
        answer, audit = self.view.submit(json.dumps(body))
        self.assertFalse(answer["abstain"])
        self.assertEqual(len(audit["links"]), 2)
        self.assertEqual(answer["answer"], " ".join(x["fact"] for x in body["claims"]))

    def test_independent_claims_can_exceed_one_citation_request(self):
        rows = [[PATH, 2 * i, 2 * i, "work()"] for i in range(1, 23)]
        self.view.deliver(page(rows))
        refs = [f"A{row[1]}" for row in rows]
        claims = [
            dict(fact="Start.", proof=refs[:11]),
            dict(fact="Finish.", proof=refs[11:]),
        ]
        decision, audit = self.view.submit(json.dumps(dict(claims=claims, gaps=[])))
        self.assertEqual(decision["citations"], [r[:3] for r in rows])
        self.assertEqual(audit["links"][1][1][-1], (21, "A44"))
        with self.assertRaises(ValueError):
            self.view.citations(refs)
        claims[0]["proof"] = refs
        with self.assertRaises(ValueError):
            self.view.submit(json.dumps(dict(claims=claims, gaps=[])))

    def test_overlapping_facts_cannot_create_a_201_line_citation(self):
        self.view.deliver(page([[PATH, 1, 201, "\n".join(["work()"] * 201)]]))
        claims = [
            dict(fact="Start.", proof=["A1-101"]),
            dict(fact="Finish.", proof=["A101-200"]),
        ]
        decision, _ = self.view.submit(json.dumps(dict(claims=claims, gaps=[])))
        self.assertEqual(decision["citations"], [[PATH, 1, 200]])
        claims[1]["proof"] = ["A101-201"]
        with self.assertRaisesRegex(ValueError, "Merged citation"):
            self.view.submit(json.dumps(dict(claims=claims, gaps=[])))

    def test_outcomes_cannot_hide_unopened_or_blank_proof(self):
        self.view.deliver(page([[PATH, 2, 3, "save()\n"], [PATH, 5, 5, "return"]]))
        for raw in (None, b"{}", 7):
            with self.assertRaises(ValueError):
                self.view.submit(raw)
        for ref in ("A3", "A2-5", "B2", "A1", "A4"):
            row = dict(fact="The function saves.", proof=["A2-3", ref])
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                self.view.submit(json.dumps(dict(claims=[row], gaps=[])))
        answer, _ = self.view.submit('{"claims":[],"gaps":["the caller"]}')
        self.assertEqual(answer["citations"], [])
        self.assertTrue(answer["abstain"])

    def test_shared_allowance_counts_git_and_error_replies(self):
        for header in ("{}", '{"calls_left":6}', '{"error":"bad path"}'):
            text = header + "\nA7|λ = 1"
            expected = show_call_limit(text, calls_left=0, spare_bytes=50)
            meta, body = expected.split("\n")
            self.assertEqual(
                json.loads(meta), dict(json.loads(header), shared_calls_left=0)
            )
            self.assertEqual(body, "A7|λ = 1")
            extra = len(expected.encode()) - len(text.encode())
            self.assertEqual(
                show_call_limit(text, calls_left=0, spare_bytes=extra), expected
            )
            self.assertEqual(
                show_call_limit(text, calls_left=0, spare_bytes=extra - 1), text
            )
        self.assertEqual(
            show_call_limit('{"error"', calls_left=0, spare_bytes=0), '{"error"'
        )

    def test_ordinary_reads_stay_compact_and_mixed_ledgers_are_distinct(self):
        text = '{"calls_left":5}'
        self.assertEqual(show_call_limit(text, calls_left=5, spare_bytes=64), text)
        self.assertEqual(
            json.loads(show_call_limit(text, calls_left=3, spare_bytes=64)),
            dict(calls_left=5, shared_calls_left=3),
        )
        with self.assertRaises(ValueError):
            show_call_limit(text, calls_left=-1, spare_bytes=64)

    def test_show_the_decisive_last_line_and_preserve_literal_content(self):
        rows = [
            [PATH, 20, 24, "if ok:\n    emit(λ)\n        return prior\n\n\t# raw tab\r"]
        ]
        data = page(rows)
        result = self.view.deliver(data)
        self.assertIn(
            'A "pkg/train.py"\nA20|if ok:\nA21>\temit(λ)\nA22>\t\treturn prior\nA23|\nA24="\\t# raw tab\\r"',
            result,
        )
        self.assertEqual(self.view.citations(["A20-22"]), [[PATH, 20, 22]])
        self.assertEqual(self.view.citations(["A20-21"]), [[PATH, 20, 21]])
        self.assertEqual(self.view.lines[PATH, 22], "        return prior")
        self.assertEqual(self.view.remaining, 16384 - len(result.encode()))
        for invalid in (["A23"], ["A20-B22"], ["A25"], ["A21-19"], []):
            with self.assertRaises(ValueError):
                self.view.citations(invalid)
        self.assertEqual(
            DecisionView(**PIN, max_bytes=len(result.encode())).deliver(data), result
        )

    def test_overlapping_reads_do_not_change_at_or_bridge_unread_lines(self):
        self.view.deliver(page([[PATH, 20, 21, "line20\nline21"]]))
        out = self.view.deliver(dict(PIN, items=[[PATH, 21, 22, "line21\nline22"]]))
        self.assertNotIn("line21", out)
        self.assertIn("A22|line22", out)
        data = self.view.deliver(
            page([[PATH, 26, 26, "end"], [PATH, 20, 20, "line20"]])
        )
        self.assertEqual(
            json.loads(data.splitlines()[0])["at"], [1, ["A26-26", "A20-20"]]
        )
        with self.assertRaisesRegex(ValueError, "unread"):
            self.view.citations(["A20-26"])
        self.assertEqual(self.view.citations(["A20-22"]), [[PATH, 20, 22]])

    def test_rejection_does_not_publish_unseen_rows(self):
        self.view.deliver(page([[PATH, 1, 1, "first"]]))
        before = self.view.remaining
        for bad in (
            dict(sha="b" * 40),
            dict(repo="x"),
            dict(scope=""),
            dict(session="bad"),
            dict(items=[["out.py", 1, 1, "no"]]),
            dict(items=[[PATH, 1, 1, "other"]]),
            dict(items=[[PATH, 2, 2, "a" * 16384]]),
            dict(items=[[PATH, 2, 3, "short"]]),
            dict(deferred=[["pkgx/a.py", 1, 1, "", "x"]]),
        ):
            view = deepcopy(self.view)
            with self.assertRaises(ValueError):
                view.deliver(dict(page([[PATH, 2, 2, "next"]]), **bad))
            self.assertEqual(view.remaining, before)
            self.assertIsNone(view.refs.resolve("A2"))
            self.assertEqual(view.lines, {(PATH, 1): "first"})
            with self.assertRaises(ValueError):
                view.deliver(page([[PATH, 3, 3, "wrong at"]]))

    def leads(self):
        return page(
            [],
            deferred=[[PATH, 10, 12, "run", "t1"]],
            suggestions=[
                dict(
                    path="pkg/read.py",
                    match="binding",
                    request=dict(ref="t2", start=5, end=5),
                )
            ],
            leads=[dict(line=19)],
        )

    def test_focused_inspection_offers_slices_without_marking_the_rest_read(self):
        schema = self.view.inspection_schema()
        whole, subset = schema["items"]["anyOf"]
        self.assertEqual(schema["maxItems"], 16)
        self.assertRegex("@1", whole["pattern"])
        self.assertEqual(subset["minItems"], 3)
        self.assertEqual(subset["maxItems"], 3)
        self.assertEqual(subset["prefixItems"][0], whole)
        self.view.deliver(self.leads())
        call = Mock(
            return_value=page([[0, 11, 11, "act()", "utf-8"]], operation="inspect")
        )
        self.view.inspect(call, [["@1", 11, 11]])
        self.assertEqual(self.view.citations(["A11"]), [[PATH, 11, 11]])
        with self.assertRaises(ValueError):
            self.view.citations(["A10-12"])

    def test_inspect_handles_both_lead_types_and_rejects_scope_creep(self):
        data = self.leads()
        original = deepcopy(data)
        meta = json.loads(self.view.deliver(data))
        self.assertEqual(data, original)
        self.assertEqual(meta["leads"], [dict(line=19)])
        self.assertEqual([x[0] for x in meta["inspect"]], ["@1", "@2"])
        self.assertFalse(self.view.refs.files)
        call = Mock(
            return_value=page(
                [[0, 5, 5, "body", "utf-8"], [1, 12, 12, "effect", "utf-8"]],
                operation="inspect",
            )
        )
        for bad in (["@3"], [["@1", 9, 10]], [["@1", 10, 13]], []):
            with self.assertRaises(ValueError):
                self.view.inspect(call, bad)
        call.assert_not_called()
        self.view.inspect(call, ["@2", ["@1", 12, 12]])
        self.assertEqual(
            call.call_args.kwargs["refs"],
            [dict(ref="t2", start=5, end=5), dict(ref="t1", start=12, end=12)],
        )
        self.assertEqual(
            self.view.citations(["A5", "B12"]), [["pkg/read.py", 5, 5], [PATH, 12, 12]]
        )

    def test_omitted_and_paged_inputs_remain_unread(self):
        for flags in (dict(omitted_indices=[1], omitted=["t1"]), dict(next_offset=1)):
            view = DecisionView(**PIN)
            view.deliver(self.leads())
            call = Mock(
                return_value=page(
                    [[0, 5, 5, "body", "utf-8"]], operation="inspect", **flags
                )
            )
            meta = json.loads(view.inspect(call, ["@2", "@1"]).splitlines()[0])
            self.assertEqual(meta["unread"], ["@1"])
            self.assertIsNone(view.refs.resolve("B10"))

    def test_bad_reply_requires_restart_but_preserves_previous_proof(self):
        for bad in (
            [0, 9, 12, "a\nb\nc\nd", "utf-8"],
            [1, 10, 12, "a\nb\nc", "utf-8"],
            [0, 10, 12, "a\nb\nc", "base64"],
        ):
            view = DecisionView(**PIN)
            view.deliver(dict(self.leads(), items=[[PATH, 1, 1, "initial"]]))
            call = Mock(return_value=page([bad], operation="inspect"))
            with self.assertRaises(ValueError):
                view.inspect(call, ["@1"])
            with self.assertRaisesRegex(ValueError, "Restart"):
                view.inspect(call, ["@1"])
            call.assert_called_once()
            self.assertEqual(view.citations(["A1"]), [[PATH, 1, 1]])
