# Reducing idle consumption

Toolforge is a not-for-profit shared grant. An idle reservation is not free
capacity — it is capacity another tool cannot use. This documents what the
tool consumes, what was cut, and the plan for cutting the rest.

## Measured, not estimated

| Pod | Reserved | Actually used |
|---|---|---|
| webservice | 128Mi req / 250m CPU | **79Mi / 1m CPU** |
| worker ×2 | 512Mi req each / 500m each | **72Mi each / 1m each** |

The workers are the waste: `continuous: true` creates a Kubernetes
**Deployment**, so the process runs forever —

```python
while _running:                    # backend/worker.py
    url = cache.claim_next()
    if url is None:
        time.sleep(IDLE_SLEEP_SECONDS)   # 10s, then poll again — never exits
```

— holding its full reservation 24/7 while sleeping.

## Done now

- **Workers 2 → 1 replica.** Halves the worker reservation. Parallelism
  *within* an article is unaffected (that comes from
  `WSB_SOURCE_CONCURRENCY`); only cross-article throughput drops.
- **Webservice CPU 500m → 200m.** It was reserving roughly 250× its measured
  usage. Memory stays at 256Mi on purpose: this pod decompresses
  multi-megabyte analysis payloads, and an OOM here takes the public site
  down — the wrong place to be aggressive.

## Correcting two earlier claims

An earlier version of this document asserted two things that turned out to be
**wrong**. Both are recorded here because they are easy mistakes to repeat.

**"A pod cannot start another pod."** False. The evidence was a
`SelfSubjectAccessReview` for `create batch/jobs` returning
`{"allowed": false}` -- but that tests the RAW KUBERNETES API, which tools are
indeed denied (phabricator T321919). The supported route is the **Toolforge
API gateway**, and its design document says the opposite in as many words:

> "The API is freely usable within Toolforge, both bastion servers and
> kubernetes pods. This means that a running job can interact with the
> Toolforge jobs API and CRUD other jobs."

The client certificate was missing only because the Jobs Framework defaults to
`--mount=none` on build-service images. With `mount: all` it is there:

```
/data/project/wikibias-analyzer/.toolskube -> ['client.crt', 'client.key']
GET /                 -> 200 "This is the Toolforge API gateway!"
POST /jobs/v1/tool/{tool}/jobs                     <- creates a job
```

**"A cron would pile up overlapping pods."** False. Toolforge cron already
runs with `dont-start-new` (phabricator T377781), so a run that outlives its
interval suppresses the next trigger instead of stacking. That makes a cron
safe as a sweeper.

## Implemented: on-demand jobs

### How it works

The one design that fits the constraints. It keeps correctness (the DB already
does atomic claiming) and removes essentially all idle cost.

**1. Make the worker exit when there is nothing to do.**
Replace the infinite loop with a bounded one: drain the queue, and once it has
been empty for `IDLE_EXIT_AFTER` (say 2 minutes), return cleanly. It already
releases its claim on shutdown, so this is a small change to the loop
condition, not a rewrite.

**2. Trigger it from cron instead of running it forever.**
```yaml
- name: worker
  command: worker
  schedule: "*/10 * * * *"      # was: continuous: true
```

**3. Overlap is already safe.** `claim_next()` takes a row under a
`WHERE status='pending'` guard, so two workers can never take the same
article. A tick that finds work in progress simply picks up a different
article or exits in seconds.

### What it costs and saves

| | Now | After |
|---|---|---|
| Idle pods | 1 permanent | 0 between ticks |
| Idle reservation | 512Mi + 500m, 24/7 | ~nothing |
| Worst-case start latency | ~10s | up to 10 min |

The latency is the honest trade. It is defensible here because an analysis
already takes minutes, and the UI now renders partial results as they arrive —
but it is a real regression for the first-request experience, which is why it
is proposed rather than done.

### Open question before implementing

Whether a Toolforge **cron** job may run longer than its interval without
being killed or duplicated. This needs checking against a real long article
before switching, since Macron-sized runs are exactly the case that breaks a
naive cron. If Toolforge caps cron runtime, the worker must instead exit after
a bounded budget (e.g. 50 minutes) and let the next tick resume — which the
existing checkpoint/resume logic already supports.
