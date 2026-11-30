# Delivery record and portfolio evidence

## What ran

The local checks exercise the application entry point and SQL transactions directly. Python tests enumerate 243 Instagram profile, 2,187 TikTok post and 19,683 Instagram reference states, plus 19,683 states per manual platform. An independent reference calculation checks all 32 visible interaction subsets at several play counts. Tests also cover unknown and invalid times, hidden likes, disabled comments, genuine zero exposure, conflicting counts, age floors, replay caps, invalid values, large counts and the CSV catalog.

Endpoint tests cover source normalization, custom dates, per-creator limits, saved groups, repeated canonical IDs with separate snapshots, editable incomplete drafts, optimistic conflicts, a reference-to-publication workflow, follower history and subsequent measurements. Security checks cover a private host .env file and owner-only legacy encrypted files outside the checkout, migration from encrypted database rows, rollback cleanup, workspace-bound authenticated decryption, token-free read responses, session invalidation, cross-workspace access, CSRF and eligible failover. A render test decodes an actual video, exports two H.264 MP4s with a timed text overlay, compares the original bytes and checks private download authorization.

The Python and Node suites cover service workflows and browser event handlers. In a fresh browser workspace, Try sample scrape returned 10 labeled posts for 0 credits. Tests send simulated live Instagram and TikTok runs through the worker with both wallets empty. They check the spending cap sent to Apify, the recorded provider cost, and a final Launchpad charge of 0. The rate card quotes 101 credits for 100 dated TikTok results in metered mode and 0 in testing. Both modes quote the same $0.501 Apify cap.

The Node suite exercises page functions, event handlers and real API calls with a test DOM adapter. The local Python server also served the app and returned HTTP 200 from its health endpoint. The Apify transport tests cover a Mac Python installation missing its default certificate bundle, explicit certificate overrides and HTTPS hostname verification.

In a separate browser session, two demo creators produced four posts at zero provider cost. A reference post became a draft and then a logged publication. With 1,000 views, 500 followers, hidden likes and disabled comments, the example received a view-reach score of 80. The organizer showed the reference as Complete beside an original idea marked In Progress. Dark mode survived a reload. The host configures provider keys. Settings shows the testing rate or, when billing is enabled, credit balances. Both original channel tools returned their sample results. At a 390-pixel viewport, the feature menu opened, navigated and closed. The browser reported no console errors during these checks.

The project includes a standalone Chromium journey for CI. Docker Compose configuration passed validation. Docker Desktop’s engine was unavailable for the local PostgreSQL check. All browser collection tests used demo fixtures. Authenticated Apify collection and AWS deployment were outside this verification run.

## Actor contract checks

All three request payloads matched the property names, types, required fields and enumerations in the published default-build OpenAPI schemas. The worker tests use local responses shaped like each actor's documented dataset. They check nested Instagram posts, flat and nested TikTok author fields, the spend floor, retry deduplication, reference ownership and failed lookups.

An isolated browser check scored a reference with 2,000 plays, 1,000 followers, five reposts, zero saves and hidden or unavailable counts. The planner displayed 66.94/100. The updated VS Code server served all three CSV catalogs. These checks incurred zero Apify usage.

## Local benchmark and data quality

Workload: 20 TikTok handle fixtures × 50 posts per creator. Three collections used a temporary SQLite database. The benchmark includes queue claims, actor-shaped fixture normalization, validation, scoring, database writes, final job state and reading results through the API. It excludes network, real Apify latency, a browser and production concurrency.

| Measurement | Result |
|---|---|
| Saved per run | 1,000 posts |
| Wall time | 0.1473 s, 0.1797 s, 0.1680 s |
| Median wall time | 0.1680 s |
| Fixture outcomes per run | 440 view reach, 220 engagement per exposure, 220 interactions per follower, 120 conflicting zeros |
| Explicitly hidden likes / disabled comments | 0 / 440 |

These figures measure one local workload and synthetic field patterns. They provide no estimate of Instagram/TikTok availability, model accuracy, cloud cost or production request capacity. Reproduce with `python3 -m tests.benchmark`.

## Statistical and ML evaluation

The original score is descriptive. Within-creator comparisons use earlier distinct posts from the same workspace, source mode, creator, platform and format with matching score family and available-field mask. Ties receive midrank. The comparison requires at least five matching reference posts. This guards against comparing a reach score to an engagement-only proxy. It does not prove the chosen weights predict future performance.

Training accepts only owned publication histories with observed early and later views. Each post contributes at most one training example. The early snapshot is the latest from hours 1–6; the target is closest to 24 hours within a 23–25 hour window. Each platform has independent models. Missing engagement and follower features have explicit presence flags. Chronological training/validation/test splits purge labels that would become known after the next split begins. The system compares persistence, a pace baseline, ridge, random forest and gradient boosting by validation MAE. It refits the selected model on train plus validation and reports errors on held-out posts. Serialized models are numeric JSON, not uploaded executable models.

The forecast log records the active model, observed feature time and projected views. Once a real 24-hour outcome arrives, the lab computes recent absolute errors for comparison to the original test result. Activating a prior version provides rollback. Retraining is manual. No model was trained on synthetic engagement histories and no empirical accuracy is claimed for a new workspace. The next prospective evaluation is to compare rank correlation and held-out error across account sizes, formats and missing-data patterns.

## Cost, architecture and operations

Demo mode consumes local CPU and disk. A collection starts one actor run per creator. An Instagram profile returns up to 12 recent posts. A TikTok run requires a cap of at least $0.50. The planner's explicit lookup starts one post-details run per Instagram link. The quote weights each actor call by its published cost and bounds the total by the user's budget. Testing skips credit reservations and charges. Metered runs use the summed, confirmed Apify cost and round up once per collection. Tests exercise both TikTok date scenarios, profile rows with nested posts, reference availability flags, wallet isolation, shared-pool concurrency, duplicate or deleted requests, cancellations, missing costs, verified settlement and unused-credit refunds. See the README for worked prices and gross-margin assumptions. Export jobs record wall time. Multiplying measured worker hours by the chosen hourly rate estimates compute cost, excluding storage, transfer and idle time.

The local edition uses a portable Python HTTP service and a SQL-backed job queue. Its VS Code launch has no Redis, frontend build or external object-storage prerequisite. Compose separates the API and worker and uses PostgreSQL. SQL queue claims use transactionally guarded leases. Saved upstream run IDs, dataset cursors and snapshot uniqueness permit recovery after interruption without repeating completed writes. A worker interrupted during a billable submission stops for reconciliation. Cancellation checks run between collection steps and during FFmpeg execution. Successful render files install atomically.

For a hosted rollout, use a TLS endpoint, private application and database subnets, least-privilege task roles, encryption keys in a separate secret manager, off-host encrypted backups and tested restoration. A deployment review must cover account recovery, shared-team membership, abuse limits, platform permission, load tests, recovery drills and an independent security review. Production deployment is separate from the local release.

```mermaid
flowchart TD
    TLS["HTTPS entry point"] --> API["ECS application"]
    API --> DB["RDS PostgreSQL"]
    DB --> Worker["Worker with bounded concurrency"]
    Worker --> Provider["Apify"]
    Worker --> Storage["Private media storage"]
    Secrets["Secrets Manager"] --> API
    Secrets --> Worker
    API --> Logs["CloudWatch"]
    Worker --> Logs
```

An ECS/RDS/S3/SQS design offers independent scaling but introduces network, IAM, retry and reconciliation costs. An SQS migration should use a transactional outbox and idempotent workers. The optional S3 export adapter has fixture checks for conditional writes, encrypted objects, scoped deletion and authorized range reads. Terraform source covers the private export bucket and restricted object policy. ECS, RDS, SQS and production ingress are deployment design targets. No AWS resources were provisioned and Terraform was not executed here. CI supplies quality checks and a browser journey, without a live deployment step.

## Requirements and skills traceability

| Portfolio evidence | Implementation or check |
|---|---|
| Python, APIs, integration design | launchpad/app.py, providers.py; actor-schema references in API.md |
| SQL and data modeling | migrations, workspace-scoped queries, reporting_performance view |
| ETL and asynchronous processing | jobs.py, actor adapters, idempotent snapshots, worker leases |
| Mathematics, statistics, data quality | scoring.py, SCORING.md, formula catalogs, exhaustive tests, matched percentiles |
| Visualization and business intelligence | analytics.js, history charts, date/metric/format filters, SQL reporting view |
| ML engineering and evaluation | learning.py, time-ordered feature construction, model versioning, forecast log |
| Frontend and media engineering | original HTML/CSS/JS integration, planner.js, editor.js, FFmpeg rendering |
| Security and authentication | security.py, scoped API tests, credential separation, deletion controls |
| DevOps, reliability and costs | Compose, CI, tests/benchmark.py, recovery and cost notes above |
| Architectural communication | ARCHITECTURE.md, API.md, data flow, ERD, trade-offs and release limitations |

This delivery supplies engineering artifacts and reproducible checks. It makes no claims about team contributions, stakeholder reviews, production traffic or live outcomes.
