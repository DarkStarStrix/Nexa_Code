"""Bounded concurrency for a development throughput phase.

Call once for answers, verify and seal them outside the runner, then call
again with separate blind workers. These timings cannot qualify a serial trial.
Worker contexts own isolation, timeouts and durable receipts. Threads share
process state, so workers must not switch environment variables or cwd.
"""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError, Lock
from time import monotonic_ns


def run_phase(jobs, open_worker, *, workers=4):
    """Claim jobs in list order as lanes become available, without retries.

    Each zero-based lane opens one context yielding a callable. Claims are FIFO.
    Completion order may vary. Times cover each call including scheduling delays,
    excluding worker setup and teardown. On failure stop making claims, wait
    for active calls and cleanup, then propagate the error(s).
    """
    if type(workers) is not int or not 1 <= workers <= 4:
        raise ValueError("Expected one to four workers")
    if not isinstance(jobs, list) or not jobs:
        raise ValueError("Expected a nonempty list of job IDs")
    order = tuple(jobs)
    if len(set(order)) != len(order):
        raise ValueError("Duplicate job ID")

    lanes = min(workers, len(order))
    ready = Barrier(lanes)
    lock = Lock()
    pending = deque(order)
    completed = {}
    failures = []

    def stop(exc):
        with lock:
            # An exception can propagate through both sides of __exit__.
            if all(exc is not prior for prior in failures):
                failures.append(exc)
        ready.abort()

    def dispatch(lane, worker):
        if not callable(worker):
            raise TypeError("Expected a callable worker")
        try:
            ready.wait()
        except BrokenBarrierError:
            return  # Another lane or the coordinator failed during setup.
        while True:
            with lock:
                if failures or not pending:
                    return
                job = pending.popleft()
                started = monotonic_ns()
            result = worker(job)
            ended = monotonic_ns()
            with lock:
                completed[job] = dict(
                    lane=lane, started_ns=started, ended_ns=ended, result=result
                )

    def run_lane(lane):
        try:
            with open_worker(lane) as worker:
                try:
                    dispatch(lane, worker)
                except BaseException as exc:
                    # Stop before a slow, suppressing or failing context exit.
                    stop(exc)
                    raise
        except BaseException as exc:
            stop(exc)

    with ThreadPoolExecutor(max_workers=lanes) as pool:
        try:
            futures = [pool.submit(run_lane, lane) for lane in range(lanes)]
            for future in futures:
                future.result()
        except BaseException as exc:
            # Release the startup barrier even if not all lanes were submitted.
            stop(exc)

    if len(failures) == 1:
        raise failures[0]
    if failures:
        raise BaseExceptionGroup("Throughput phase failed", failures)
    return {job: completed[job] for job in order}
