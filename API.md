# API, relational model and governance

All browser calls use the same origin. The server derives workspace identity from a persistent browser workspace or a legacy account session. The frontend opens the browser workspace automatically. A client-supplied workspace ID never selects records. Mutations require an app header, allowed origin and a session CSRF token. Bootstrap sign-in/registration use the app header and origin check. JSON mistakes receive 400; unauthorized requests 401/403; missing or foreign records 404; insufficient credits 402; conflicts 409; throttling 429.

| Route after /api/ | Method | Purpose |
|---|---|---|
| health, session | GET | Read service readiness or current identity/CSRF token |
| auth/signup, auth/login, auth/guest, auth/logout | POST | Open a browser workspace, access an existing account, or end a session. Signup is a backwards-compatible endpoint |
| credits | GET | Workspace ID, workspace and shared balances, host key availability and the server's `credits_required` setting |
| credits/quote | POST | Server-calculated price for a scrape configuration, payer, estimated credits, actual reservation if prepaid, balance mode and availability |
| keys, keys/{id} | GET / DELETE | List or remove your own legacy credential metadata. Browsers cannot add or change host keys. |
| groups, groups/{id} | GET / POST / PUT / DELETE | Named creator lists and membership |
| competitors | GET | Public account details from completed creator lookups in this workspace, grouped by platform, handle and source |
| post-media/{snapshot}/{kind} | GET | Download post, audio or thumbnail, or display the thumbnail with `preview` |
| accounts/profile-quote, accounts/{id}/profile-quote | POST | Quote a new or existing tracked profile lookup |
| accounts/{id}/profile | POST | Queue a profile refresh using the selected data source |
| jobs | POST / GET | Queue or list collections. Use the kind query for renders |
| jobs/{id}, jobs/{id}/results | GET | Status, persisted settings or normalized result snapshots |
| jobs/{id}/cancel, jobs/{id} | POST / DELETE | Request cancellation or delete a finished run and its observations |
| comparisons/{snapshot_id} | GET | Prior matched creator percentile and comparison sample size |
| score | POST | Calculate a versioned breakdown. Omit `model` for manual inputs, or supply the matching actor model |
| formulas.csv?platform=Instagram | GET | Manual catalog for the selected platform. Add `model=instagram-profile`, `tiktok-post` or `instagram-reference` for an actor catalog on its platform |
| ideas, ideas/{id} | GET / POST / PUT / DELETE | Create, list, edit or delete plans; include updated when editing |
| ideas/{id}/reference-quote | POST | Quote an optional lookup for the saved reference link. `reference_url` checks the displayed link against the draft |
| ideas/{id}/reference-score | POST / GET | Start a lookup with the reviewed funding, credit limit, price version and stable request ID. GET returns `lookup` with status and the current link's completed breakdown |
| ideas/from-post | POST | Create a reference draft from an owned snapshot ID |
| accounts, accounts/{id}/observations | POST | Track an account or record follower/following measurements |
| published, published/{id}/observations | POST | Log a post or later measurement, including optional nonnegative profile_visits |
| accounts/{id}, published/{id} | DELETE | Remove an account or publication and its dependent measurements |
| analytics | GET | Owned accounts, dated growth series, published posts and measurement histories |
| learning | POST | Request status, train, activate a version or predict for an eligible post |
| studio | GET | List assets, timelines and render jobs |
| assets | POST | Upload raw video bytes up to 100 MB. The optional X-Filename header supplies the original name. |
| assets/{id}, assets/{id}/thumbnail | GET | Authorized originals and thumbnails. Video reads support byte ranges |
| timelines, timelines/{id} | POST / PUT | Save a non-destructive edit |
| timelines/{id}/render | POST | Render a saved timeline asynchronously |
| exports/{job}/{variation} | GET | Download a finished MP4 from the owning workspace |
| workspace | DELETE | Explicit owner deletion with typed DELETE confirmation |

## Scrape pricing

Send the scrape configuration to `POST /api/credits/quote`. The response includes `estimated_credits`, `estimate_micros`, `unlimited`, `source`, `version` and `ready`. New collections use live Apify. Omitting the mode selects live. The API rejects retired demo requests before queuing work. Testing returns an unlimited balance, zero reservation and no provider dollar cap. A live run requires a host key and a stable `request_id` for retries. Scraped results include post snapshots, available same-origin downloads and a profile summary per creator.

With `LAUNCHPAD_REQUIRE_CREDITS=1`, set `funding` to the quoted `workspace` or `shared` source and include `max_credits` and `price_version` from the quote. The selected balance must cover the maximum. The server reserves funds atomically and rejects stale quotes. A client-supplied `testing` source never changes the server's billing mode.

Job status includes `credit_status`, `credit_reserved`, `credit_charged` and the provider's `cost` in USD when known. A null charge under review means the final cost is unresolved. A repeated request ID for a deleted job returns HTTP 410. Operator grants and manual reconciliation are available only through the server CLI.

Example score request body follows.

```json
{"platform":"Instagram","metrics":{"views":10000,"followers":5000,"age_hours":24,"plays":12500,"saves":20,"shares":10},"reasons":{"likes":"hidden","comments":"disabled","reposts":"not_reported"}}
```

The result reports 68.24 in the view-reach family. Its weighted engagement expression is 3 × saves + 5 × shares. Missing data stays null. The score API never needs a provider credential.

## Organizer drafts

Drafts store `overall`, `caption`, `status`, `finished_url`, and an ordered `custom_fields` list. Each extra field has a `scope` of `plan` or `reference`, a `name`, and a text `value`. Reference drafts add `reference.url`, `reference.concept`, and optional text fields `reference.concept_2` and `reference.concept_3`. Draft links accept incomplete text and links from any site. The organizer renders valid HTTP(S) links as anchors and other input as plain text. Drafts do not fetch reference URLs. Published measurement records still validate the selected account and platform. Include the last `updated` value when saving edits.

## Main relationships

```mermaid
erDiagram
    USERS ||--|| MEMBERS : belongs
    SPACES ||--o{ MEMBERS : authorizes
    SPACES ||--o{ JOBS : owns
    JOBS ||--o{ TASKS : dispatches
    JOBS ||--o{ OBSERVATIONS : collects
    POSTS ||--o{ OBSERVATIONS : measures
    POSTS o|--o{ IDEAS : inspires
    IDEAS o|--o{ PUBLISHED : informs
    ACCOUNTS ||--o{ PUBLISHED : publishes
    ACCOUNTS ||--o{ FOLLOWERS : tracks
    PUBLISHED ||--o{ MEASUREMENTS : measures
    MODELS ||--o{ FORECASTS : generates
```

SQL migrations define 128-bit random IDs, indexed time series, foreign keys, per-workspace uniqueness and deletion policies. Observation timestamps use UTC epoch seconds; the browser displays local times. A rerun reuses the canonical platform/external post ID within its workspace and source mode, then writes a separate observation. A repeat save at the same timestamp updates that observation. Deleting scrape history preserves the copied reference in an idea and its source ID where still referenced.

The reporting_performance view exposes workspace_id (column name ws), account_id, post_id, idea_id, source_id, media, publication/observation times, scoring family and score for BI. The raw SQL view is for a trusted operator. Use workspace-scoped reporting credentials or a tenant-filtered view before giving an external BI user database access.

## Governance

The workspace owner controls saved usernames, plans, owned account measurements, uploads and exports. Live scrape records retain actor/run/dataset references, dataset offsets and collection times. Provider retention can change access to the original upstream data. Persisted normalized snapshots support historical comparisons. Linked third-party thumbnails can expire. Optional public thumbnail loading sends a browser request to the image host with no referrer.

Manual measurements never grant private access to another account. Use the published platform rules, permitted sources and review applicable permissions before live use. Users must own or license uploaded media. A change in cropping, lighting or text does not grant distribution rights. The editor accepts local uploads and never downloads arbitrary submitted URLs.

Users manage groups, completed runs, ideas, accounts, publications, exports and their workspace. The host maintains live provider tokens in .env or backend secret settings. Keys attached to an active job stay pinned until completion or cancellation. Removing a local key does not invalidate the upstream token. Operator backup and provider retention policies are separate. New browser workspace sessions last 180 days. Existing-account sessions last seven days. The same browser regains its prior workspace after signing out of an existing account. A browser cookie controls access to an anonymous workspace. Session expiry does not erase database records.

Provider contracts and operational references:

- [Instagram actor schema](https://apify.com/apify/instagram-profile-scraper/input-schema)
- [Instagram reference actor schema](https://apify.com/data-slayer/instagram-post-details/input-schema)
- [TikTok actor schema](https://apify.com/clockworks/tiktok-scraper/input-schema)
- [Apify run submission](https://docs.apify.com/api/v2/actors-runs-post), [run state](https://docs.apify.com/api/v2/actor-run-get) and [dataset paging](https://docs.apify.com/api/v2/dataset-items-get)
- [Apify acceptable use](https://docs.apify.com/legal/acceptable-use-policy), [Meta automated collection terms](https://www.facebook.com/legal/automated_data_collection_terms), [TikTok terms](https://www.tiktok.com/legal/page/us/terms-of-service/en)
- [OWASP secrets management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)
