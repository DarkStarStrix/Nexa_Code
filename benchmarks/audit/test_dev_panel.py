"""Synthetic completed comparisons. No private inputs, model, Git or network."""

from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from subprocess import CalledProcessError
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.audit import dev_panel
from benchmarks.audit.test_trial_receipts import panel
from benchmarks.inputs import digest


def comparison(*, varied=True):
    profile, plan, events, grades = panel()
    reviews = {r["id"]: r for r in grades["reviews"] if r["arm"] == "managed"}
    tasks, details = {}, {}
    for i, q in enumerate(plan["questions"]):
        key = q["id"]
        tasks[key] = dict(repo=q["repo"], question=f"question-{i}", key="private key")
        # Each group of four spans all outcomes. Multi-hop varies independently.
        group = i % 4 if varied else 3
        if group < 2:
            reviews[key].update(status="incomplete", calls_to_evidence=None)
        tools = ["start_source", "start_source", "inspect", "investigate"]
        if group == 2:
            tools[-1] = "git_read"
        details[key] = dict(
            managed=dict(
                status=reviews[key]["status"],
                tools=tools,
                opened_pins=1 if group == 0 else 2,
                total_pins=2,
                grade={"reason": "private grade"},
            )
        )
    return profile, plan, events, grades, tasks, details


class SelectionTest(unittest.TestCase):
    def test_balanced_reproducible_and_independent_of_elapsed_time(self):
        profile, plan, events, grades, tasks, details = comparison()
        report, prompts = dev_panel.select(
            profile, plan, events, grades, tasks, details
        )
        self.assertTrue(report["development_only"])
        self.assertEqual(report["model_calls"], 0)
        self.assertEqual(report["archived_answer_seconds"], 9)
        self.assertEqual(report["questions"], 12)
        self.assertEqual(report["multihop"], 6)
        chosen = {p["question"] for p in prompts}
        self.assertEqual(len(chosen), 12)
        for repo in profile["repos"]:
            ids = [
                int(p["question"].split("-")[1]) for p in prompts if p["repo"] == repo
            ]
            self.assertCountEqual([i % 4 for i in ids], range(4))
            self.assertEqual(sum(i % 5 < 3 for i in ids), 2)

        # Make selected attempts slower than every alternative and reverse inputs.
        for event in events:
            if event["arm"] == "managed":
                selected = tasks[event["id"]]["question"] in chosen
                event["ended_ns"] += 200_000_000 if selected else -200_000_000
        plan["questions"].reverse()
        grades["reviews"].reverse()
        again, repeated = dev_panel.select(
            profile, plan, events[::-1], grades, dict(reversed(tasks.items())), details
        )
        self.assertEqual(repeated, prompts)
        self.assertEqual(again["panel_sha256"], report["panel_sha256"])
        self.assertEqual(again["archived_answer_seconds"], 11.4)

    def test_absent_strata_are_reported_without_inventing_coverage(self):
        report, prompts = dev_panel.select(*comparison(varied=False))
        counts = Counter(p["repo"] for p in prompts)
        self.assertEqual(counts, {"nexa": 4, "code": 4, "inference": 4})
        for repo in counts:
            self.assertEqual(
                report["prior_outcomes"][repo],
                dict(
                    missing_source=0, opened_all=0, supported_git=0, supported_native=4
                ),
            )

    def test_reject_inconsistent_questions_reviews_and_pins(self):
        for damage in (
            lambda d: d[0]["repos"]["code"].update(sha="d" * 40),
            lambda d: d[2][0].update(sha="a" * 40),
            lambda d: d[4].pop("q0"),
            lambda d: d[4]["q0"].update(question="another question"),
            lambda d: d[4]["q0"].update(repo="nexa"),
            lambda d: d[5]["q0"]["managed"].update(status="supported"),
            lambda d: d[5]["q0"]["managed"]["tools"].pop(),
            lambda d: d[5]["q0"]["managed"].update(opened_pins=True),
            lambda d: d[5]["q0"]["managed"].update(opened_pins=3),
        ):
            docs = comparison()
            damage(docs)
            with self.subTest(damage=damage), self.assertRaises(ValueError):
                dev_panel.select(*docs)

    def test_failed_git_pin_check_is_invalid_input(self):
        with (
            patch.object(dev_panel, "load", side_effect=CalledProcessError(1, "git")),
            redirect_stdout(StringIO()) as out,
            redirect_stderr(StringIO()) as err,
        ):
            self.assertEqual(
                dev_panel.main(["profile", "trial", "--seal", "a" * 64]), 2
            )
        self.assertEqual(out.getvalue(), "")
        self.assertIn("Invalid development input", err.getvalue())


class ExportTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.active = Path(temp.name).resolve() / "active"
        self.trial = self.active / "completed"
        self.trial.mkdir(parents=True)
        self.out = self.active / "prompts.json"
        self.enterContext(
            patch.object(dev_panel, "active_root", return_value=self.active)
        )
        self.profile, *docs = comparison()
        names = (
            "plan.json",
            "events.json",
            "unblinded.json",
            "tasks.json",
            "review-details.json",
        )
        # A manifest entry for grading keys must never cause them to be opened.
        files = {"keys.json": "unavailable"}
        for name, doc in zip(names, docs, strict=True):
            path = self.trial / name
            path.write_text(json.dumps(doc))
            files[name] = digest(path)
        manifest = self.trial / "decision-seal.json"
        manifest.write_text(json.dumps(dict(sha256=files)))
        self.seal = digest(manifest)

    def test_private_export_has_only_questions_and_pins_and_cannot_overwrite(self):
        report = dev_panel.screen(self.profile, self.trial, self.seal, self.out)
        self.assertEqual(digest(self.out), report["panel_sha256"])
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)
        prompts = json.loads(self.out.read_text())
        self.assertEqual(len(prompts), 12)
        for row in prompts:
            self.assertEqual(row.keys(), {"repo", "sha", "question"})
            self.assertEqual(row["sha"], self.profile["repos"][row["repo"]]["sha"])
            self.assertRegex(row["question"], r"^question-\d+$")
        self.assertNotIn("private", json.dumps(report))
        self.out.write_text("existing")
        with self.assertRaises(FileExistsError):
            dev_panel.screen(self.profile, self.trial, self.seal, self.out)
        self.assertEqual(self.out.read_text(), "existing")

    def test_reject_outside_private_storage_inside_trial_and_redirect(self):
        link = self.active / "redirect"
        link.symlink_to(self.active, target_is_directory=True)
        for parent in (self.active.parent, self.trial, link):
            path = parent / "candidate.json"
            with self.subTest(parent=parent), self.assertRaises(ValueError):
                dev_panel.screen(self.profile, self.trial, self.seal, path)
            self.assertFalse(path.exists())

    def test_reject_wrong_seal_and_modified_inputs_before_or_after_selection(self):
        with self.assertRaisesRegex(ValueError, "decision-seal"):
            dev_panel.screen(self.profile, self.trial, "0" * 64, self.out)
        select = dev_panel.select

        def modify(*args):
            result = select(*args)
            (self.trial / "tasks.json").write_text("{}")
            return result

        with patch.object(dev_panel, "select", side_effect=modify):
            with self.assertRaisesRegex(ValueError, "tasks.json"):
                dev_panel.screen(self.profile, self.trial, self.seal, self.out)
        with self.assertRaisesRegex(ValueError, "tasks.json"):
            dev_panel.screen(self.profile, self.trial, self.seal, self.out)
        self.assertFalse(self.out.exists())
