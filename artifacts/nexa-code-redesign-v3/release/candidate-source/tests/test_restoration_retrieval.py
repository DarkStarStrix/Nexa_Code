"""A source walkthrough must show restore operations, never a nearby test assertion."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.service import retrieve

QUESTION = "How does checkpoint restoration restore the model, optimizer, scheduler, and training step when resuming training, and what happens if the checkpoint is missing or incompatible?"
SOURCE = """class Trainer:
    def resume_from_checkpoint(self, model, payload, *, strict=True):
        state_dict = payload.get("model_state")
        if state_dict is not None:
            model.load_state_dict(state_dict, strict=strict)
        trainer_state = payload.get("trainer_state") or {}
        last_epoch = trainer_state.get("epoch", -1)
        self.state.epoch = max(0, last_epoch + 1)
        self.state.global_step = trainer_state.get("global_step", 0)
        self.state.best_metric = trainer_state.get("best_metric")
        self.state.should_stop = False
        if not self.config.training.checkpoint.reset_optimizer_on_resume:
            self._stashed_optimizer_state = payload.get("optimizer_state")
            self._stashed_scheduler_state = payload.get("scheduler_state")

    def fit(self, model):
        optimizer = self._build_optimizer(model)
        if self._stashed_optimizer_state is not None:
            optimizer.load_state_dict(self._stashed_optimizer_state)
        scheduler = self._build_scheduler(optimizer)
        if self._stashed_scheduler_state is not None and scheduler is not None:
            scheduler.load_state_dict(self._stashed_scheduler_state)
"""


class RestorationRetrievalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "core.hooksPath", str(self.root / "no-hooks"))
        self.config = CodeConfig(
            sources=[RegistrySource("demo", self.repo)],
            code_index_path=self.root / "cache.sqlite",
        )

    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@invalid",
                "-c",
                "commit.gpgSign=false",
                *args,
            ],
            cwd=self.repo,
            text=True,
        ).strip()

    def snapshot(self, text=SOURCE, path="training/engine.py"):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def query(self, **kwargs):
        return retrieve(self.config, QUESTION, **kwargs)

    def test_exact_question_returns_restoration_and_conditional_optimizer_code(self):
        sha = self.snapshot()
        result = self.query()
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual(result["sha"], sha)
        text = "\n".join(h["text"] for h in result["excerpts"])
        for operation in (
            "model.load_state_dict(state_dict, strict=strict)",
            'self.state.global_step = trainer_state.get("global_step", 0)',
            "if not self.config.training.checkpoint.reset_optimizer_on_resume:",
            "optimizer.load_state_dict(self._stashed_optimizer_state)",
            "scheduler.load_state_dict(self._stashed_scheduler_state)",
        ):
            self.assertIn(operation, text)
        self.assertFalse(result["coverage_complete"])
        self.assertFalse(result["runtime_verified"])
        self.assertFalse(result["test_relationship_verified"])
        self.assertIsNone(result["link"])

    def test_comment_and_save_decoys_are_not_restore_evidence(self):
        self.snapshot("""# restore checkpoint model optimizer scheduler training step missing incompatible
class Saver:
    def checkpoint(self, model, optimizer, scheduler):
        return {"model_state": model.state_dict(), "optimizer_state": optimizer.state_dict()}
""")
        self.assertEqual(self.query()["excerpts"], [])

    def test_changed_source_is_retrieved_without_claiming_it_is_correct(self):
        mutations = [
            ("model.load_state_dict(state_dict, strict=strict)", "model.state_dict()"),
            ("strict=True", "strict=False"),
            (
                'self.state.global_step = trainer_state.get("global_step", 0)',
                "self.state.global_step = 0",
            ),
            (
                "if not self.config.training.checkpoint.reset_optimizer_on_resume:",
                "if self.config.training.checkpoint.reset_optimizer_on_resume:",
            ),
            (
                "optimizer.load_state_dict(self._stashed_optimizer_state)",
                "optimizer.load_state_dict({})",
            ),
            (
                "scheduler.load_state_dict(self._stashed_scheduler_state)",
                "scheduler.state_dict()",
            ),
        ]
        for old, new in mutations:
            with self.subTest(mutation=new):
                self.snapshot(SOURCE.replace(old, new))
                result = self.query()
                self.assertEqual(result["status"], "source_evidence")
                self.assertFalse(result["runtime_verified"])
                self.assertIn(new, "\n".join(hit["text"] for hit in result["excerpts"]))

    def test_source_search_can_return_multiple_variants_with_scope_control(self):
        self.snapshot()
        self.snapshot(SOURCE, path="other/engine.py")
        result = self.query()
        self.assertEqual(
            {h["path"] for h in result["excerpts"]},
            {"training/engine.py", "other/engine.py"},
        )
        self.assertFalse(result["coverage_complete"])
        self.assertTrue(
            all(
                h["path"].startswith("training/")
                for h in self.query(scope="training")["excerpts"]
            )
        )

    def test_pinned_code_and_budget_preserve_all_required_clauses(self):
        sha = self.snapshot()
        original = self.query()
        self.snapshot(
            SOURCE.replace(
                "model.load_state_dict(state_dict, strict=strict)", "model.state_dict()"
            )
        )
        self.assertEqual(self.query(sha=sha), original)
        result = self.query(sha=sha, max_bytes=1024)
        self.assertEqual(result["status"], "budget_exceeded")
        self.assertEqual(result["excerpts"], [])

    def test_source_retrieval_never_claims_universal_behavior_proof(self):
        self.snapshot()
        proof = retrieve(self.config, QUESTION.replace("How does", "Which test proves"))
        self.assertEqual(proof["status"], "insufficient_evidence")
        self.assertEqual(proof["excerpts"], [])
        result = retrieve(
            self.config,
            QUESTION.replace("restore the model", "always restore the model"),
        )
        self.assertFalse(result.get("runtime_verified", False))
        self.assertFalse(result.get("coverage_complete", False))

    def test_explicit_method_replacement_abstains(self):
        self.snapshot(
            SOURCE + "\nTrainer.resume_from_checkpoint = lambda *args: None\n"
        )
        self.assertEqual(self.query()["excerpts"], [])

    def test_overwritten_progress_is_visible_without_a_correctness_claim(self):
        self.snapshot(
            SOURCE.replace(
                "\n    def fit", "\n        self.state.global_step = 0\n\n    def fit"
            )
        )
        result = self.query()
        self.assertIn(
            "self.state.global_step = 0",
            "\n".join(h["text"] for h in result["excerpts"]),
        )
        self.assertFalse(result["runtime_verified"])


if __name__ == "__main__":
    unittest.main()
