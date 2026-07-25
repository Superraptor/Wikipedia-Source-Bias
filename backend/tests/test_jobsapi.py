"""On-demand analysis jobs.

The tool used to keep a worker pod running permanently, polling an empty
queue. Toolforge is a not-for-profit shared grant, so that reservation was
real waste. Work is now started on demand and the pod exits when done.
"""
import jobsapi


def test_job_names_are_stable_and_k8s_safe():
    """A stable name makes a duplicate request collide with the running job
    rather than starting a second analysis of the same article."""
    url = "https://fr.wikipedia.org/wiki/Brexit"
    a, b = jobsapi.job_name_for(url), jobsapi.job_name_for(url)
    assert a == b
    assert a.startswith(jobsapi.JOB_PREFIX)
    assert len(a) < 64 and a == a.lower()
    assert all(c.isalnum() or c == "-" for c in a)


def test_different_articles_get_different_jobs():
    assert jobsapi.job_name_for("https://fr.wikipedia.org/wiki/A") != \
           jobsapi.job_name_for("https://fr.wikipedia.org/wiki/B")


def test_spawn_is_a_no_op_without_credentials():
    """Locally there is no certificate; spawning must report that calmly
    rather than raising, because the caller has already queued the work."""
    started, detail = jobsapi.spawn_analysis("https://fr.wikipedia.org/wiki/X")
    assert started is False
    assert isinstance(detail, str) and detail


def test_concurrency_ceiling_is_below_the_toolforge_quota():
    """The quota is 15 one-off jobs. The real constraint is politeness: the
    per-host rate limiter is in-process, so N jobs multiply the request rate
    every external service sees."""
    assert 1 <= jobsapi.MAX_CONCURRENT_JOBS <= 8
    assert int(jobsapi.PER_JOB_SOURCE_CONCURRENCY) <= 6
