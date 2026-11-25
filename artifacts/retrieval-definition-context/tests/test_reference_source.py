"""Verify bounded type and state discovery through the public retrieval entry."""
from contextlib import contextmanager
import unittest
from unittest.mock import patch

from nexa_code.index import build_index
from nexa_code.query_intent import intent
from nexa_code.repository import Revision

import test_source_search


class ReferenceSourceTests(unittest.TestCase):
    setUp = test_source_search.SourceSearchTests.setUp
    git = test_source_search.SourceSearchTests.git
    snapshot = test_source_search.SourceSearchTests.snapshot
    query = test_source_search.SourceSearchTests.query

    def test_schema_population_binds_the_returned_record_and_utc_imports(self):
        schema = """from dataclasses import dataclass

@dataclass
class TimelineEntry:
    created_at: str
    created_by: str
"""
        producer = """from model import TimelineEntry as Entry

def publish(user):
    from datetime import datetime as clock, timezone as zone
    timestamp = clock.now(tz=zone.utc).isoformat()
    entry = Entry(created_by=user, created_at=timestamp)
    return entry
"""
        question = "Find TimelineEntry schema and the code that populates creator and UTC timestamp during publish."
        self.snapshot({"model.py": schema, "producer.py": producer})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["TimelineEntry", "publish"], result)
        self.assertIn("@dataclass", result["excerpts"][0]["text"])
        self.assertIn("clock.now(tz=zone.utc)", result["excerpts"][1]["text"])
        self.assertFalse(result["runtime_verified"] or result["test_relationship_verified"])
        for invalid in (
            producer.replace("clock.now(tz=zone.utc)", "clock.now()"),
            producer.replace("datetime as clock", "time as clock"),
            producer.replace("return entry", 'entry.created_at = "local"\n    return entry'),
            producer.replace("return entry", "return unbound"),
            producer.replace("    timestamp =", "    clock = other\n    timestamp ="),
        ):
            with self.subTest(producer=invalid):
                self.snapshot({"model.py": schema, "producer.py": invalid})
                result = self.query(question)
                self.assertEqual((result["status"], result["excerpts"]), ("insufficient_evidence", []), result)

    def test_state_comparison_binds_both_arms_to_the_configured_threshold(self):
        source = """class ShipmentGate:
    delay_limit: int = 4

    def __init__(self):
        self.mode = "ready"
        self.delays = 0

    def record_delay(self):
        if self.mode == "fast_track":
            self.hold()
            return
        self.delays += 1
        if self.delays >= self.delay_limit:
            self.hold()

    def hold(self):
        self.mode = "held"
"""
        question = "Compare normal delay accumulation with `fast_track` delay handling, including the configured threshold."
        self.snapshot({"shipments.py": source})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["ShipmentGate", "ShipmentGate.record_delay", "ShipmentGate.hold"], result)
        self.assertIn("delay_limit: int = 4", result["excerpts"][0]["text"])
        self.assertFalse(result["runtime_verified"] or result["test_relationship_verified"])
        for files in (
            {"shipments.py": source.replace("if self.delays >=", "if self.unrelated >=")},
            {"shipments.py": source.replace('self.mode = "held"', 'self.other = "held"')},
            {"shipments.py": source.replace("    def hold", "    async def hold")},
            {"shipments.py": source.replace("            return\n", "")},
            {"shipments.py": source, "other.py": source.replace("ShipmentGate", "AlternateGate")},
        ):
            with self.subTest(files=files):
                self.snapshot(files)
                result = self.query(question)
                self.assertEqual((result["status"], result["excerpts"]), ("insufficient_evidence", []), result)

    def test_factory_delegation_resolves_only_a_unique_committed_owner(self):
        source = """class Ledger:
    def record(self, entry):
        self.entries.append(entry)

def make_ledger():
    return Ledger()

def record(entry):
    ledger = make_ledger()
    ledger.record(entry)
"""
        question = "In ledger.py, for record, Identify the delegated owner."
        self.snapshot({"ledger.py": source})
        result = self.query(question)
        self.assertEqual([p["symbol"] for p in result["excerpts"]],
                         ["record", "make_ledger", "Ledger.record"])
        self.assertFalse(result["test_relationship_verified"])
        self.assertFalse(result["runtime_verified"])
        for changed in (
            source.replace("    return Ledger()", "    if flag:\n        return Other()\n    return Ledger()"),
            source.replace("    ledger.record(entry)", "    ledger.record = callback\n    ledger.record(entry)"),
        ):
            with self.subTest(source=changed):
                self.snapshot({"ledger.py": changed})
                self.assertNotIn("Ledger.record", [p["symbol"] for p in self.query(question)["excerpts"]])

    def test_precondition_search_keeps_the_bound_check_and_consumed_marker(self):
        implementation = """READY_MARKER = "ready"

def has_ready_marker(artifact):
    return (artifact / READY_MARKER).exists()

def publish(artifact, publisher):
    if not has_ready_marker(artifact):
        raise ValueError("artifact is incomplete")
    publisher.publish(artifact)
"""
        question = "In release.py, for publish, What readiness token is checked before publishing?"
        self.snapshot({"release.py": implementation})
        result = self.query(question)
        self.assertEqual([p["symbol"] for p in result["excerpts"]],
                         ["publish", "has_ready_marker", "READY_MARKER"])
        self.assertFalse(result["test_relationship_verified"])
        ambiguous = implementation.replace(
            "    publisher.publish(artifact)",
            "    if not publisher.is_signed(artifact):\n"
            "        raise ValueError(\"unsigned\")\n"
            "    publisher.publish(artifact)",
        )
        self.snapshot({"release.py": ambiguous})
        self.assertNotIn("READY_MARKER", [p["symbol"] for p in self.query(question)["excerpts"]])

    def test_progress_api_follows_guarded_receiver_through_reexport(self):
        caller = """
from domain.public import DeliveryQueue

def dispatch(worker, source):
    queue = source.queue
    if type(queue) is not DeliveryQueue:
        raise ValueError("unexpected queue")
    for index, job in enumerate(source):
        position = index + 1
        worker.process(job)
        queue.advance(position)
"""
        question = "Which queue API records that the worker has processed jobs?"
        modules = {
            "domain/public.py": "from .model import DeliveryQueue\n",
            "domain/model.py": """
class DeliveryQueue:
    def advance(self, position):
        if position < self.next_job:
            raise ValueError("invalid position")
        self.next_job = position
""",
        }
        distractor = caller.replace("type(queue) is not DeliveryQueue", "queue is None")
        sha = self.snapshot({**modules, "dispatch.py": caller, "alternate.py": distractor})
        build_index(self.config, "demo", sha)
        opened = []
        original_reader = Revision.reader

        @contextmanager
        def tracked_reader(revision):
            opened.append([])
            with original_reader(revision) as read:
                batch = opened[-1]

                def track(entry):
                    batch.append(entry.path)
                    return read(entry)

                yield track

        with patch.object(Revision, "reader", tracked_reader):
            result = self.query(question)
        self.assertEqual(len(opened), 1)
        self.assertTrue({"alternate.py", "dispatch.py", "domain/model.py"} <= set(opened[0]))
        self.assertEqual(result["status"], "source_evidence")
        excerpts = result["excerpts"]
        self.assertEqual([hit["symbol"] for hit in excerpts],
                         ["DeliveryQueue.advance", "dispatch", "dispatch"])
        self.assertIn("queue = source.queue", excerpts[1]["text"])
        self.assertIn("worker.process(job)", excerpts[2]["text"])
        self.assertFalse(result["test_relationship_verified"])
        self.assertFalse(result["runtime_verified"])

        variants = (
            caller.replace("queue.advance(position)", "queue.advance(999)"),
            caller.replace("worker.process(job)", "worker.preview(job)"),
            caller.replace("worker.process(job)", "worker.process(job)\n        continue"),
            caller.replace("is not DeliveryQueue:", "is not DeliveryQueue or type(queue) is not OtherQueue:"),
            caller.replace("worker.process(job)", "worker.process(job)\n        queue = other"),
            caller.replace("type(queue) is not DeliveryQueue", "not isinstance(queue, DeliveryQueue)"),
            caller.replace("worker.process(job)", "worker.process(job)\n        queue.advance = other"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({**modules, "dispatch.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_diagnostic_record_connects_render_field_and_producer(self):
        source = """
from dataclasses import dataclass

@dataclass(frozen=True)
class ImportOutcome:
    accepted: bool
    issues: list[str]

    def format_message(self) -> str:
        return "; ".join(self.issues)

def validate(items):
    issues: list[str] = []
    for item in items:
        if not item:
            issues.append(f"invalid input: {item}")
    return ImportOutcome(accepted=not issues, issues=issues)
"""
        question = "Where is an import failure represented, and how is its message text formatted?"
        self.snapshot({"import_validation.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["ImportOutcome", "validate"])
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            source.replace("issues=issues", "issues=[]"),
            source.replace("accepted=not issues", "accepted=True"),
            source.replace("self.issues", "self.notes"),
            source.replace("@dataclass(frozen=True)", "@dataclass(init=False)"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"import_validation.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_eligibility_schema_requires_declared_rules_and_bound_rejection(self):
        source = """
from dataclasses import dataclass

@dataclass
class IntakePolicy:
    expected_team: str

@dataclass
class IntakeDecision:
    status: str
    reasons: tuple[str, ...]

def evaluate(policy: IntakePolicy, submissions):
    reasons: list[str] = []
    for submission in submissions:
        if submission.status != "signed":
            reasons.append("signature missing")
        if submission.team != policy.expected_team:
            reasons.append("wrong team")
    return IntakeDecision(status="eligible" if not reasons else "rejected", reasons=tuple(reasons))
"""
        question = "Show the intake policy schema and the checks that make signed submissions rejected."
        self.snapshot({"intake.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["IntakePolicy", "evaluate"])
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            source.replace('reasons=tuple(reasons)', 'reasons=()'),
            source.replace('return IntakeDecision(', 'return log('),
            source.replace('policy: IntakePolicy', 'policy: object'),
            source.replace('submission.team != policy.expected_team', 'submission.team != "north"'),
            source.replace('submission.status != "signed"', '"signed submission"'),
            source.replace('else "rejected"', 'else "eligible"'),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"intake.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_statistical_test_is_source_and_threshold_is_bound_to_named_callable(self):
        question = "Locate the significance test in screen(p_value) that rejects p-values above .05."
        source = """
def screen(p_value):
    if p_value > 0.05:
        raise ValueError("above the limit")
    return True
"""
        self.assertEqual(intent(question), "source")
        self.assertEqual(intent("Find the unit test that covers the significance test."), "test_source")
        self.assertEqual(intent("Find the significance test and prove how it rejects results."), "proof")
        self.snapshot({"stats.py": source})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["screen"])
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            source.replace("p_value > 0.05", "p_value < 0.05"),
            source.replace("p_value > 0.05", "p_value > 0.10"),
            source.replace("p_value > 0.05", "effect_size > 0.05"),
            source.replace("    if p_value", "    return True\n    if p_value"),
            source.replace("screen(p_value)", "screen(other)"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"stats.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_named_state_origin_requires_a_value_flow_into_the_field(self):
        question = "How does ScanTracker derive the committed offset from reader progress?"
        source = """
class ScanTracker:
    def advance(self, reader, override):
        position = reader.progress
        if position < 0:
            raise ValueError("invalid reader progress")
        self.committed_offset = position + 1
"""
        self.snapshot({"scanner.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["ScanTracker.advance"])
        self.assertIn("position = reader.progress", result["excerpts"][0]["text"])
        self.assertIn("self.committed_offset = position + 1", result["excerpts"][0]["text"])
        self.assertFalse(result["runtime_verified"])
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            source.replace("position + 1", "override"),
            source.replace("position + 1", "position * 0"),
            source.replace("position = reader.progress", "position = reader.summary"),
            source.replace("position = reader.progress", "reader.progress = 0\n        position = reader.progress"),
            source.replace("self.committed_offset =", "self.pending_offset ="),
            source.replace("self.committed_offset =", "return override\n        self.committed_offset ="),
        )
        for variant in variants:
            with self.subTest(source=variant):
                self.snapshot({"scanner.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_schema_validator_requires_the_requested_dynamic_rejection_bound(self):
        question = "Find the deadline validator on WorkerConfig that rejects queue size above available quota."
        source = """
from pydantic import BaseModel, field_validator as field_check

class WorkerConfig(BaseModel):
    deadline_s: int
    queue_size: int

    @field_check("deadline_s", "queue_size")
    @classmethod
    def check_limit(cls, configured, info):
        if info.available_quota < configured:
            raise ValueError("limit exceeded")
        return configured
"""
        self.snapshot({"worker.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["WorkerConfig.check_limit"])
        self.assertIn('@field_check("deadline_s", "queue_size")', result["excerpts"][0]["text"])
        self.assertFalse(result["test_relationship_verified"])
        self.assertFalse(result["runtime_verified"])

        variants = (
            source.replace('info.available_quota < configured', 'configured < 1'),
            source.replace('info.available_quota < configured', 'info.available_quota > configured'),
            source.replace('info.available_quota < configured', 'info.available_quota < info.other_value'),
            source.replace('info.available_quota < configured', 'unknown.available_quota < configured'),
            source.replace('"deadline_s", "queue_size"', '"queue_size"'),
            source.replace('"deadline_s", "queue_size"', '"deadline_s"'),
            source.replace("from pydantic import", "from unrelated import"),
            source.replace('raise ValueError("limit exceeded")', 'print("limit exceeded")'),
            source.replace('raise ValueError("limit exceeded")', 'return False'),
            source.replace('class WorkerConfig(', 'class WorkerConfigExtra('),
        )
        for variant in variants:
            with self.subTest(source=variant):
                self.snapshot({"worker.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_named_missing_field_question_can_return_a_bound_default(self):
        source = """class Manifest:
    @classmethod
    def rebuild(cls, payload):
        raw = payload.get("items")
        items = int(raw) if isinstance(raw, (int, str)) else 0
        return cls(items=items)
"""
        self.snapshot({"manifest.py": source})
        question = "In manifest.py, for Manifest.rebuild, Does reconstruction reject missing item count?"
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["Manifest.rebuild"], result)
        self.assertFalse(result["runtime_verified"])
        self.assertFalse(result["test_relationship_verified"])
        self.assertEqual(self.query(question.replace("item count", "weight"))["excerpts"], [])
        self.snapshot({"manifest.py": source.replace("return cls(items=items)", "return cls(items=raw)")})
        self.assertEqual(self.query(question)["excerpts"], [])

    def test_post_copy_digest_requires_same_destination_and_per_copy_check(self):
        source = """
from hashlib import file_digest
from shutil import copy2

def restore(entries):
    for src, dest, expected in entries:
        copy2(src, dest)
        with open(dest, "rb") as handle:
            digest = file_digest(handle, "sha256").hexdigest()
        if digest != expected:
            raise ValueError("wrong digest")
"""
        question = "In restore, show the digest verification after each file copy."
        self.snapshot({"restore.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["restore"])
        self.assertFalse(result["runtime_verified"])
        self.assertFalse(result["test_relationship_verified"])

        scoped_question = "In restore.py, for restore, within archive restore, find checksum verification after each copy."
        self.assertEqual(self.query(scoped_question), result)

        variants = (
            source.replace('open(dest, "rb")', 'open(src, "rb")'),
            source.replace("def restore(entries):", "def restore(entries, file_digest):"),
            source.replace("if digest != expected:", "if digest != digest:"),
            source.replace('raise ValueError("wrong digest")', 'print("wrong digest")'),
            source.replace(
                '        copy2(src, dest)\n', '',
            ).replace('raise ValueError("wrong digest")', 'raise ValueError("wrong digest")\n        copy2(src, dest)'),
            source.replace(
                '        with open(dest, "rb")', '    with open(dest, "rb")',
            ).replace('            digest =', '        digest =').replace(
                '        if digest', '    if digest',
            ).replace('            raise ValueError', '        raise ValueError'),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"restore.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")
                self.assertEqual(self.query(scoped_question)["status"], "insufficient_evidence")

    def test_precedence_requires_ordered_branches_using_both_named_sources(self):
        source = """
def load_manifest(cache_file, archive_file):
    if cache_file and cache_file.exists():
        data = parse(cache_file.read_text())
        return data
    if archive_file and archive_file.exists():
        data = parse(archive_file.read_text())
        return data
    return {}
"""
        question = "When cache and archive files both exist, which manifest source wins?"
        self.snapshot({"manifest.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["load_manifest"])
        text = result["excerpts"][0]["text"]
        self.assertLess(text.index("return data"), text.index("archive_file.exists()"))
        self.assertFalse(result["runtime_verified"])

        variants = (
            source.replace("archive_file.exists()", "cache_file.exists()"),
            source.replace("parse(cache_file.read_text())", "parse(other_file.read_text())"),
            source.replace("    if cache_file", "    if override:\n        return override\n    if cache_file"),
            source.replace("        return data", "        if override:\n            return override\n        return data"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"manifest.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_unconditional_prefix_requires_direct_rejection_without_score_gate(self):
        source = """
class Review:
    def approve(self, tags, rank):
        if any(tag.startswith("hold") for tag in tags):
            return False, "on hold"
        return True, ""
"""
        question = "Show Review.approve rejecting any hold-prefixed tag regardless of its rank score."
        self.snapshot({"review.py": source})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["Review.approve"])
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            source.replace("for tag in tags)", "for tag in tags) and rank < 10"),
            source.replace("            return False", "            if rank < 10:\n                return False"),
            source.replace('startswith("hold")','startswith("warn")'),
            source.replace("        if any", "        if rank > 10:\n            return True, ""\n        if any"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"review.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_calendar_reset_requires_a_clock_key_and_the_named_state_write(self):
        question = "Locate ReadingCounter that resets page_count on each calendar month boundary."
        source = """
from datetime import date as calendar_date

class ReadingCounter:
    def record(self, amount):
        today = calendar_date.today()
        key = (today.year, today.month)
        if key != self.last_period:
            self.last_period = key
            self.page_count = 0
        self.page_count += amount
"""
        self.snapshot({"reader.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["ReadingCounter.record"])
        for fragment in ("calendar_date.today()", "today.year, today.month",
                         "if key != self.last_period", "self.page_count = 0"):
            self.assertIn(fragment, result["excerpts"][0]["text"])
        self.assertFalse(result["runtime_verified"])
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            source.replace("(today.year, today.month)", "today.month"),
            source.replace("key != self.last_period", "key == self.last_period"),
            source.replace("self.last_period = key", "self.other_period = key"),
            source.replace("self.last_period = key", "self.last_period = (0, 0)"),
            source.replace("self.page_count = 0", "self.page_count = amount"),
            source.replace("self.page_count = 0", "self.other_count = 0"),
            source.replace("calendar_date.today()", "requested_date"),
            source.replace("from datetime import", "from unrelated import"),
        )
        for variant in variants:
            with self.subTest(source=variant):
                self.snapshot({"reader.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_daily_event_guard_connects_creation_check_memory_and_emission(self):
        source = """
from datetime import date

class QueueMonitor:
    def __init__(self):
        self.reported = set()

    def report(self, queue):
        key = (queue, date.today())
        if key in self.reported:
            return
        self.reported.add(key)
        emit_queue_alert(queue)
"""
        question = "Find QueueMonitor daily duplicate suppression state preventing repeated queue alerts."
        self.snapshot({"monitor.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["QueueMonitor.__init__", "QueueMonitor.report"])
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            source.replace("date.today()", "date.today().month"),
            source.replace("if key in self.reported", "if key not in self.reported"),
            source.replace("self.reported.add(key)", "self.reported.add(queue)"),
            source.replace("self.reported = set()", "self.other = set()"),
            source.replace("emit_queue_alert(queue)", "emit_disk_alert(queue)"),
            source.replace("def report(self, queue):", "def report(self, queue, date):"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"monitor.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_prefix_scenario_returns_the_same_membership_operation_and_bound_test(self):
        implementation = """
import os

def group_access(group_id, *, env_var="ALLOWED_GROUPS"):
    allowed = {name.strip() for name in os.getenv(env_var, "").split(",") if name.strip()}
    return group_id in allowed
"""
        test = """
from access import group_access

def test_exact_membership(monkeypatch):
    monkeypatch.setenv("ALLOWED_GROUPS", "team/ops, team/dev")
    assert group_access("team/ops") is True
    assert group_access("team/ops-temp") is False
"""
        question = "Find the group access implementation and its test for a misleading group-name prefix."
        self.snapshot({"access.py": implementation, "tests/test_access.py": test})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["group_access", "test_exact_membership"])
        self.assertEqual([hit["role"] for hit in result["excerpts"]], ["implementation", "test"])
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            test.replace("team/ops-temp", "other/team"),
            test.replace('"ALLOWED_GROUPS"', '"UNRELATED_GROUPS"'),
            test.replace("from access import", "from unrelated import"),
            test.replace('    assert group_access("team/ops-temp")', '    monkeypatch.delenv("ALLOWED_GROUPS")\n    assert group_access("team/ops-temp")'),
            test.replace("def test_exact_membership(monkeypatch):", "def test_exact_membership(monkeypatch, group_access):"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"access.py": implementation, "tests/test_access.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_projection_links_all_fields_to_a_same_record_copy(self):
        source = """
from dataclasses import dataclass

@dataclass(frozen=True)
class Survey:
    title: str
    segments: tuple
    key: str = ""

@dataclass(frozen=True)
class SignedSurvey:
    record: Survey
    identifier: str

    def participant_view(self):
        copied = Survey(title=self.record.title, segments=tuple(dict(item) for item in self.record.segments))
        return SignedSurvey(copied, self.identifier)
"""
        question = "Show the full Survey fields and the participant copy so I can see what is withheld."
        self.snapshot({"survey.py": source})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["Survey", "SignedSurvey.participant_view"])
        self.assertIn('key: str = ""', result["excerpts"][0]["text"])
        self.assertNotIn("key=", result["excerpts"][1]["text"])
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            source.replace("record: Survey", "record: object"),
            source.replace("title=self.record.title", "title=self.other.title"),
            source.replace("return SignedSurvey(copied, self.identifier)", "return self.record"),
            source.replace("for item in self.record.segments", "for item in self.record.segments if item"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"survey.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_equal_size_file_fixture_distinguishes_bytes_from_size(self):
        test_source = """
from archive import verify_digest
from pytest import raises

def test_digests(tmp_path):
    original = tmp_path / "original.bin"
    copy = tmp_path / "copy.bin"
    original.write_bytes(b"one")
    copy.write_bytes(b"two")
    with raises(OSError, match="digest mismatch"):
        verify_digest(original, copy)
"""
        question = "Find the digest test for same-size files with different bytes."
        self.snapshot({"tests/test_archive.py": test_source})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["test_digests"])
        self.assertEqual(result["excerpts"][0]["role"], "test")
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            test_source.replace('b"two"', 'b"longer"'),
            test_source.replace('b"two"', 'b"one"'),
            test_source.replace('"copy.bin"', '"original.bin"'),
            test_source.replace('verify_digest(original, copy)', 'verify_digest(original, original)'),
            test_source.replace('"digest mismatch"', '"size mismatch"'),
            test_source.replace("from pytest import raises", "from fake_pytest import raises"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"tests/test_archive.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_named_copy_cannot_offer_existing_identity_as_a_new_hash(self):
        source = """
from dataclasses import dataclass
import hashlib

@dataclass
class Snapshot:
    record: dict
    revision_id: str

    def redact(self):
        visible = dict(title=self.record["title"])
        return Snapshot(visible, self.revision_id)
"""
        question = "Show Snapshot.redact producing a new hash identity for its redacted record."
        self.snapshot({"snapshot.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIn("original identity field", result["reason"])
        self.assertEqual(result["excerpts"], [])

        recomputed = source.replace(
            "self.revision_id", "hashlib.sha256(repr(visible).encode()).hexdigest()",
        )
        self.snapshot({"snapshot.py": recomputed})
        result = self.query(question)
        self.assertNotIn("original identity field", result["reason"])

    def test_iteration_transition_binds_reset_iterator_and_bounded_cursor_writer(self):
        source = """
class OrderedReader:
    def change_generation(self, generation):
        if generation != self.generation:
            self.generation, self.next_record = generation, 0

    def __iter__(self):
        items = self.schedule(self.generation)
        for position in range(self.next_record, self.record_count):
            yield items[position]

    def acknowledge(self, position):
        if not self.next_record <= position <= self.record_count:
            raise ValueError("invalid position")
        self.next_record = position
"""
        question = "Show how reader generation changes affect iteration order and the committed position."
        self.snapshot({"reader.py": source})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["OrderedReader.change_generation", "OrderedReader.__iter__", "OrderedReader.acknowledge"])
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            source.replace("generation, 0", "generation, 2"),
            source.replace("range(self.next_record,", "range(0,"),
            source.replace("self.schedule(self.generation)", "self.schedule(0)"),
            source.replace("position <= self.record_count:", "position <= self.other_count:"),
            source.replace("yield items[position]", "yield items[0]"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"reader.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")


    def test_iteration_and_writer_share_the_same_bounded_position(self):
        source = """
class SegmentReader:
    def __iter__(self):
        for index in range(self.offset, self.end):
            yield self.segments[index]

    def acknowledge(self, offset):
        if not self.offset <= offset <= self.end:
            raise ValueError("invalid offset")
        self.offset = offset
"""
        question = "Can iterating over the segment reader update the committed offset?"
        sha = self.snapshot({"feed/reader.py": source, "other/reader.py": source})
        unscoped = self.query(question, sha=sha)
        self.assertEqual(unscoped["status"], "insufficient_evidence")
        result = self.query(question, sha=sha, scope="feed")
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual(
            [hit["symbol"] for hit in result["excerpts"]],
            ["SegmentReader.__iter__", "SegmentReader.acknowledge"],
        )
        self.assertTrue(all(hit["path"] == "feed/reader.py" for hit in result["excerpts"]))
        self.assertFalse(result["runtime_verified"])
        self.assertFalse(result["test_relationship_verified"])
        for decoy in (
            source.replace("self.offset = offset", "self.other = offset"),
            source.replace("<= self.end:", "<= self.other_end:"),
            source.replace("yield self.segments[index]", "def unrelated(): yield index"),
            "range = other_range\n" + source,
        ):
            with self.subTest(decoy=decoy):
                self.snapshot({"feed/reader.py": decoy})
                rejected = self.query(question, scope="feed")
                self.assertEqual((rejected["status"], rejected["excerpts"]),
                                 ("insufficient_evidence", []))

    def test_registration_accumulation_and_selection_share_keyed_state(self):
        source = """
class ServiceMonitor:
    def register_quota(self, spec):
        self.quota[spec.owner] = spec
        if spec.owner not in self.usage:
            self.usage[spec.owner] = 0

    def account(self, owner, increment):
        self.usage[owner] += increment
        self.check_quota(owner)

    def check_quota(self, owner):
        if owner not in self.quota:
            return
        quota = self.quota[owner]
        usage = self.usage[owner]
        ratio = usage / quota.limit
        if ratio >= 1:
            self.emit(owner, Level.CRITICAL)
        elif ratio >= quota.warn:
            self.emit(owner, Level.WARNING)

    def emit(self, owner, severity):
        publish(owner, severity)
"""
        question = "Find quota registration, usage accumulation, and severity selection as one path."
        self.snapshot({"service.py": source})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["ServiceMonitor.register_quota", "ServiceMonitor.account", "ServiceMonitor.check_quota"])
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            source.replace("self.check_quota(owner)", "self.check_quota(other)"),
            source.replace("self.usage[spec.owner] = 0", "self.unrelated[spec.owner] = 0"),
            source.replace("usage = self.usage[owner]", "usage = self.other[owner]"),
            source.replace("Level.WARNING", "Level.CRITICAL"),
            source.replace("elif ratio >= quota.warn:", "elif quota.limit >= quota.warn:"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                self.snapshot({"service.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_file_bound_no_retention_question_detects_linked_record_buffer(self):
        source = """
import json

def validate_jsonl_document(path):
    decoded = []
    with path.open() as stream:
        for line in stream:
            row = json.loads(line)
            decoded.append(row)
    return validate_all(decoded)
"""
        question = "Find the streaming JSONL validator that never retains decoded records in memory: reports/checks.py."
        self.snapshot({"project/reports/checks.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIn("retains decoded records in a list", result["reason"])
        self.assertEqual(result["excerpts"], [])

        self.snapshot({"other/reports/checks.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIn("ambiguous", result["reason"])
        self.assertEqual(result["excerpts"], [])

    def test_failed_trial_test_requires_same_receiver_and_observed_terminal_state(self):
        implementation = """
class ServiceCircuit:
    def note_failure(self, error):
        self._state = "open"

    def admit_trial(self):
        self._state = "half_open"

    @property
    def state(self):
        return self._state
"""
        test = """
from circuit import ServiceCircuit

def test_half_open_trial_failure():
    circuit = ServiceCircuit()
    circuit.note_failure(ValueError())
    circuit.admit_trial()
    circuit.note_failure(ValueError())
    assert circuit.state == "open"
"""
        question = "Locate the test for reopening a circuit after a failed half-open trial."
        self.snapshot({"circuit.py": implementation, "tests/test_circuit.py": test})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["test_half_open_trial_failure"])
        self.assertEqual(result["excerpts"][0]["role"], "test")
        self.assertFalse(result["test_relationship_verified"])

        variants = (
            (implementation.replace('"half_open"', '"closed"'), test),
            (implementation, test.replace('assert circuit.state == "open"', 'assert circuit.state == "half_open"')),
            (implementation, test.replace("    circuit.admit_trial()", "    other.admit_trial()")),
            (implementation, test.replace("    circuit.admit_trial()\n", "")),
        )
        for source, fixture in variants:
            with self.subTest(source=source, fixture=fixture):
                self.snapshot({"circuit.py": source, "tests/test_circuit.py": fixture})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_jsonl_blanks_and_syntax_diagnostic_share_physical_input(self):
        reader = """
import json

def validate_jsonl(path):
    with open(path, encoding="utf-8") as handle:
        for physical, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                raise ValueError(f"line {physical}: invalid JSON")
"""
        question = "For JSON Lines, do parsing errors report original line numbers when blank lines are skipped?"
        self.snapshot({"reader.py": reader})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["validate_jsonl"])
        passage = result["excerpts"][0]["text"]
        for statement in ("if not line:", "continue", "json.loads(line)", "{physical}"):
            self.assertIn(statement, passage)
        self.assertFalse(result["test_relationship_verified"])
        self.assertFalse(result["runtime_verified"])

        variants = (
            reader.replace("start=1", "start=0"),
            reader.replace("{physical}", "{logical}"),
            reader.replace("json.loads(line)", "json.loads(other)"),
            reader.replace("                continue", "                pass"),
            reader.replace("import json", "import other as json"),
            reader.replace('open(path,', 'adapter.open(path,'),
            reader.replace('raise ValueError(f"line {physical}: invalid JSON")',
                           'raise ValueError(ignore(f"line {physical}: invalid JSON"))'),
        )
        for variant in variants:
            with self.subTest(source=variant):
                self.snapshot({"reader.py": variant})
                self.assertEqual(self.query(question)["status"], "insufficient_evidence")

    def test_named_error_resolves_alias_and_rejects_shadow_and_comments(self):
        self.snapshot({
            "types_api.py": "class DispatchError(Exception):\n    pass\n",
            "submit.py": """
from types_api import DispatchError as Problem

def submit(item):
    if not item:
        raise Problem("missing item")
""",
            "other.py": """
from types_api import DispatchError

def decoy(DispatchError):
    raise DispatchError("shadowed")

def documented():
    # raise DispatchError("doc only")
    pass
""",
        })
        result = self.query("Which function raises DispatchError?")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["submit"])
        self.assertFalse(result["test_relationship_verified"])
        self.assertFalse(result["runtime_verified"])

    def test_named_return_type_reaches_the_producer(self):
        self.snapshot({
            "api.py": """
class QueueReport:
    pass

def summarize(queue):
    return QueueReport()

def doc():
    return "QueueReport"
""",
        })
        result = self.query("Which function returns QueueReport?")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["summarize"])
        self.assertFalse(result["runtime_verified"])

    def test_state_group_requires_validation_before_mutation(self):
        src = """
class CursorQueue:
    def snapshot(self):
        return dict(position=self.position)

    def check(self, incoming):
        expected = self.snapshot()
        if set(incoming) != set(expected):
            raise ValueError("bad shape")

    def resume(self, incoming):
        self.check(incoming)
        self.position = incoming["position"]
"""
        question = "Show the saved queue state and validation before restoring it."
        self.snapshot({"queue_api.py": src})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["CursorQueue.snapshot", "CursorQueue.check", "CursorQueue.resume"])
        self.assertFalse(result["test_relationship_verified"])
        self.snapshot({"queue_api.py": src.replace(
            '        self.check(incoming)\n        self.position = incoming["position"]',
            '        self.position = incoming["position"]\n        self.check(incoming)',
        )})
        result = self.query(question)
        self.assertEqual(result["excerpts"], [])

    def test_restore_wrapper_cannot_support_a_change_its_validator_rejects(self):
        source = """class CursorQueue:
    def snapshot(self):
        return dict(shard_count=self.shard_count, position=self.position)

    def check(self, incoming):
        expected = self.snapshot()
        if any(incoming[key] != value for key, value in expected.items() if key != "position"):
            raise ValueError("layout differs")

    def restore(self, incoming):
        self.check(incoming)
        self.position = incoming["position"]
"""
        question = "Find CursorQueue support for changing shard_count while restoring its saved state."
        self.snapshot({"queue.py": source})
        result = self.query(question)
        self.assertEqual(result["status"], "insufficient_evidence", result)
        self.assertEqual([p["symbol"] for p in result["excerpts"]],
                         ["CursorQueue.snapshot", "CursorQueue.check", "CursorQueue.restore"])
        self.assertTrue(all(p["role"] == "corrective_context" for p in result["excerpts"]))
        self.assertEqual(self.query(question, scope="other")["excerpts"], [])
        self.assertEqual(self.query(question, max_bytes=1024)["status"], "insufficient_evidence")

        direct = source.replace(
            'any(incoming[key] != value for key, value in expected.items() if key != "position")',
            'incoming["shard_count"] != expected["shard_count"]',
        )
        self.snapshot({"queue.py": direct})
        self.assertEqual(self.query(question)["status"], "insufficient_evidence")
        for changed in (
            source.replace('key != "position"', 'key != "shard_count"'),
            direct.replace('incoming["shard_count"] !=', 'incoming["shard_count"] =='),
            "any = custom\n" + source,
            source.replace("    def snapshot", "    def __init__(self):\n        self.check = fallback\n\n    def snapshot"),
        ):
            with self.subTest(source=changed):
                self.snapshot({"queue.py": changed})
                result = self.query(question)
                self.assertFalse(any(p["role"] == "corrective_context" for p in result["excerpts"]))

    def test_ordered_update_selects_caller_and_retains_both_statements(self):
        self.snapshot({"ledger.py": """
class BudgetLedger:
    def record_cost(self, project, charge):
        self.balance[project] += charge
        self.check_budget(project)

    def check_budget(self, project):
        if self.balance[project] > self.budget:
            raise ValueError("budget exceeded")

    def reversed_cost(self, project, charge):
        self.check_budget(project)
        self.balance[project] += charge
"""})
        result = self.query(
            "Where does BudgetLedger accumulate a project charge before checking its budget?"
        )
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["BudgetLedger.record_cost"])
        excerpt = result["excerpts"][0]["text"]
        self.assertLess(excerpt.index("+= charge"), excerpt.index("self.check_budget"))
        self.assertFalse(result["test_relationship_verified"])

    def test_ordered_update_abstains_on_reversed_sequence(self):
        self.snapshot({"ledger.py": """
class BudgetLedger:
    def record_charge(self, project, charge):
        self.check_budget(project)
        self.balance[project] += charge

    def check_budget(self, project):
        if self.balance[project] > self.budget:
            raise ValueError("budget exceeded")
"""})
        result = self.query(
            "Where does BudgetLedger accumulate a project charge before checking its budget?"
        )
        self.assertEqual((result["status"], result["excerpts"]), ("insufficient_evidence", []))

    def test_explicit_file_lookup_does_not_substitute_another_file(self):
        self.snapshot({
            "pkg/alpha.py": "def bind_address(target):\n    return target.bind()\n",
            "pkg/beta.py": "def report_address(target):\n    return target.address\n",
        })
        wrong = self.query("Show the function bind_address from pkg/beta.py.")
        self.assertEqual((wrong["status"], wrong["excerpts"]), ("insufficient_evidence", []))
        right = self.query("Show the function bind_address from pkg/alpha.py.")
        self.assertEqual([(h["path"], h["symbol"]) for h in right["excerpts"]],
                         [("pkg/alpha.py", "bind_address")])

    def test_requesting_source_and_test_rejects_implementation_only(self):
        self.snapshot({"engine.py": "def restore_archive(payload):\n    return payload\n"})
        result = self.query("Show restore_archive implementation and test source.")
        self.assertEqual((result["status"], result["excerpts"]), ("insufficient_evidence", []))

    def test_index_preflight_skips_large_file_with_unrelated_executable_terms(self):
        from unittest.mock import patch
        from nexa_code.prepared_source import PreparedQuery

        self.snapshot({
            "state.py": "def read_state(data):\n    return data['target_key']\n",
            "large.py": (
                "#" + "x" * 65536 + "\n"
                "def read_other_target(data):\n    return data['other']\n"
            ),
        })
        prepared = []
        original = PreparedQuery.prepare

        def record(query, paths):
            paths = tuple(paths)
            prepared.extend(paths)
            return original(query, paths)

        with patch.object(PreparedQuery, "prepare", record):
            result = self.query("How is `target_key` read?")
        self.assertIn("state.py", prepared)
        self.assertNotIn("large.py", prepared)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["read_state"])

    def test_test_source_keeps_parameterization_with_assertion(self):
        self.snapshot({"tests/test_engine.py": """
import pytest

@pytest.mark.parametrize("mode", ["fast", "exact"])
def test_normalize_mode(mode):
    assert normalize_mode(mode) == mode
"""})
        result = self.query("Find test source containing normalize_mode.")
        self.assertEqual(result["status"], "source_evidence")
        hit = result["excerpts"][0]
        self.assertIn('@pytest.mark.parametrize("mode", ["fast", "exact"])', hit["text"])
        self.assertIn("assert normalize_mode", hit["text"])
        self.assertFalse(hit["context_truncated"])
        self.assertFalse(result["test_relationship_verified"])

    def test_synchronous_test_query_excludes_coroutine_scenario(self):
        self.snapshot({"tests/test_retry.py": """
def test_async_retry_decorator_returns_wrapped_function_result():
    async def task():
        return 42
    assert run(async_retry_decorator(task)()) == 42

def test_retry_decorator_returns_wrapped_function_result():
    def task():
        return 42
    assert retry_decorator(task)() == 42
"""})
        result = self.query("Which test checks that the synchronous retry decorator returns its wrapped function result?")
        self.assertEqual([h["symbol"] for h in result["excerpts"]],
                         ["test_retry_decorator_returns_wrapped_function_result"])
        self.assertFalse(result["test_relationship_verified"])

    def test_absent_subject_terms_abstain_before_candidate_ranking(self):
        from unittest.mock import patch

        self.snapshot({"engine.py": "def read_record(data):\n    return data\n"})
        with patch("nexa_code.source_search.ranked_candidates", side_effect=AssertionError("ranked")):
            result = self.query("How does the quasarwalrus dragoncloud read records?")
        self.assertEqual((result["status"], result["excerpts"]), ("insufficient_evidence", []))

    def test_decorator_discovery_prioritizes_asserted_decorated_function(self):
        from unittest.mock import patch

        self.snapshot({"tests/test_retry.py": """
def test_synchronous_retry_decorator_returns_wrapped_function_result():
    assert retry_call(lambda: 42) == 42

def test_decorated():
    @retry
    def task():
        return 42
    assert task() == 42
"""})
        question = "Which test checks that the synchronous retry decorator returns its wrapped function result?"
        result = self.query(question)
        self.assertEqual([h["symbol"] for h in result["excerpts"]], ["test_decorated"])
        self.assertFalse(result["test_relationship_verified"])
        with patch("nexa_code.source_search.selective_match", return_value='"absentterm"') as narrowed:
            self.assertEqual(self.query(question), result)
        narrowed.assert_called_once()

    def test_test_discovery_binds_attempt_count_to_assertion(self):
        self.snapshot({"tests/test_retry.py": """
def test_retry_exceptions_two_attempts():
    def boom():
        counter["n"] += 1
        raise KeyError("stop")
    policy = Policy(retry_exceptions=(ValueError,))
    counter = {"n": 0}
    run(boom, policy=policy)
    assert counter["n"] == 2

def test_stops_immediately():
    def boom():
        counter["n"] += 1
        raise KeyError("stop")
    policy = Policy(retry_exceptions=(ValueError,))
    counter = {"n": 0}
    run(boom, policy=policy)
    assert counter["n"] == 1
"""})
        result = self.query("Which test ensures an exception outside retry_exceptions is attempted only once?")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["test_stops_immediately"])
        self.assertFalse(result["test_relationship_verified"])

    def test_where_config_is_exercised_matches_exception_and_budget(self):
        self.snapshot({
            "engine.py": "def retries(policy):\n    return policy.give_up_exceptions\n",
            "tests/test_retry.py": """
def test_give_up_exceptions_smaller_budget():
    def boom():
        counter["n"] += 1
        raise RuntimeError("stop")
    policy = Policy(give_up_exceptions=(RuntimeError,), max_attempts=2)
    counter = {"n": 0}
    run(boom, policy=policy)
    assert counter["n"] == 1

def test_correct_policy():
    def boom():
        counter["n"] += 1
        raise RuntimeError("stop")
    policy = Policy(give_up_exceptions=(RuntimeError,), max_attempts=5)
    counter = {"n": 0}
    run(boom, policy=policy)
    assert counter["n"] == 1
""",
        })
        result = self.query("Where is give_up_exceptions exercised with a RuntimeError and a five-attempt budget?")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["test_correct_policy"])
        self.assertFalse(result["test_relationship_verified"])

    def test_environment_registration_and_dispatch_share_the_same_collection(self):
        source = """import os as environment

class Webhook:
    pass

class Publisher:
    def __init__(self):
        self.sinks = []
        address = environment.getenv("WEBHOOK_ADDRESS")
        if address:
            self.sinks.append(Webhook(address))

    def dispatch(self, notice):
        for sink in self.sinks:
            try:
                sink.send(notice)
            except Exception as failure:
                log(failure)
"""
        question = "Show the environment-based webhook registration and per-sink error handling during dispatch."
        self.snapshot({"publisher.py": source})
        result = self.query(question)
        self.assertEqual([e["symbol"] for e in result["excerpts"]],
                         ["Publisher.__init__", "Publisher.dispatch"], result)
        self.assertFalse(result["test_relationship_verified"])
        for changed in (
            source.replace("for sink in self.sinks", "for sink in self.other"),
            source.replace("                log(failure)", "                return"),
            source.replace("        for sink in self.sinks:\n            try:",
                           "        try:\n            for sink in self.sinks:").replace(
                               "            except Exception as failure:\n                log(failure)",
                               "        except Exception as failure:\n            log(failure)"),
        ):
            self.snapshot({"publisher.py": changed})
            result = self.query(question)
            self.assertEqual((result["status"], result["excerpts"]), ("insufficient_evidence", []))

    def test_missing_key_question_distinguishes_presence_from_nullness(self):
        template = """def missing_required_keys(record, required_keys):
    missing = [key for key in required_keys if {predicate}]
    return missing

def empty_values(record):
    return [value for value in record.values() if value is None]
"""
        question = "Does a record with a required key whose value is None count as missing?"
        for predicate in ("key not in record", "record.get(key) is None"):
            self.snapshot({"schema.py": template.format(predicate=predicate)})
            result = self.query(question)
            self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["missing_required_keys"], result)
            self.assertIn(predicate, result["excerpts"][0]["text"])
            self.assertFalse(result["test_relationship_verified"])
            paraphrase = self.query("Is a required field set to null treated as missing?")
            self.assertEqual(paraphrase, result)

        self.snapshot({"schema.py": template.format(predicate="record.get(key) == 0")})
        result = self.query(question)
        self.assertEqual((result["status"], result["excerpts"]), ("insufficient_evidence", []))

    def test_conditioned_return_checks_earlier_branches_and_binds_each_field(self):
        source = """class Plan:
    mode: str
    format: str

def load_descriptors(*, reference=None, config_path=None):
    config_path = Path(config_path) if config_path else None
    if config_path and config_path.exists():
        return Plan(name="file", mode="external", format="json")
    if reference is not None:
        return Plan(name=reference, mode="local", format="text")
    raise ValueError("need a file or reference")
"""
        question = "With only a descriptor reference and no files, what mode/format does descriptor loading choose?"
        self.snapshot({"descriptor.py": source})
        result = self.query(question)
        self.assertEqual([h["symbol"] for h in result["excerpts"]], ["load_descriptors"], result)
        self.assertIn('mode="local", format="text"', result["excerpts"][0]["text"])
        self.assertFalse(result["test_relationship_verified"])

        self.snapshot({"descriptor.py": source.replace("config_path=None", 'config_path="default.json"')})
        blocked = self.query(question)
        self.assertEqual((blocked["status"], blocked["excerpts"]), ("insufficient_evidence", []))

    def test_constructor_request_includes_the_validator_bound_to_its_field(self):
        source = """def archive_signature(record):
    if not record:
        raise ValueError("missing archive signature")
    return record["signature"]

def unrelated_signature(record):
    if not record:
        raise ValueError("missing unrelated signature")
    return record

class IndexCatalog:
    def __init__(self, archive, settings):
        self.signature = archive_signature(archive)
        self.settings = settings
"""
        self.snapshot({"catalog.py": source})
        question = "Find archive signature validation and the catalog constructor that captures that signature and settings."
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["archive_signature", "IndexCatalog.__init__"], result)
        self.assertFalse(result["test_relationship_verified"])
        missing = self.query(question.replace("and settings", "and remote credentials"))
        self.assertEqual((missing["status"], missing["excerpts"]), ("insufficient_evidence", []))

        self.snapshot({"catalog.py": source.replace("self.signature = archive_signature(archive)", "archive_signature(archive)")})
        result = self.query(question)
        self.assertEqual((result["status"], result["excerpts"]), ("insufficient_evidence", []))

    def test_paired_codec_request_keeps_encoder_writer_and_reconstructor(self):
        model = """import json as codec

class Entry:
    metadata: dict

class InventoryStore:
    def to_json(self):
        return codec.dumps({"records": self.records})

    def save(self, path):
        path.write_text(self.to_json())

    @classmethod
    def load(cls, path):
        data = codec.loads(path.read_text())
        store = cls()
        store.records = {row["id"]: Entry(**row) for row in data["records"]}
        return store

    def fake_load(self, path, codec):
        return codec.loads(path.read_text())
"""
        self.snapshot({"inventory.py": model})
        question = "Find the inventory JSON serializer and deserializer, including record reconstruction."
        result = self.query(question)
        self.assertEqual([h["symbol"] for h in result["excerpts"]],
                         ["InventoryStore.to_json", "InventoryStore.save", "InventoryStore.load"], result)
        self.assertIn("Entry(**row)", result["excerpts"][-1]["text"])
        self.assertFalse(result["test_relationship_verified"])
        with_metadata = self.query(question.replace("record reconstruction", "record metadata reconstruction"))
        self.assertEqual([h["symbol"] for h in with_metadata["excerpts"]],
                         ["InventoryStore.to_json", "InventoryStore.save", "InventoryStore.load", "Entry"])
        unsupported = self.query(question.replace("record reconstruction", "encrypted credential reconstruction"))
        self.assertEqual((unsupported["status"], unsupported["excerpts"]), ("insufficient_evidence", []))

        self.snapshot({"inventory.py": model.replace("data = codec.loads(path.read_text())", "data = unrelated(path)")})
        result = self.query(question)
        self.assertEqual((result["status"], result["excerpts"]), ("insufficient_evidence", []))

    def test_enum_values_and_consumer_follow_the_annotated_field(self):
        source = """from enum import Enum as Choices
from dataclasses import dataclass

class UnrelatedPriority(Choices):
    LOW = "wrong"

class JobPriority(Choices):
    LOW = "low"
    HIGH = "high"

@dataclass
class Job:
    priority: JobPriority

class AuditWriter:
    def emit(self, job: Job):
        log(job.priority.value)
"""
        self.snapshot({"jobs.py": source})
        question = "Show job priority values and how AuditWriter converts them to log messages."
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["AuditWriter.emit", "Job.priority", "JobPriority"], result)
        self.assertTrue(result["excerpts"][0]["text"].startswith("class AuditWriter:\n"))
        self.assertEqual(result["excerpts"][0]["anchor_line"], source.splitlines().index("    def emit(self, job: Job):") + 1)
        self.assertFalse(result["test_relationship_verified"])
        self.assertIn('HIGH = "high"', result["excerpts"][-1]["text"])

        self.snapshot({"jobs.py": source.replace("priority: JobPriority", "priority: UnrelatedPriority")})
        result = self.query(question)
        self.assertNotIn("JobPriority", [hit["symbol"] for hit in result["excerpts"]])

    def test_owner_context_yields_to_required_helper_evidence(self):
        source = (
            "def _digest(payload):\n    return sha256(canonical_bytes(payload)).hexdigest()\n\n"
            "class SnapshotBundle:\n"
            "    \"\"\"" + "details " * 170 + "\"\"\"\n"
            "    def content_identity(self):\n        return _digest(self.payload)\n"
        )
        self.snapshot({"identity.py": source})
        question = "Find content_identity and its canonical digest helper."
        wide = self.query(question)
        narrow = self.query(question, max_bytes=1100)
        for result in (wide, narrow):
            self.assertEqual(result["status"], "source_evidence", result)
            self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                             ["SnapshotBundle.content_identity", "_digest"])
        self.assertIn("class SnapshotBundle:", wide["excerpts"][0]["text"])
        self.assertNotIn("class SnapshotBundle:", narrow["excerpts"][0]["text"])
        self.assertEqual(wide["excerpts"][0]["anchor_line"], narrow["excerpts"][0]["anchor_line"])

    def test_explicit_helper_request_keeps_bound_caller_and_helper(self):
        self.snapshot({"identity.py": """
def _digest(payload):
    return sha256(canonical_bytes(payload)).hexdigest()

class SnapshotBundle:
    def content_identity(self):
        return _digest(self.payload)

def canonical_digest_unrelated(payload):
    return sha256(payload).hexdigest()
"""})
        result = self.query("Find content_identity and its canonical digest helper.")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["SnapshotBundle.content_identity", "_digest"])
        self.assertFalse(result["test_relationship_verified"])

    def test_helper_context_does_not_follow_rebound_name(self):
        self.snapshot({"identity.py": """
def _digest(payload):
    return sha256(canonical_bytes(payload)).hexdigest()

class SnapshotBundle:
    def content_identity(self):
        _digest = self.replacement
        return _digest(self.payload)
"""})
        result = self.query("Find content_identity and its canonical digest helper.")
        self.assertNotIn("_digest", [hit["symbol"] for hit in result["excerpts"]])

    def test_same_receiver_trace_follows_declared_helper_without_claiming_dispatch(self):
        source = """class Publisher:
    def publish_envelope(self, reader, writer):
        envelope = reader.parse_envelope()
        destination = self._target_path(envelope)
        writer.publish(destination)

    def _target_path(self, envelope):
        return self.directory / envelope.identifier
"""
        question = "Trace an envelope from parsing through its target path to publishing."
        self.snapshot({"envelopes.py": source})
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["Publisher.publish_envelope", "Publisher._target_path"], result)
        self.assertIn("requested static relation", result["reason"])
        self.assertFalse(result["runtime_verified"] or result["test_relationship_verified"])
        for changed in (
            source.replace("        destination =", "        self._target_path = replacement\n        destination ="),
            source.replace("        destination =", "        return\n        destination ="),
            source.replace("class Publisher:", "class Publisher(Base):"),
            source + "\nPublisher._target_path = replacement\n",
        ):
            with self.subTest(source=changed):
                self.snapshot({"envelopes.py": changed})
                result = self.query(question)
                self.assertNotIn("requested static relation", result["reason"], result)

    def test_trace_follows_unique_module_receivers_and_their_argument_roles(self):
        source = """class Registry:
    def __init__(self):
        self.items = {}
        self.edges = []

    def add_item(self, identifier):
        self.items[identifier] = identifier

    def add_edge(self, origin, target, kind):
        self.edges.append((origin, target, kind))

    def sync(self):
        return list(self.items)

_REGISTRY = Registry()

def record_route(origin, target, relation):
    _REGISTRY.add_item(origin)
    _REGISTRY.add_item(target)
    _REGISTRY.add_edge(origin, target, relation)
    _REGISTRY.sync()
"""
        self.snapshot({"registry.py": source})
        question = "Trace record_route through creation of items and recording a directed relation."
        result = self.query(question)
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]],
                         ["record_route", "_REGISTRY", "Registry.add_item", "Registry.add_edge"], result)
        self.assertFalse(result["test_relationship_verified"])
        for suffix in ("\n_REGISTRY = replacement\n", "\n_REGISTRY.add_edge = replacement\n"):
            self.snapshot({"registry.py": source + suffix})
            result = self.query(question)
            self.assertNotIn("Registry.add_edge", [hit["symbol"] for hit in result["excerpts"]])
