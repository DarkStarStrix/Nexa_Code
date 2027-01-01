"""Synthetic phase schedules synchronized by events, without model calls."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, Event, get_ident
import unittest
from unittest.mock import Mock, patch

from benchmarks.audit.parallel import run_phase


class PhaseTest(unittest.TestCase):
    def test_reject_invalid_inputs_before_opening_workers(self):
        factory = Mock()
        for jobs in ([], ["same", "same"], ("a", "b"), "ab", {"a", "b"}):
            with self.subTest(jobs=jobs), self.assertRaises(ValueError):
                run_phase(jobs, factory)
        with self.assertRaises(TypeError):
            run_phase([[]], factory)
        for n in (0, -1, 5, 1.5, True):
            with self.subTest(workers=n), self.assertRaises(ValueError):
                run_phase(["a"], factory, workers=n)
        factory.assert_not_called()

    def test_ordered_results_and_separate_phase_contexts(self):
        log = []
        payload = object()

        @contextmanager
        def worker(lane):
            log.append(("open", lane))

            def process(job):
                log.append(("job", job))
                return payload

            yield process
            log.append(("close", lane))

        with patch("benchmarks.audit.parallel.monotonic_ns", side_effect=range(6)):
            answers = run_phase([None, ("opaque", 1)], worker, workers=1)
            grades = run_phase([None], worker)
        self.assertEqual(list(answers), [None, ("opaque", 1)])
        self.assertEqual(
            answers[None], dict(lane=0, started_ns=0, ended_ns=1, result=payload)
        )
        self.assertEqual(
            grades[None], dict(lane=0, started_ns=4, ended_ns=5, result=payload)
        )
        self.assertEqual(
            log,
            [
                ("open", 0),
                ("job", None),
                ("job", ("opaque", 1)),
                ("close", 0),
                ("open", 0),
                ("job", None),
                ("close", 0),
            ],
        )

    def test_four_isolated_lanes_reuse_context_for_two_waves(self):
        rendezvous = Barrier(4, timeout=5)
        opened, closed = [], []

        @contextmanager
        def worker(lane):
            owner = get_ident()
            opened.append((lane, owner))

            def process(job):
                self.assertEqual(get_ident(), owner)
                rendezvous.wait()
                return job

            yield process
            closed.append((lane, get_ident()))

        jobs = list(range(8))
        results = run_phase(jobs, worker)
        self.assertCountEqual(opened, closed)
        self.assertEqual(len({owner for _, owner in opened}), 4)
        self.assertCountEqual([lane for lane, _ in opened], range(4))
        for wave in (jobs[:4], jobs[4:]):
            self.assertCountEqual([results[j]["lane"] for j in wave], range(4))
        self.assertEqual([row["result"] for row in results.values()], jobs)
        self.assertTrue(all(r["started_ns"] <= r["ended_ns"] for r in results.values()))

    def test_free_lane_takes_all_remaining_jobs(self):
        done = Event()

        @contextmanager
        def worker(lane):
            def process(job):
                if job == 0:
                    self.assertTrue(done.wait(5))
                elif job == 5:
                    done.set()

            yield process

        results = run_phase(list(range(6)), worker, workers=2)
        other = 1 - results[0]["lane"]
        self.assertEqual([results[j]["lane"] for j in range(1, 6)], [other] * 5)

    def test_setup_failure_releases_other_lanes_without_dispatch(self):
        process, closed = Mock(), []

        @contextmanager
        def worker(lane):
            if lane == 1:
                raise RuntimeError("setup")
            try:
                yield process
            finally:
                closed.append(lane)

        with self.assertRaisesRegex(RuntimeError, "setup"):
            run_phase([0, 1, 2], worker)
        process.assert_not_called()
        self.assertCountEqual(closed, [0, 2])

    def test_interrupted_submission_cleans_up_open_lane(self):
        opened, closed = Event(), Event()
        submit = ThreadPoolExecutor.submit
        process = Mock()

        def interrupt(pool, fn, lane):
            if lane == 0:
                return submit(pool, fn, lane)
            self.assertTrue(opened.wait(5))
            raise KeyboardInterrupt

        @contextmanager
        def worker(lane):
            opened.set()
            yield process
            closed.set()

        with patch.object(ThreadPoolExecutor, "submit", interrupt):
            with self.assertRaises(KeyboardInterrupt):
                run_phase([0, 1], worker)
        self.assertTrue(closed.is_set())
        process.assert_not_called()

    def test_suppressed_failure_stops_dispatch_and_drains_active_work(self):
        both_active = Barrier(2, timeout=5)
        exiting, finished = Event(), Event()
        seen, closed = [], []

        @contextmanager
        def worker(lane):
            def process(job):
                seen.append(job)
                self.assertIn(job, (0, 1))
                both_active.wait()
                if job == 0:
                    raise RuntimeError("answer failed")
                self.assertTrue(exiting.wait(5))
                finished.set()

            try:
                yield process
            except RuntimeError:
                exiting.set()  # Deliberately suppress the worker exception.
            finally:
                closed.append(lane)

        with self.assertRaisesRegex(RuntimeError, "answer failed"):
            run_phase([0, 1, 2, 3], worker, workers=2)
        self.assertTrue(finished.is_set())
        self.assertCountEqual(closed, [0, 1])
        self.assertCountEqual(seen, [0, 1])

    def test_cleanup_failure_does_not_replace_job_failure(self):
        @contextmanager
        def worker(lane):
            def fail(job):
                raise ValueError("job")

            try:
                yield fail
            finally:
                raise RuntimeError("cleanup")

        with self.assertRaises(ExceptionGroup) as caught:
            run_phase([0], worker)
        self.assertEqual(
            [str(e) for e in caught.exception.exceptions], ["job", "cleanup"]
        )
