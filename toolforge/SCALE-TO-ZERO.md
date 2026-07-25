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

## Implemented: dispatcher + on-demand jobs

```
web (256Mi, mount:none)  --writes-->  ToolsDB  <--poll 3s--  dispatcher (256Mi, mount:all)
                                                                  | spawns via Toolforge API
                                                                  v
                                                    one-off analysis jobs (1Gi, exit when drained)
```

Why the web tier does NOT spawn jobs itself, although it technically can: the
x509 certificate in `.toolskube` is not a scoped credential. Its RoleBinding
(`tools-user`) grants secrets read/write, `pods/exec` and full deployments
write in the namespace, and Kubernetes has no certificate revocation
(phabricator T365681 -- the 10-day lifetime is the mitigation). Handing that
to the one process exposed to the internet means an RCE in the webservice
escalates to full namespace control for up to 10 days with no way to cut it
off. The NFS wire layer underneath is `sec=sys` NFSv4 -- unencrypted,
UID-asserted -- documented only in puppet
(`modules/labstore/manifests/nfs_mount.pp`), which is another reason to keep
the mount off the public pod.

The dispatcher accepts no inbound traffic, never puts user input into a job
command (jobs run the fixed `analyse` entrypoint and claim their own work from
the database), and is the single decision point for the concurrency ceiling --
which also removes the race the web-spawn design had across gunicorn workers.

The concurrency ceiling (4, quota is 15) is set by POLITENESS, not quota: the
per-host rate limiter is in-process, so N parallel jobs multiply the request
rate Wikidata, MBFC and Crossref see by N.

Idle cost after this change: one 256Mi/0.1-CPU pod (measured RSS ~30Mi) plus
the 256Mi webservice. Heavy capacity (1Gi per analysis) exists only while
there is work.

The genuinely better design -- a narrowly-scoped, revocable ServiceAccount
token for the web tier (`create` on `batch/jobs` only) -- needs an admin-side
grant; see phabricator T321919, open since 2022, for the state of that
conversation.

