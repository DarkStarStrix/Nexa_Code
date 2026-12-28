"""Exercise candidate navigation against real pinned Git trees and prepared catalogs."""

import unittest
from unittest.mock import patch

from nexa_code.evidence import result_size
from experimental.tests import test_connect


class Flow(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo

    def start(self, **args):
        d = self.server.call(
            "discover", self.args | dict(limit=1, reserve_bytes=2048) | args
        )
        return dict(session=d["session"], refs=[d["items"][0]["ref"]])

    def follow(self, request, **opts):
        return self.server.call("follow", request | dict(direction="flow") | opts)

    def test_literal_requirement_is_exact_scoped_and_pinned(self):
        self.setup_repo(
            "def lock_version(): return 'noise'\n",
            **{
                "dep/requirements.lock": "# user_lib==2\nuser-lib-extra==3\nUser_Lib==4.2\n",
                "dep/requirements-dev.lock": "user-lib==5\nuser-lib==6.*\n",
                "other/requirements.lock": "user-lib==6\n",
            },
        )
        (self.root / "dep/requirements.lock").write_text("user-lib==7\n")
        args = dict(
            repo="demo",
            workspace=str(self.root),
            question="Which user-lib version is pinned in the requirements lock?",
            scope="dep",
            compact=True,
        )
        d = self.server.call("discover", args)
        self.assertEqual(
            [(r[0], r[5], r[6]) for r in d["items"]],
            [
                ("dep/requirements.lock", 3, "User_Lib==4.2"),
                ("dep/requirements-dev.lock", 1, "user-lib==5"),
            ],
        )
        out = self.server.call(
            "inspect", dict(session=d["session"], refs=[d["items"][0][1]], compact=True)
        )
        self.assertEqual(out["items"][0][1:4], [3, 3, "User_Lib==4.2"])
        named = self.server.call(
            "discover",
            args
            | dict(question="What version of User.Lib is in requirements-dev.lock?"),
        )
        self.assertEqual(
            [(r[0], r[6]) for r in named["items"]],
            [("dep/requirements-dev.lock", "user-lib==5")],
        )
        for opts in [
            dict(symbols=["app.lock_version"]),
            dict(
                question="How does lock_version check the user-lib version in the requirements lock?"
            ),
        ]:
            other = self.server.call("discover", args | dict(scope="") | opts)
            self.assertEqual(other["items"][0][0], "app.py")

    def _inspect_third(self, question, path):
        d = self.server.call(
            "discover",
            dict(
                repo="demo",
                workspace=str(self.root),
                question=question,
                limit=16,
                compact=True,
            ),
        )
        refs = sorted(
            (x for x in d["items"] if x[0] == path and x[7] == "definition"),
            key=lambda x: x[2],
        )
        self.assertGreaterEqual(len(refs), 3)
        args = dict(
            session=d["session"],
            compact=True,
            refs=[x[1] for x in refs[:2]]
            + [dict(ref=refs[2][1], start=refs[2][2], end=refs[2][2] + 2)],
        )
        base = self.server.call("inspect", args)
        out = self.server.call("inspect", args | dict(expand="flow"))
        self.assertEqual(base["items"], out["items"])
        return out["expansion"]["items"]

    def test_late_clipped_caller_follows_guard_input(self):
        self.setup_repo(
            "def publish(): return 1\ndef report(): return 2\n"
            "def launch():\n    noise = unused()\n    files = retrieve()\n    ok = report() if 'metrics' in files else False\n    if ok: publish()\n"
            "def unused(): return 0\n"
            "def retrieve():\n    if transfer('metrics'):\n        return ['metrics']\n    return []\n"
        )
        rows = self._inspect_third(
            "Can launch publish the metrics report when retrieve or unused fails?",
            "app.py",
        )
        self.assertEqual(
            [(x["input"], x["name"], x["line"]) for x in rows if x["match"] == "local"],
            [(2, "retrieve", 5)],
        )
        self.assertIn("if transfer('metrics')", rows[-1]["text"])

    def test_late_clipped_test_follows_receiver_to_guard_and_effect(self):
        self.setup_repo(
            "class BatchRunner:\n    def finalize(self):\n"
            + "        prepare()\n" * 22
            + "        if normalize:\n            scale()\n        if quota:\n            enforce_quota()\n"
            + "        finish()\n" * 12,
            **{
                "tests/test_batches.py": "from app import BatchRunner\ndef test_init(): assert True\ndef test_step(): assert True\ndef test_finish():\n    runner = BatchRunner()\n    runner.begin()\n    runner.finalize()\n    assert runner.finished\n"
            },
        )
        rows = self._inspect_third(
            "Which test checks finish and where does the runner normalize and enforce quota in finalize?",
            "tests/test_batches.py",
        )
        matches = [x for x in rows if x["match"] == "import"]
        self.assertEqual(
            [(r["input"], r["name"], r["line"]) for r in matches],
            [(2, "BatchRunner.finalize", 7)],
        )
        self.assertIn("enforce_quota()", matches[0]["text"])

    def test_late_link_does_not_promote_ambiguous_methods(self):
        self.setup_repo(
            "class First:\n    def send(self): return 1\n"
            "class Second:\n    def send(self): return 2\n",
            **{
                "tests/test_batch.py": "from app import First, Second\n"
                "def test_read(): pass\ndef test_prepare(): pass\n"
                "def test_send(worker):\n    worker.setup()\n    worker.prepare()\n    worker.send()\n"
            },
        )
        rows = self._inspect_third(
            "Which test checks read, prepare and send?", "tests/test_batch.py"
        )
        self.assertEqual([row["match"] for row in rows], ["continuation"])

    def test_reassigned_guard_input_does_not_add_stale_helper(self):
        self.setup_repo(
            "def publish(): pass\ndef report(): pass\n"
            "def launch():\n    files = retrieve()\n    files = []\n    if files: publish()\n"
            "def retrieve(): return ['metrics']\n"
        )
        rows = self._inspect_third(
            "Can launch publish the metrics report when retrieve fails?", "app.py"
        )
        self.assertEqual([row["match"] for row in rows], ["continuation"])

    def test_byte_only_inspection_skips_parsing_and_preserves_encoding(self):
        self.setup_repo()
        d = self.server.call("discover", self.args | dict(compact=True))
        with patch(
            "nexa_code.prepared_source.PreparedQuery._file", side_effect=AssertionError
        ):
            r = self.server.call(
                "inspect",
                dict(session=d["session"], refs=[d["items"][0][1]], compact=True),
            )
        self.assertEqual(
            r["items"][0][3:], ["def launch(value):\n    return value", "utf-8"]
        )

    def test_flow_expansion_preserves_all_reads_before_adding_the_missing_effect(self):
        self.setup_repo(
            "def guard():\n    return allowed()\n"
            "def launch(x):\n    stage(x)\n    publish(x)\n"
            "def caller(x):\n    return guard() and launch(x)\n"
            + "".join(f"def launch_extra_{i}():\n    return {i}\n" for i in range(7))
        )
        d = self.server.call(
            "discover", self.args | dict(compact=True, limit=8, max_bytes=16384)
        )
        rows = d["items"]
        self.assertEqual(len(rows), 8)
        from experimental.flow_reads import window_request

        request = window_request(d, radius=0)
        self.assertEqual([x["ref"] for x in request["refs"]], [r[1] for r in rows])
        self.assertEqual(request.pop("expand"), "flow")
        args = request
        base = self.server.call("inspect", args)
        self.assertEqual(len(base["items"]), 8)
        full = self.server.call("inspect", args | dict(expand="flow", budget=4096))
        self.assertEqual(full["items"], base["items"])
        self.assertLessEqual(result_size(full), 4096)
        self.assertEqual(full["expansion"]["coverage"], "lexical_candidates_only")
        self.assertIn("publish(x)", str(full["expansion"]))
        tight = self.server.call(
            "inspect", args | dict(expand="flow", budget=result_size(base) + 32)
        )
        self.assertEqual(tight, base)

    def test_flow_expansion_test_only_page_reads_implementation_in_scope(self):
        self.setup_repo(
            "def unused(): pass\n",
            **{
                "east/test_job.py": "from east import job\ndef test_launch():\n    assert job.launch()\n",
                "east/job.py": "def launch():\n    return 123\n",
                "west/job.py": "def launch():\n    return 456\n",
            },
        )
        req = self.start(scope="east", symbols=["east.test_job.test_launch"])
        out = self.server.call("inspect", req | dict(compact=True, expand="flow"))
        self.assertIn("return 123", str(out["expansion"]))
        self.assertNotIn("456", str([x["text"] for x in out["expansion"]["items"]]))
        with self.assertRaises(ValueError):
            self.server.call("inspect", req | dict(expand="flow"))
        with self.assertRaises(ValueError):
            self.server.call("inspect", req | dict(compact=True, expand="other"))

    def test_two_clipped_definitions_in_one_file_and_no_duplicate_ref_expansion(self):
        self.setup_repo("def launch():\n    commit()\ndef commit():\n    publish()\n")
        d = self.server.call(
            "discover",
            self.args
            | dict(symbols=["app.launch", "app.commit"], limit=2, compact=True),
        )
        refs = [dict(ref=x[1], start=x[2], end=x[2]) for x in d["items"]]
        req = dict(session=d["session"], refs=refs, compact=True, expand="flow")
        out = self.server.call("inspect", req)
        extra = out["expansion"]["items"]
        self.assertEqual(
            [(x["input"], x["text"]) for x in extra],
            [(0, "    commit()"), (1, "    publish()")],
        )
        self.assertNotIn(
            "expansion", self.server.call("inspect", req | dict(refs=refs[:1] * 2))
        )

    def test_no_expansion_on_omission_or_unclipped_read(self):
        self.setup_repo("def launch():\n    return " + repr("z" * 1100) + "\n")
        req = self.start() | dict(compact=True, expand="flow")
        tiny = self.server.call("inspect", req | dict(budget=640))
        self.assertEqual(tiny["omitted_indices"], [0])
        self.assertNotIn("expansion", tiny)
        self.assertNotIn("expansion", self.server.call("inspect", req))

    def test_tight_budget_preserves_shorter_gap_behind_long_candidate(self):
        self.setup_repo(
            "def launch(x):\n"
            + "    normalize(x)\n" * 40
            + "def commit(x):\n"
            + "    validate(x)\n" * 11
            + "    publish(x)\n"
        )
        d = self.server.call(
            "discover",
            self.args
            | dict(compact=True, symbols=["app.launch", "app.commit"], limit=2),
        )
        rows = sorted(d["items"], key=lambda x: x[2])
        refs = [dict(ref=x[1], start=x[2], end=x[2]) for x in rows]
        args = dict(session=d["session"], refs=refs, compact=True)
        base = self.server.call("inspect", args)
        budget = result_size(base) + 550
        out = self.server.call("inspect", args | dict(budget=budget, expand="flow"))
        self.assertLessEqual(result_size(out), budget)
        self.assertEqual(out["items"], base["items"])
        self.assertTrue(out["expansion"]["truncated"])
        self.assertEqual([x["input"] for x in out["expansion"]["items"]], [1])
        self.assertIn("publish(x)", out["expansion"]["items"][0]["text"])

    def test_long_continuation_focuses_on_late_condition_and_preserves_primary(self):
        code = (
            "def launch(x):\n"
            + "    x = normalize(x)\n" * 40
            + "    if quota_exceeded(x):\n        return deny(x)\n"
            + "    x = normalize(x)\n" * 30
        )
        self.setup_repo(code)
        req = self.start(question="When is launch denied for an exceeded quota?")
        window = dict(ref=req["refs"][0], start=1, end=3)
        args = req | dict(refs=[window], compact=True)
        original = self.server.call("inspect", args)
        out = self.server.call("inspect", args | dict(expand="flow"))
        self.assertEqual(original["items"], out["items"])
        self.assertTrue(out["expansion"]["truncated"])
        row = out["expansion"]["items"][0]
        self.assertLessEqual(row["end"] - row["start"] + 1, 12)
        self.assertGreater(row["start"], window["end"])
        self.assertIn("if quota_exceeded(x):\n        return deny(x)", row["text"])
        self.assertEqual(
            row["text"], "\n".join(code.splitlines()[row["start"] - 1 : row["end"]])
        )

    def test_long_caller_keeps_call_even_if_question_terms_match_elsewhere(self):
        self.setup_repo(
            "def launch(x):\n    validate(x)\n    return send(x)\n"
            "def execute(x):\n    quota_exceeded(x)\n"
            + "    x = normalize(x)\n" * 36
            + "    return launch(x)\n"
        )
        req = self.start(question="When is launch denied for an exceeded quota?")
        out = self.server.call(
            "inspect",
            req
            | dict(
                refs=[dict(ref=req["refs"][0], start=1, end=2)],
                compact=True,
                expand="flow",
            ),
        )
        caller = next(x for x in out["expansion"]["items"] if x["match"] == "caller")
        self.assertLessEqual(caller["end"] - caller["start"] + 1, 12)
        self.assertEqual(
            caller["text"].splitlines()[caller["line"] - caller["start"]],
            "    return launch(x)",
        )

    def test_no_signal_keeps_both_sides_adjacent_and_marks_truncation(self):
        self.setup_repo(
            "def launch(x):\n" + "    x = process(x)\n" * 70 + "    return x\n"
        )
        req = self.start()
        pivot = dict(ref=req["refs"][0], start=35, end=36)
        out = self.server.call(
            "inspect", req | dict(refs=[pivot], compact=True, expand="flow")
        )
        extra = out["expansion"]
        self.assertTrue(extra["truncated"])
        ranges = {x["match"]: (x["start"], x["end"]) for x in extra["items"]}
        self.assertEqual(ranges, {"prefix": (23, 34), "continuation": (37, 48)})
        full = self.server.call("inspect", req | dict(compact=True))
        self.assertEqual(full["items"][0][1:3], [1, 72])

    def test_guard_and_effect_are_separate_candidates(self):
        self.setup_repo(
            "def check():\n    return probe()\n"
            "def launch(value):\n    replace(value)\n"
            "def invoke(value):\n    return check() and launch(value)\n"
        )
        req = self.start()
        (self.root / "app.py").write_text("def check(): return True\n")
        first = self.follow(req, limit=1, compact=True)
        second = self.follow(req, limit=1, compact=True, offset=first["next_offset"])
        self.assertEqual(first["coverage"], "lexical_candidates_only")
        rows = {r[-1]: r for r in first["items"] + second["items"]}
        self.assertEqual(rows["check"][:5], [0, "sibling", 6, "invoke", "app.py"])
        self.assertEqual(rows["invoke"][1], "caller")
        read = self.server.call(
            "inspect", dict(session=req["session"], refs=[rows["check"][5]])
        )
        self.assertIn("return probe()", read["items"][0]["text"])
        self.assertEqual(read["sha"], self.sha)

    def test_import_lead_inspect_budget_and_bad_refs(self):
        self.setup_repo(
            "import worker\ndef launch(x):\n    return worker.write(x)\n",
            **{"worker.py": "def write(x):\n    return x\n"},
        )
        req = self.start()
        result = self.follow(req, budget=600)
        self.assertLessEqual(result_size(result), 600)
        self.assertEqual(
            [(x["match"], x["path"], x["line"]) for x in result["items"]],
            [("import", "worker.py", 3)],
        )
        self.assertNotIn("status", result["items"][0])
        for ref in ["unknown", dict(ref=req["refs"][0], start=2, end=2)]:
            with self.assertRaises(ValueError):
                self.follow(self.start(), refs=[ref])

    def test_receiver_hint_requires_unambiguous_in_scope_owner(self):
        caller = (
            "from public import JobRunner\ndef launch(runner):\n    runner.save()\n"
        )
        impl = "class JobRunner:\n    def save(self):\n        return 1\n"
        self.setup_repo(
            caller, **{"east/api.py": caller, "east/job.py": impl, "west/job.py": impl}
        )
        self.assertEqual(self.follow(self.start())["items"], [])
        req = self.start(scope="east", symbols=["east.api.launch"])
        page = self.follow(req)
        self.assertNotIn("west", str(page))
        self.assertEqual(
            [(x["name"], x["match"]) for x in page["items"]],
            [("JobRunner.save", "method_name")],
        )

    def test_call_names_do_not_grant_external_imports(self):
        self.setup_repo(
            **{
                "east/api.py": "from west.job import run\ndef launch():\n    return run()\n",
                "west/job.py": "def run():\n    pass\n",
            }
        )
        req = self.start(scope="east", symbols=["east.api.launch"])
        self.assertEqual(self.follow(req)["items"], [])

    def test_repeated_module_call_surfaces_asserted_implementation(self):
        self.setup_repo(
            "import worker\ndef launch():\n    worker.prepare()\n    assert worker.read() == 1\n    assert worker.read() == 2\n",
            **{"worker.py": "def prepare():\n    pass\ndef read():\n    return 1\n"},
        )
        req = self.start()
        first = self.follow(req, compact=True, limit=1)
        self.assertEqual(first["items"][0][-1], "read")
        self.assertEqual(first["items"][0][2], 4)
        self.assertIn("next_offset", first)
        with self.assertRaises(ValueError):
            self.follow(req, compact=False, offset=first["next_offset"])

    def test_reserve_survives_flow(self):
        self.setup_repo(
            "def gate():\n    return True\ndef launch():\n    return gate()\n"
        )
        req = self.start(max_bytes=4096, budget=1024)
        with self.assertRaises(ValueError):
            self.follow(req, budget=2049)
        read = self.server.call("inspect", req | dict(budget=2048))
        self.assertIn("return gate()", read["items"][0]["text"])

    def test_repeated_terms_can_control_an_early_exit(self):
        self.setup_repo(
            "def launch(batch_limit):\n"
            "    if batch_limit < 1:\n        raise ValueError()\n"
            + "    log(batch_limit)\n"
            * 8
            + "    return consume(batch_limit)\n"
            "def consume(x): return x\ndef log(x): pass\n"
        )
        d = self.server.call(
            "discover",
            self.args
            | dict(
                symbols=["app.launch", "app.consume", "app.log"],
                question="How does launch enforce the batch limit?",
                compact=True,
            ),
        )
        ids = {x[4]: x[1] for x in d["items"]}
        args = dict(
            session=d["session"],
            compact=True,
            refs=[
                dict(ref=ids["app.launch"], start=12, end=12),
                ids["app.consume"],
                ids["app.log"],
            ],
        )
        base = self.server.call("inspect", args)
        out = self.server.call("inspect", args | dict(expand="flow"))
        self.assertEqual(base["items"], out["items"])
        self.assertIn("raise ValueError()", out["expansion"]["items"][0]["text"])

    def test_visible_keyword_leads_to_imported_method_only_in_scope(self):
        self.setup_repo(
            **{
                "client/main.py": "from workers import Worker\ndef dispatch(w): return w.upload(strict=True)\n",
                "workers.py": "class Worker:\n    def upload(self, strict=False): return strict\n",
            },
        )

        def read(scope, question):
            args = self.start(
                scope=scope, question=question, symbols=["client.main.dispatch"]
            )
            return (
                self.server.call("inspect", args | dict(compact=True, expand="flow"))
                .get("expansion", {})
                .get("items", [])
            )

        self.assertEqual(read("client", "How does dispatch use strict mode?"), [])
        self.assertEqual(read("", "How does dispatch upload?"), [])
        self.assertEqual(
            [
                (x["name"], x["line"])
                for x in read("", "How does dispatch use strict mode?")
            ],
            [("Worker.upload", 2)],
        )

    def test_ambiguous_keyword_call_stays_unresolved(self):
        self.setup_repo(
            "from workers import Worker, Other\n"
            "def launch(w): return w.upload(strict=True)\n",
            **{
                "workers.py": "class Worker:\n    def upload(self, strict=False): return strict\n"
                "class Other:\n    def upload(self, strict=False): return strict\n"
            },
        )
        args = self.start(question="How does launch use strict mode?")
        out = self.server.call("inspect", args | dict(compact=True, expand="flow"))
        self.assertFalse(out.get("expansion", {}).get("items"))

    def test_numeric_example_in_neighboring_test_is_anchored_to_assertion(self):
        self.setup_repo(
            **{
                "tests/test_launch.py": "def test_upload_limit(): assert upload(1)\n"
                "def test_refusal():\n    assert not upload(123)\n"
                "def test_other(): assert unrelated(123)\n"
            }
        )
        d = self.server.call(
            "discover",
            self.args
            | dict(
                symbols=["tests.test_launch.test_upload_limit"],
                question="Where is the upload limit of 123 tested?",
                compact=True,
                limit=1,
            ),
        )
        out = self.server.call(
            "inspect",
            dict(
                session=d["session"],
                refs=[d["items"][0][1]],
                compact=True,
                expand="flow",
            ),
        )
        self.assertEqual(
            [x["name"] for x in out["expansion"]["items"]], ["test_refusal"]
        )

    def test_keyword_in_default_expression_cannot_confirm_parameter(self):
        self.setup_repo(
            "from workers import Worker\ndef launch(w): return w.upload(strict=True)\n",
            **{
                "workers.py": "class Worker:\n    def upload(self, policy=strict): return policy\n"
            },
        )
        args = self.start(question="How does launch use strict mode?")
        out = self.server.call("inspect", args | dict(compact=True, expand="flow"))
        self.assertFalse(out.get("expansion", {}).get("items"))

    def test_hidden_call_cannot_expand_visible_read(self):
        self.setup_repo(
            "from workers import Worker\ndef launch(w):\n"
            "    w.upload(strict=True)\n    return w.status(strict=True)\n",
            **{
                "workers.py": "class Worker:\n    def upload(self, strict): return strict\n"
            },
        )
        args = self.start(question="How does launch use strict mode?")
        pivot = dict(ref=args["refs"][0], start=4, end=4)
        out = self.server.call(
            "inspect", args | dict(refs=[pivot], compact=True, expand="flow")
        )
        self.assertNotIn(
            "Worker.upload", [x["name"] for x in out["expansion"]["items"]]
        )

    def test_guard_input_is_an_adjacent_assignment_in_the_same_block(self):
        self.setup_repo(
            "def launch():\n    run()\n    prepare()\n    load()\n"
            "    flush()\n    save()\n    check()\n    value = fetch()\n"
            "    if value is None:\n        return False\n    return True\n"
            "def parse(): pass\ndef send(): pass\n"
        )
        d = self.server.call(
            "discover",
            self.args
            | dict(
                symbols=["app.launch", "app.parse", "app.send"],
                question="How does launch react to missing values?",
                compact=True,
            ),
        )
        ids = {x[4]: x[1] for x in d["items"]}
        out = self.server.call(
            "inspect",
            dict(
                session=d["session"],
                compact=True,
                expand="flow",
                refs=[
                    dict(ref=ids["app.launch"], start=9, end=11),
                    ids["app.parse"],
                    ids["app.send"],
                ],
            ),
        )
        self.assertEqual(
            [(x["match"], x["start"], x["end"]) for x in out["expansion"]["items"]],
            [("guard_input", 8, 8)],
        )

    def test_exception_after_clipped_success_return(self):
        self.setup_repo(
            "def launch():\n    try:\n"
            + "        prepare()\n" * 11
            + "        return transfer()\n"
            "    except TimeoutError:\n        return False\n" + "    wait()\n" * 15
        )
        args = self.start(question="How does launch finish?")
        out = self.server.call(
            "inspect",
            args
            | dict(
                refs=[dict(ref=args["refs"][0], start=1, end=2)],
                compact=True,
                expand="flow",
            ),
        )
        self.assertEqual(
            [x["match"] for x in out["expansion"]["items"]],
            ["continuation", "exception"],
        )

    def test_broad_expansion_defers_repeated_prefix_but_keeps_effect(self):
        self.setup_repo(
            "def launch():\n" + "    queue(retry)\n" * 14 + "    return receipt\n"
            "def retry(): return 1\n"
            "def queue(): return 2\n"
        )
        d = self.server.call(
            "discover",
            self.args
            | dict(
                symbols=["app.launch", "app.retry", "app.queue"],
                question="How does launch queue a retry?",
                limit=3,
                compact=True,
            ),
        )
        by_name = {x[4]: x[1] for x in d["items"]}
        pivot = dict(ref=by_name["app.launch"], start=12, end=15)
        args = dict(
            session=d["session"],
            refs=[pivot, by_name["app.retry"], by_name["app.queue"]],
            compact=True,
        )
        base = self.server.call("inspect", args)
        broad = self.server.call("inspect", args | dict(expand="flow"))
        self.assertEqual(base["items"], broad["items"])
        self.assertTrue(broad["expansion"]["truncated"])
        more = broad["expansion"]["items"]
        self.assertNotIn("prefix", {x["match"] for x in more})
        self.assertIn("return receipt", [x["text"].strip() for x in more])
        single = self.server.call("inspect", args | dict(refs=[pivot], expand="flow"))
        self.assertIn("prefix", {x["match"] for x in single["expansion"]["items"]})


class ReadPolicy(unittest.TestCase):
    def test_pair_test_and_implementation_and_reject_mixed_snapshots(self):
        from experimental.flow_reads import flow_request, inspect_order

        pin = dict(repo="sample", sha="a" * 40, scope="", session="s")
        d = dict(
            pin,
            items=[
                ["tests/job.py", "a", 1, 20, "setup"],
                ["tests/job.py", "b", 22, 32, "test_job"],
            ],
        )
        self.assertEqual(flow_request("job", d)["refs"], ["a", "b"])
        g = dict(
            pin,
            coverage="lexical_candidates_only",
            items=[[1, "import", 24, "", "job.py", "c", 1, 18, "job"]],
        )
        self.assertEqual(
            inspect_order(d, g),
            [("job.py", "c"), ("tests/job.py", "b"), ("tests/job.py", "a")],
        )
        with self.assertRaises(ValueError):
            inspect_order(d, g | dict(sha="b" * 40))

    def test_skip_unnecessary_traversal(self):
        from experimental.flow_reads import flow_request, inspect_order

        d = dict(session="s", items=[["latest.py", "a", 1, 3, "save"]])
        self.assertIsNone(flow_request("where is save?", d))
        self.assertIsNone(flow_request("before saving", dict(items=[])))
        self.assertEqual(flow_request("Before saving?", d)["direction"], "flow")
        self.assertEqual(inspect_order(d), [("latest.py", "a")])
