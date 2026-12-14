# Launchpad architecture and implementation plan

Launchpad links a public reference post to a planned idea, a published post and a sequence of measurements. The Instagram and TikTok workspace runs alongside the YouTube and Script Analyzer tools.

| Stage | Deliverable | Acceptance check |
|---|---|---|
| Foundation | Same-origin Python API, private workspaces, durable SQL, host-managed Apify secrets, credit ledger, worker | Browser workspaces isolate records and wallets. Only the backend reads provider tokens |
| Research | Actor adapters, queued runs, history, groups, filters, export, versioned score | The worker saves actor results and tracks missing metrics. Integration tests replace provider I/O. |
| Plan | Original and reference drafts with custom text fields and source snapshot links | Plan a scraped post, change its status and reopen the draft |
| Measure | Owned accounts, dated follower and post snapshots, charting | A published post retains its idea and source reference across measurements |
| Predict | Real-history-only, chronological evaluation | Suppress evaluation or forecasts until sufficient eligible real outcomes exist |
| Edit | Video uploads, non-destructive timeline, FFmpeg exports | Original video survives edits and a finished render downloads |
| Operate | Local startup, optional PostgreSQL stack, tests and deployment notes | Run the checks and document what was and was not exercised |

## Design decisions

1. Keep the supplied HTML, CSS and JavaScript. A framework rewrite would replace the user's existing tools for little benefit. A small Python API boundary lets a future React client use the same data and scoring rules.
2. Use PostgreSQL in Compose. Offer SQLite for a dependency-light local launch in VS Code. Keep SQL migrations portable. All workspace reads and writes enforce the authenticated workspace, including background jobs and downloads.
3. Use a database-backed queue with atomic claims and renewable leases. The initial deployment has low concurrency. Persist upstream run IDs before polling. Never repeat a potentially accepted billable submission automatically. A separate worker can run beside the API. An SQS migration would replace delivery, not the persisted job lifecycle.
4. Use versioned, deterministic scoring. Separate replay-adjusted reach, plays-based reach, interaction proxies and unavailable scores. A hidden measurement must never turn into an observed zero.
5. Keep provider secrets server-side. Encrypt each credential with authenticated encryption bound to its workspace and record ID. Only write-only entry and nonsecret labels cross the settings boundary. Isolate server state and media from the static web root.
6. Run server-side renders against locally uploaded media. Store original files, editing instructions and outputs separately. Durability in Compose comes from volumes. Object storage and queue fan-out are production migration targets.

## Data flow

```mermaid
flowchart TD
  UI["Browser"] --> API["Authenticated Python API"]
  API --> DB["Workspace database"]
  DB --> Worker["Scrape and render worker"]
  Worker --> Apify["Apify actors"]
  Apify --> Normalize["Normalize and score observations"]
  Normalize --> DB
  Worker --> Media["FFmpeg and private media"]
  DB --> Planner["Idea and publication history"]
```
