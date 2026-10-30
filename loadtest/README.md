# Load tests (k6)

Read-only load tests of the metadata catalogue REST API: simulated anonymous
visitors browsing, searching and filtering the catalogue, under three
profiles (smoke, load, stress). They are meant to run as a Kubernetes Job
in the same cluster as the API, triggered from GitLab CI.

**Scope of this iteration:** anonymous `GET` requests that do not write to the
database. Not covered yet: authenticated requests (Keycloak token
introspection), writes, and background load such as connector runs.

## Layout

```
loadtest/
  scripts/            k6 test (flat, so that it fits in one ConfigMap)
    main.js           entry point: options, setup, session, summary
    config.js         settings from environment variables
    catalogue.js      traffic mix: journey and asset-type weights, search terms
    profiles.js       smoke / load / stress scenarios and thresholds
    journeys.js       the simulated visitor sessions
    data.js           test data collected in setup()
    http.js           request helper: tags, checks, timeouts
    random.js         random choices and think time
    summary.js        end-of-test report (text, JSON, JUnit)
  k8s/job.yaml        Job template
  ci/run-k8s.sh       runs the Job, streams its output, collects the results
  ci/loadtest.gitlab-ci.yml   proposed CI jobs (not included yet)
```

## What a simulated visitor does

Each k6 iteration is one visitor session, with 3–10 s pauses between page
views:

| Journey | Share | Requests |
|---|---|---|
| Casual browser | 40% | `/counts`, 1–4 pages of `/{type}`, opens 1–3 assets, sometimes `/stats/top/{type}` |
| Searcher | 30% | `/search/{type}`, refined by platform, exact match or another term, page 2, opens 1–2 results, sometimes `get_all=true` |
| Filter explorer | 15% | 2–4 taxonomies in parallel, `/platforms`, `/platforms/{p}/{type}`, a filtered and sorted `/{type}`, opens 1–2 assets |
| API consumer | 10% | 10–30 pages of `/{type}?limit=100`, from the start or from a random offset |
| Autocomplete | 5% | `/keywords` (several MB) |

The weights live in `scripts/catalogue.js`; they are assumptions to be
calibrated against production traffic.

**Opening an asset** uses `GET /platforms/{platform}/{type}/{platform_id}`,
which returns the same asset as `GET /{type}/{id}` through the same code.
`GET /{type}/{id}` (like `/assets/{id}`, `/content`, `/image` and the parent
endpoints) writes a row to `asset_access_log` on every request; the platform
lookup does not, so the test writes nothing to the database. Detail views are
therefore measured without the cost of that insert. Assets that cannot be
opened this way are left out of the pool: those without a platform (some
publications), and those of platforms the lookup rejects with 400 because they
are missing from the API's hard-coded `PlatformName` list (e.g. `robotics4eu`,
`aida_cms`). Setup logs a warning for each such platform.

Before the test starts, `setup()` collects real assets from pages spread
over each type's list, plus search terms from their names. This takes about
50 read requests, longer on a slow environment (`SETUP_TIMEOUT`).

## Profiles

| Profile | Load | Pass criteria |
|---|---|---|
| `smoke` | 1 visitor for `SMOKE_DURATION` (5m), running every journey with every optional step | no failed request, all checks pass, p95 < `SMOKE_P95_MS` (10 s) per endpoint group |
| `load` | ramp to `LOAD_PEAK_VUS` (50) users over `LOAD_RAMP_UP` (10m), hold `LOAD_HOLD` (30m), ramp down over `LOAD_RAMP_DOWN` (5m) | while the peak is held: errors < `MAX_ERROR_RATE` (0.1%), p95 < `P95_MS` (2 s) per endpoint group |
| `stress` | sessions started at a fixed rate: `STRESS_BASE_RATE` (10/min) for `STRESS_BASELINE` (3m), jump to `STRESS_SPIKE_RATE` (50/min) within `STRESS_SPIKE_RAMP` (30s), hold `STRESS_HOLD` (10m), back to the base rate and hold `STRESS_RECOVERY` (10m) | during recovery: errors < `RECOVERY_MAX_ERROR_RATE` (1%), p95 < `P95_MS` |

Load and stress runs abort when more than `ABORT_ERROR_RATE` (30%) of all
requests fail, to avoid keeping a broken shared environment under load.

Stress starts sessions at a set rate whatever the response times, so a slow
API does not lower the load it receives. Sessions that k6 could not start
for lack of VUs are reported as `dropped_sessions`; raise `STRESS_MAX_VUS`
(and the pod's memory) if this happens.

Every request is tagged with its endpoint group (`ep`) and the profile stage
it was sent in (`stage`: `ramp_up`/`hold`/`ramp_down`, or
`baseline`/`surge_ramp`/`surge`/`drop`/`recovery`); the report has a table for
each.

## Running

### Locally, with Docker

```bash
docker run --rm -v "$PWD/loadtest/scripts:/scripts:ro" \
  -e BASE_URL=https://api.stage.deployai.eu -e PROFILE=smoke \
  grafana/k6:2.3.0 run /scripts/main.js
```

### As a Kubernetes Job

```bash
LOADTEST_NAMESPACE=ncsr \
LOADTEST_BASE_URL=http://aiod-metadata-catalogue-api-svc.ncsr.svc.cluster.local:8000 \
LOADTEST_PROFILE=load \
LOADTEST_ENV_LOAD_PEAK_VUS=30 \
bash loadtest/ci/run-k8s.sh
```

The script puts `scripts/` in a ConfigMap, starts the Job from
`k8s/job.yaml`, streams the k6 output, and writes to `loadtest-results/`:

- `k6.log`: the full output;
- `summary.json`: metrics and threshold results;
- `junit.xml`: one test case per threshold, shown by GitLab as a test report;
- `report.html`: a self-contained page with the verdict, thresholds,
  per-endpoint latency, checks per journey and the test data used; open it in
  a browser (in GitLab: the job's artifacts, *Browse*);
- `job.yaml`: the Job as it was applied.

To render a report from an existing `summary.json` (older runs lack the
checks and test-data sections):

```bash
node -e "import('./loadtest/scripts/report.js').then((r) => process.stdout.write(
  r.renderReport(JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8')))))" \
  loadtest-results/summary.json > loadtest-results/report.html
```

It exits with k6's status: `0` when all thresholds passed, `99` when one
failed. The ConfigMap is deleted afterwards; the Job and its pod are kept for
a day (`ttlSecondsAfterFinished`) so that the logs can still be read with
`kubectl logs`.

Variables of the form `LOADTEST_ENV_<NAME>` are passed to k6 as `<NAME>`; see
the header of `ci/run-k8s.sh` for the others (image, pull secret, resources,
deadline).

The kubeconfig used must be allowed to create ConfigMaps and Jobs and to read
pods and their logs in the namespace.

### From GitLab CI

`ci/loadtest.gitlab-ci.yml` proposes three jobs: `smoke` after every deploy of
`main` to stage, `load` and `stress` from a pipeline schedule (variable
`LOADTEST_SCHEDULE=load|stress`) or manually. A `resource_group` keeps load
tests from overlapping. See the comment at the top of the file to include it.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `BASE_URL` | required | API to test. Production hosts are refused unless `ALLOW_PRODUCTION=true` |
| `PROFILE` | `smoke` | `smoke`, `load` or `stress` |
| `RUN_ID` | `local` | Sent in the `X-Loadtest-Run` header and the user agent, to find the test's requests in logs |
| `THINK_TIME_SCALE` | 1 (smoke: 0.5) | Multiplies all pauses |
| `REQUEST_TIMEOUT` | `60s` | Per request |
| `SETUP_TIMEOUT` | `15m` | For collecting the test data |
| `POOL_PAGES`, `POOL_PAGE_SIZE` | 3, 100 | Assets collected per type in setup |
| `INCLUDE_KEYWORDS` | `true` | Include the `/keywords` journey |
| `CONSUMER_MAX_PAGES` | 30 | Pages per API-consumer session |
| `P95_MS`, `SMOKE_P95_MS`, `KEYWORDS_P95_MS` | 2000, 10000, 15000 | Latency thresholds |
| `MAX_ERROR_RATE`, `RECOVERY_MAX_ERROR_RATE`, `ABORT_ERROR_RATE` | 0.001, 0.01, 0.3 | Error-rate thresholds |
| `SMOKE_DURATION` | `5m` | |
| `LOAD_PEAK_VUS`, `LOAD_RAMP_UP`, `LOAD_HOLD`, `LOAD_RAMP_DOWN` | 50, `10m`, `30m`, `5m` | |
| `STRESS_BASE_RATE`, `STRESS_SPIKE_RATE` | 10, 50 | Sessions started per minute |
| `STRESS_BASELINE`, `STRESS_SPIKE_RAMP`, `STRESS_HOLD`, `STRESS_RECOVERY` | `3m`, `30s`, `10m`, `10m` | |
| `STRESS_PREALLOCATED_VUS`, `STRESS_MAX_VUS` | 50, 1000 | |
| `SUMMARY_DIR` | empty | Also write `summary.json`, `junit.xml` and `report.html` to this directory |

## Before running against a shared environment

- Agree on a time window with the environment's other users, and make sure no
  deploy happens during the run.
- Record the API version (`/openapi.json`) and the resources of the API and
  MySQL pods with the results.
- Watch the server side during the run: MySQL connections and slow queries,
  pod CPU and restarts, Elasticsearch latency. The k6 pod is kept off the API
  and MySQL nodes when the cluster has room for it; check that it is not
  itself CPU-bound (k6 warns when it is).
