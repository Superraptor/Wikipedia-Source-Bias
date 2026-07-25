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

## What is NOT possible, and why

**On-demand job spawning from the web tier.** The obvious design — enqueue an
analysis, web tier starts a one-off job, job exits when done, zero idle cost —
does not work on Toolforge. Verified from inside a running pod:

```
SelfSubjectAccessReview: create batch/jobs  ->  {"allowed": false}
```

The pod has a Kubernetes service-account token, but no permission to create
Jobs, and the build-service image has neither `kubectl` nor the `~/.toolskube`
client certificate the `toolforge jobs` API expects. So a pod cannot start
another pod. Any design that assumes it can is dead on arrival.

**A plain cron replacing the worker.** Attractive, but wrong for this
workload: a single analysis can run for hours (Emmanuel Macron is ~1076
references). A cron firing every few minutes against a job that outlives the
interval either piles up overlapping pods or silently skips runs, and
Toolforge does not expose Kubernetes' `concurrencyPolicy` through
`jobs.yaml`.

## Plan: self-terminating worker + cron trigger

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
