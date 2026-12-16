# Launchpad

Download the source ZIP or clone the public repository. Open the folder containing `run.py` in VS Code. In **Terminal > New Terminal**, run

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

Open [http://127.0.0.1:8800](http://127.0.0.1:8800) in your browser. On Windows, activate with `.venv\\Scripts\\activate` before running the Python commands. After setup, press Command+Shift+B on macOS or Ctrl+Shift+B on Windows and Linux to start the **Run Launchpad** task in VS Code. If Launchpad already occupies port 8800, press Control+C in its terminal before restarting. Choose a different port only if another application owns 8800. The Python server handles workspace sessions, data, credits and background jobs. A hosted deployment needs a running Python backend.

### Where to put the Apify key

The person running the Python server sets up the Apify key once. Visitors use their browser workspace and receive unlimited test credits.

1. Open the project folder in VS Code. Look for `run.py`, `manage.py` and [the blank .env.example template](.env.example) at the top level.
2. In the VS Code terminal, run `python3 manage.py init-env`. This creates **.env** beside **run.py** with owner-only access on macOS and Linux. Running the command again preserves existing values.
3. In Apify Console, open **Settings → API & Integrations → Personal API tokens** and create or copy a token. [Open Apify token settings](https://console.apify.com/settings/integrations)
4. Open **.env** in VS Code. Paste the token after `APIFY_TOKEN=`, then save. To add backups, put them on the second line, separated by commas in the order you want Launchpad to try them.

```dotenv
APIFY_TOKEN=
APIFY_BACKUP_TOKENS=
```

5. Run `python3 manage.py check-env` to see the number of configured keys. Start the app with `python3 run.py`. In **Content Scraper**, choose Instagram or TikTok, enter a creator, review the credit estimate beside **Start collection**, then select **Start collection**. Launchpad charges 0 credits during testing. The host covers Apify usage.

Git tracks only the blank template. The local **.env contains plaintext secrets**. Keep the file on the host and outside Git commits and shared ZIPs. If you create the file manually on macOS or Linux, run `chmod 600 .env`. On a hosting service, set `APIFY_TOKEN` and optionally `APIFY_BACKUP_TOKENS` in the backend's secret settings for both the web process and worker. Environment variables take priority over the corresponding file settings. Finish active jobs before retiring a token they use.

### Requirements

- Local scraper, planner and analytics: Python 3.10 or later. The default local database is SQLite.
- Install the packages in `requirements.txt` before starting the app. Legacy encrypted credentials use Python’s `cryptography` package or Node.js 18+.
- Video: FFmpeg and FFprobe with H.264 and AAC support. Text overlays also use Pillow and a supported system font.
- Forecast training: scikit-learn, plus eligible measurements from actual published posts.

### First collection

1. Open **Content Scraper**, choose Instagram or TikTok and enter creator usernames separated by commas or new lines. You can also select a saved creator group.
2. Choose the media types, date window and posts per creator. Review the credit estimate beside **Start collection**, then select the button and confirm to start the Apify run.
3. Open **Post details** to inspect the score, equation, source, coverage and unavailable metrics. Use the result filters, select rows and export a CSV.
4. Choose **Plan Content From This Post**. The source link and caption seed the reference link and concept. The saved score stays attached. Each plan starts with **Overall idea**, **Caption**, **Status** and **Finished link**. Reference plans include a link and three optional concept boxes beside the new idea. Choose **Add field** or **Add reference field** to create a text box with your own name. Rename or remove a field as needed. Any reference, including an unfinished link, saves as entered. HTTP and HTTPS links from any site open from Plan details.
5. In **Account Analytics**, add an account. In the organizer, choose **Log Published Post**. Enter the real publication URL and observation time. Saving links the publication to the idea and marks the plan complete. Add later measurements through **Details** to see a post develop over time.

### Score a reference

In **Content Organizer**, open a reference idea, enter a public Instagram post or Reel link, then expand **Reference video score**. Select **Calculate reference score** to see the cost, then **Run reference score**. The result stays with that link when you reopen the idea. The lookup uses the server’s Apify key.

### Live scraping during testing

Testing is the default for local and Docker runs. Every workspace has unlimited test credits. The estimate beside **Start collection** updates with the creator list, platform, date filter and post limit. New live test collections send no dollar cap to Apify. The host pays provider usage. Launchpad validates and deduplicates usernames and queues each creator separately.

Estimates use 1,000 test credits per dollar at twice the estimated provider cost, rounded up once per collection. One Instagram profile including About account estimates 20 credits. One dated TikTok profile with ten results and video downloads estimates 128 credits. Apify reports actual usage after the run. [Instagram event rates](https://apify.com/apify/instagram-profile-scraper/pricing) · [TikTok event rates](https://apify.com/clockworks/tiktok-scraper/pricing)

**Creator Groups → Scraped competitors** lists account profiles, including followers, following and the reported join date. Each result links to available post, audio and thumbnail downloads. Multiple carousel slides download together as a ZIP. Expired provider media may require a fresh scrape.

**Account Analytics → Add account** offers manual entry and live profile lookups. Refresh a tracked profile with Apify to add a follower observation. Each logged post measurement accepts a profile visit count.

### Optional existing prepaid mode

An operator who explicitly sets `LAUNCHPAD_REQUIRE_CREDITS=1` enables the existing prepaid wallets. Those wallets use their original $0.01 unit and a provider limit backing each reservation. The default test setup has no checkout or balance requirement.

For metered runs, Scrape History shows reserved, charged and released credits. If Apify omits the final cost or a submission outcome is uncertain, Launchpad holds the reservation for review. After verifying the full run cost in Apify, the operator runs `python3 manage.py settle JOB_ID VERIFIED_USD`. A verified zero releases the full hold.

The server sends provider tokens in authorization headers. A definitive HTTP 401 on submission tries the next key from the same owner's list. After Apify accepts a run, the worker uses the original key. New jobs use the exact actor IDs listed in the scoring guide. Instagram research reads `latestPosts` from each profile. TikTok research reads the creator’s latest posts. The planner sends one saved Instagram permalink to the post-details actor. [Actor inputs, metrics and equations](SCORING.md)

### Upgrading an existing install

Put the host's token in the new .env file before starting new live scrapes. Personal keys from the previous release stay private to their original workspace. Already queued jobs use their original credential source. For legacy token cleanup, keep the existing vault, database and master key together with access to their backups. The server reads new tokens directly from .env or its deployment environment.

Existing content plans retain their text and reference scores. Filled boxes from the previous organizer appear as editable named fields. Empty legacy boxes disappear. A new manual plan takes its platform from the account selected when logging a publication.

### Missing metrics and formulas

TikTok scores compare views with the median of at least five other posts from the same creator, format and age range. Open **Post details** to see the usual views, how many posts qualified and the engagement calculation. With too few comparisons, posts with views and visible interactions receive an engagement-only score. Reopen a saved TikTok scrape to see the updated scores.

Every score shows the exact equation, observed values, availability labels, score family and version. True zeros count. Hidden likes, disabled comments, unsupported fields and unavailable data retain distinct labels. TikTok's standard actor play count supplies the view signal once. The Instagram profile catalog covers 27 patterns, the TikTok research catalog covers 2,187, and the Instagram reference catalog covers 19,683. The two manual-entry catalogs each cover 19,683. Download the CSVs from **Settings**, or open the copies under `formulas/` in the ZIP.

[Scoring rules and worked examples](SCORING.md)

### Other tools

- **Creator Groups** supports creating, editing, combining and reusing named lists.
- **Scrape History** stores settings, status, counts, warnings and known cost. Reusing settings opens a reviewable run form.
- **Settings** switches between light and dark mode. The left navigation becomes a stacked drawer on small screens.
- **Video Editor** accepts MP4, MOV and WebM uploads. Scrub the horizontal timeline, cut a range, split at the playhead, delete, drag clips, randomize framing, change volume or mute, place timed text, adjust framing and color, then save the project and queue exports. The first variation follows the exact edit. Later variations add a seeded zoom of up to 2.5%, 6% or 12%, a horizontal crop shift within the same fraction, and a brightness shift up to one-third of that fraction. Export 1 to 10 versions. Originals are separate from renders.
- **Forecast lab** on Account Analytics evaluates a 24-hour view estimate once one platform has 60 eligible real posts. Enter measured views at ages 1–6 hours and 23–25 hours. The lab displays the sample count, chronological evaluation, active model, workspace forecasts and historical error.
- **YouTube** shows channel analytics after Google sign-in. **Script Analyzer** reviews scripts locally and supports Gemini when configured.

### Connect your YouTube channel locally

Enable YouTube Data API v3 and YouTube Analytics API in your Google Cloud project. Set up the OAuth consent screen and create a Web application OAuth client. If the app is in testing, add your Google account as a test user. Register the exact callback for your Launchpad address, usually `http://127.0.0.1:8800/auth/callback`.

Add `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` to the private `.env` beside `run.py`, one `NAME=value` per line. Restart Launchpad, open YouTube, and select the connect button. Script Analyzer works locally without Google sign-in.

### PostgreSQL via Docker Compose

Start Docker Desktop. In the same terminal, create workspace-local environment secrets for the initial database and vault. These commands write no secrets into source files and print no secret values:

```sh
export LAUNCHPAD_DB_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export LAUNCHPAD_MASTER_KEY="$(python3 -c 'import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())')"
docker compose up --build
```

For subsequent starts, load the **same** database password and master key from your password manager or secret manager. Use a standard base64 32-byte master key (including its padding). Keep a recoverable copy before entering live credentials. Compose uses PostgreSQL, a migration job, a web service and a separate durable-queue worker. The web port only listens on the Mac's loopback. Named volumes hold the database, private media and encrypted credentials. `docker compose stop` preserves these volumes. For operator commands on this stack, use `docker compose exec app python manage.py` followed by the command and arguments.

### Checks and project guide

```sh
python3 -m unittest discover -s tests -v
node --test tests/frontend.test.mjs
python3 -m tests.benchmark
```

For a live-browser test on a development machine: install the Python `playwright` package, run `python3 -m playwright install chromium`, then `python3 tests/browser_flow.py`. The browser test uses a temporary database and a local app server. CI also exercises a disposable PostgreSQL instance.

[Architecture and implementation decisions](ARCHITECTURE.md) · [API and data model](API.md) · [Validation, costs and deployment scope](VALIDATION.md)

### Optional private S3 exports

Set `LAUNCHPAD_EXPORT_BUCKET` in the application and worker environment and grant their service identities access to the `launchpad/exports/` prefix. Python dependencies include boto3. The worker uses conditional writes and server-side encryption. Downloads still pass through the workspace authorization check, including range requests. A new deployment can provision the bucket and prefix-scoped policy using `infra/exports.tf`; review a Terraform plan and billing before applying. No AWS credentials or resources are included. Uploaded originals and render scratch space still need a shared private volume.
