"""Spawn one-off analysis jobs through the Toolforge jobs API.

Replaces a permanently-running worker. A pod may create other jobs -- the
Toolforge design docs say so explicitly ("a running job can interact with the
Toolforge jobs API and CRUD other jobs") -- using the tool's x509 client
certificate from $TOOL_DATA_DIR/.toolskube.

Note this is NOT the raw Kubernetes API: a tool's service account is denied
`create batch/jobs` there (SelfSubjectAccessReview returns allowed:false, see
phabricator T321919). The Toolforge API gateway is the supported route.

The certificate lives on NFS, so the webservice must run with `mount: all`.
It is read ONCE at import and held in a temp file, so no request ever touches
NFS -- Toolforge asks tools not to do IO-heavy work there.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import ssl
import sys
import tempfile
import urllib.request

TOOL_NAME = "wikibias-analyzer"

# Concurrency ceiling for analysis jobs.
#
# Deliberately well under the 15 one-off/cron quota, for a reason that has
# nothing to do with quota: the per-host politeness limiter lives IN PROCESS,
# so N parallel jobs make N independent limiters and multiply the request rate
# every external service sees. Four jobs at WSB_SOURCE_CONCURRENCY=3 puts ~12
# requests in flight against ~6 today -- more throughput without becoming a
# bad citizen toward Wikidata, MBFC and Crossref.
MAX_CONCURRENT_JOBS = int(os.environ.get("WSB_MAX_ANALYSIS_JOBS", "4"))
PER_JOB_SOURCE_CONCURRENCY = os.environ.get("WSB_JOB_SOURCE_CONCURRENCY", "3")

JOB_PREFIX = "analyse-"
_API = (os.environ.get("TOOL_TOOLFORGE_API_URL") or "").rstrip("/")
_CERT_DIR = os.path.join(os.environ.get("TOOL_DATA_DIR", ""), ".toolskube")

_ssl_ctx = None
_unavailable_reason = None


def _build_context():
    """Load the client certificate once. None when unavailable."""
    global _unavailable_reason
    if not _API:
        _unavailable_reason = "TOOL_TOOLFORGE_API_URL is not set"
        return None
    crt, key = os.path.join(_CERT_DIR, "client.crt"), os.path.join(_CERT_DIR, "client.key")
    if not (os.path.exists(crt) and os.path.exists(key)):
        _unavailable_reason = (
            f"no client certificate at {_CERT_DIR} -- the webservice needs "
            f"`mount: all`, since the Jobs Framework defaults to --mount=none"
        )
        return None
    try:
        # Copy off NFS so request handling never reads it again.
        tmp = tempfile.mkdtemp(prefix="toolskube-")
        local_crt, local_key = os.path.join(tmp, "c.crt"), os.path.join(tmp, "c.key")
        for src, dst in ((crt, local_crt), (key, local_key)):
            with open(src, "rb") as f_in, open(dst, "wb") as f_out:
                f_out.write(f_in.read())
            os.chmod(dst, 0o600)
        atexit.register(lambda: [os.remove(p) for p in (local_crt, local_key)
                                 if os.path.exists(p)])
        ctx = ssl.create_default_context()
        # The gateway presents an internal certificate; the CLIENT cert is what
        # authenticates us, and the endpoint is inside Toolforge's own network.
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.load_cert_chain(local_crt, local_key)
        return ctx
    except Exception as exc:
        _unavailable_reason = f"could not load client certificate: {exc}"
        return None


def available() -> bool:
    global _ssl_ctx
    if _ssl_ctx is None:
        _ssl_ctx = _build_context() or False
    return bool(_ssl_ctx)


def unavailable_reason() -> str | None:
    available()
    return _unavailable_reason


def _call(method: str, path: str, body=None):
    req = urllib.request.Request(
        _API + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, context=_ssl_ctx, timeout=25) as resp:
        raw = resp.read()
        return resp.getcode(), (json.loads(raw) if raw else None)


def job_name_for(url: str) -> str:
    """Stable, k8s-safe job name derived from the URL.

    Stable on purpose: a second request for the same article collides with the
    existing job instead of starting a duplicate analysis.
    """
    return JOB_PREFIX + hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def running_analysis_jobs() -> int:
    """How many analysis jobs exist right now. -1 if it cannot be determined."""
    try:
        _, data = _call("GET", f"/jobs/v1/tool/{TOOL_NAME}/jobs")
    except Exception:
        return -1
    jobs = data.get("jobs", data) if isinstance(data, dict) else data
    if not isinstance(jobs, list):
        return -1
    return sum(1 for j in jobs
               if isinstance(j, dict) and str(j.get("name", "")).startswith(JOB_PREFIX))


def spawn_analysis(url: str, check_capacity: bool = True) -> tuple[bool, str]:
    """Start a one-off job to analyse `url`. Returns (started, detail).

    Best-effort by design: the queue row is already persisted, so a failure
    here only delays the work until the sweeper cron picks it up. It must
    never turn a successful enqueue into a failed request.
    """
    if not available():
        return False, unavailable_reason() or "jobs API unavailable"

    if check_capacity:
        in_flight = running_analysis_jobs()
        if in_flight >= MAX_CONCURRENT_JOBS:
            return False, f"at capacity ({in_flight}/{MAX_CONCURRENT_JOBS} analysis jobs)"

    name = job_name_for(url)
    payload = {
        "name": name,
        "imagename": f"tool-{TOOL_NAME}/tool-{TOOL_NAME}:latest",
        "cmd": "analyse",                 # Procfile entry: drain then exit
        "emails": "onfailure",
        "memory": "1Gi",
        "cpu": "1",
        "mount": "all",
        "filelog": False,
    }
    try:
        code, _ = _call("POST", f"/jobs/v1/tool/{TOOL_NAME}/jobs", payload)
        return True, f"started {name} (HTTP {code})"
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode()[:200]
        except Exception:
            pass
        # 409 means a job with this name already exists -- the article is
        # already being handled, which is the desired outcome, not an error.
        if exc.code == 409:
            return True, f"{name} already running"
        return False, f"HTTP {exc.code}: {detail}"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"
