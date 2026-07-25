"""The dispatcher is the single point that turns queue rows into jobs.

It exists for a security reason: the x509 certificate that can create jobs is
a non-revocable, full-namespace credential, and must not live in the
internet-facing webservice. It also serialises the concurrency decision that
the web-tier design raced on.
"""
import pathlib

import dispatcher


class FakeCache:
    def __init__(self, pending):
        self._pending = pending

    def pending_urls(self, limit=10):
        return self._pending[:limit]


def test_spawns_one_job_per_pending_article_up_to_the_cap():
    spawned = []
    n = dispatcher.tick(
        FakeCache(["u1", "u2", "u3", "u4", "u5", "u6"]),
        spawn=lambda u, check_capacity: (spawned.append(u), (True, "ok"))[1],
        running_jobs=lambda: 1,
        cap=4,
    )
    # cap 4, 1 already in flight -> 3 slots.
    assert n == 3
    assert spawned == ["u1", "u2", "u3"]


def test_spawns_nothing_when_queue_is_empty():
    n = dispatcher.tick(
        FakeCache([]),
        spawn=lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not spawn")),
        running_jobs=lambda: 0,
        cap=4,
    )
    assert n == 0


def test_unknown_in_flight_count_spawns_nothing():
    """Over-spawning multiplies the load every external service sees, so
    uncertainty must fail closed, not open."""
    n = dispatcher.tick(
        FakeCache(["u1"]),
        spawn=lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not spawn")),
        running_jobs=lambda: -1,
        cap=4,
    )
    assert n == 0


def test_at_capacity_spawns_nothing():
    n = dispatcher.tick(
        FakeCache(["u1", "u2"]),
        spawn=lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not spawn")),
        running_jobs=lambda: 4,
        cap=4,
    )
    assert n == 0


def test_a_failed_spawn_counts_as_not_started_but_does_not_raise():
    results = iter([(False, "boom"), (True, "ok")])
    n = dispatcher.tick(
        FakeCache(["u1", "u2"]),
        spawn=lambda u, check_capacity: next(results),
        running_jobs=lambda: 0,
        cap=4,
    )
    assert n == 1


def test_dispatcher_never_imports_the_analysis_stack():
    """Its memory reservation is sized to a poll loop (~30Mi), which only
    holds if the heavy analysis imports (runner -> analysis -> bs4/requests)
    stay out. A convenience import would silently quadruple the footprint."""
    src = pathlib.Path(dispatcher.__file__).read_text(encoding="utf-8")
    for forbidden in ("import runner", "from runner", "wikipedia_sources_bias.analysis",
                      "import worker", "from worker"):
        assert forbidden not in src, f"dispatcher must not use {forbidden!r}"
