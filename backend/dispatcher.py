"""Single decision point turning queued articles into one-off analysis jobs.

Runs as a SMALL continuous job. It exists so the x509 client certificate never
lives in the internet-facing webservice: the web tier only writes queue rows,
and this process -- which accepts no inbound traffic -- is the only thing that
talks to the Toolforge jobs API.

Being the single spawner also removes a race the web-tier design had: two
gunicorn workers could both check the concurrency ceiling and both spawn,
exceeding it. One dispatcher means one decision point.

Deliberately does NOT import the analysis stack (runner/analysis/bs4): its
memory reservation is sized to a poll loop (~30Mi RSS), not to an analysis.
A test enforces this.
"""
from __future__ import annotations

import sys
import time

import config
import jobsapi
from cache import Cache

# How often the queue is checked. Cheap (one indexed SELECT), so latency from
# click to job spawn is a few seconds at most.
POLL_SECONDS = 3
# Stale-row recovery cadence and threshold (same semantics as the old worker).
STALE_SWEEP_SECONDS = 60
STALE_MINUTES = 10


def log(msg):
    print(msg, flush=True)


def tick(cache, spawn=None, running_jobs=None, cap=None):
    """One scheduling pass. Returns how many jobs were started.

    Conservative on uncertainty: if the number of in-flight jobs cannot be
    determined, spawn nothing and let the next tick retry -- over-spawning is
    the failure mode that multiplies load on external services.
    """
    spawn = spawn or jobsapi.spawn_analysis
    running_jobs = running_jobs or jobsapi.running_analysis_jobs
    cap = cap or jobsapi.MAX_CONCURRENT_JOBS

    pending = cache.pending_urls(limit=cap)
    if not pending:
        return 0

    in_flight = running_jobs()
    if in_flight < 0:
        log("cannot determine in-flight jobs; skipping this tick")
        return 0

    slots = cap - in_flight
    started = 0
    for url in pending[:max(0, slots)]:
        ok, detail = spawn(url, check_capacity=False)
        log(f"spawn {url}: {detail}")
        if ok:
            started += 1
    return started


def main():
    if not jobsapi.available():
        # Crash loudly; kubernetes restarts us with backoff, and the reason
        # (usually a missing mount) is visible in the logs.
        log(f"FATAL: jobs API unavailable: {jobsapi.unavailable_reason()}")
        sys.exit(1)

    conn = config.connect()
    cache = Cache(conn)
    log(f"Dispatcher started (cap {jobsapi.MAX_CONCURRENT_JOBS} concurrent jobs)")

    last_sweep = 0.0
    while True:
        try:
            # The pool sits idle for long stretches; survive MariaDB's timeout.
            conn.ping(reconnect=True)

            now = time.monotonic()
            if now - last_sweep > STALE_SWEEP_SECONDS:
                requeued, failed = cache.requeue_stale_running(STALE_MINUTES)
                if requeued:
                    log(f"Requeued {requeued} stale running row(s)")
                if failed:
                    log(f"Marked {failed} exhausted row(s) as failed")
                last_sweep = now

            tick(cache)
        except Exception as exc:
            log(f"tick failed: {exc}")
            try:
                conn.close()
            except Exception:
                pass
            time.sleep(5)
            try:
                conn = config.connect()
                cache = Cache(conn)
            except Exception as reconnect_exc:
                log(f"reconnect failed: {reconnect_exc}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
