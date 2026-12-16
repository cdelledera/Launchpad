# Appendix: Launchpad

**Project Title:** Launchpad
**Team Name:** Evilgoons  
**Team Members:** Jordan Lee, Christian Dell'Edera, Jerry Huang, Nicholas Ting

---

## 1. Team Contributions

* **Christian Dell'Edera — Lead Programmer (30%):** Built the **YouTube OAuth 2.0 Connection** and **Channel Analytics** view so creators can sign in with Google using read-only permissions and pull live median views, subscribers, 90-day retention, and recent video performance directly into Launchpad. Built the **Script Analyzer** so creators can paste a draft script and get a Script Score (out of 100), hook feedback, hook rewrites, retention drop-off risks, and B-roll/visual cues. Handled core backend setup, environment/FFmpeg troubleshooting, and final integration.
* **Jordan Lee — QA Tester & Data Lead (30%):** Built the **Content Scraper** and **Creator Groups** features so users can track Instagram and TikTok accounts in reusable groups, see upfront credit estimates (such as 325 credits for a 5-creator run), inspect post metrics, and send posts directly into the Content Organizer. Built out the **Video Editor** controls (timeline cuts, text overlays, framing/lighting adjustments, and export variations) and maintained the frontend and Playwright browser tests.
* **Nicholas Ting — Researcher & Algorithm Design (20%):** Researched short-form engagement patterns across Instagram, TikTok, and YouTube. Designed the scoring logic behind the 0–100 **Virality Score** shown on scraped posts and supported the **Account Analytics** tracking and Forecast Lab comparison logic, handling edge cases across accounts of different sizes.
* **Jerry Huang — UI/UX Designer (20%):** Designed the workspace layout, sidebar navigation (Dashboard, Content Scraper, Scrape History, Creator Groups, Content Organizer, Account Analytics, Video Editor, YouTube, Script Analyzer, and Settings), and dark-mode visual design. Styled the reference-to-idea planner cards, YouTube KPI cards, and recent-video bar charts so metrics stay easy to read.

## 2. Technical Concepts Used

* **OAuth 2.0 & External APIs:** Used read-only Google OAuth 2.0 so creators connect YouTube accounts without sharing or storing passwords, with built-in upfront checks for OAuth credentials and redirect URIs before pulling live data from YouTube's APIs.
* **AI Script Analysis (`google-genai`):** Connected the backend to Google Gemini to analyze draft scripts and return structured feedback—a numeric Script Score, word count and duration estimate, hook feedback, hook rewrites, drop-off risks, and timestamped B-roll cues.
* **Browser Video Editing (FFmpeg & FFprobe):** Supports uploading MP4, MOV, or WebM videos (up to 100 MB and 15 minutes), making non-destructive timeline cuts, adding text overlays, adjusting aspect ratio, crop, zoom, brightness, contrast, and saturation, generating export variations, and optionally stripping private metadata before rendering in the background with `ffmpeg`.
* **REST API, Background Jobs & Credit Quoting:** Built a Python web server with `/api/` routes and background workers so competitor scrapes and video renders do not freeze the browser, while estimating credit usage upfront before running a collection.
* **Local Database Storage:** Used SQLite with SQL migration files to save creator groups, reference drafts, published post logs, and analytics locally, keeping the schema ready for cloud PostgreSQL when scaling.
* **Automated Testing & CI:** Used GitHub Actions to run Python tests, JavaScript frontend tests, `pip-audit` security checks, and Playwright Chromium tests that walk through the live workspace automatically.

## 3. Challenges and Solutions

* **Recruiting External Pilot Testers Within the Semester:** We initially planned to recruit 5 campus creators to connect their accounts and backtest 30 historical videos before submission, but the short semester timeline and hesitation around linking live channels to a student MVP delayed outside sign-ups. *Solution:* We verified live OAuth sync on Christian's real YouTube channel, tested competitor collection against real public TikTok accounts (such as `@mrbeast`, `@khaby.lame`, and `@nick.digiovanni`), and shaped our next phase around a low-friction *"Join the pilot with one post you want to make"* offer.
* **Environment Setup & Media Dependencies:** Moving the project across teammates' computers caused issues when `.env` credentials were missing, Python ran outside the virtual environment (`google-genai` import errors), `pip-audit` flagged an outdated `cryptography` version, or `ffmpeg`/`ffprobe` were missing for the Video Editor. *Solution:* We added built-in OAuth setup checks that display clear instructions when keys are missing, upgraded `cryptography>=50.0.0`, added `ffmpeg` installation to GitHub Actions, and included quick-start scripts for Windows and Mac.
* **Merging Team Features Without Breaking Tests:** Combining Jordan's updates to Content Scraper, Creator Groups, Content Organizer, and the Video Editor with Christian's OAuth and Script Analyzer code temporarily broke automated Playwright selectors when dialog labels changed. *Solution:* We audited the code changes file-by-file and updated the browser test locators to match the final UI, bringing CI checks back to green.

## 4. Viability Testing: Validating the Idea in Practice

* **Live YouTube OAuth Sync:** Connected Christian's live YouTube account through Google OAuth 2.0 and confirmed that Launchpad automatically pulls median views, subscribers, 90-day retention, and recent video performance charts without manual CSV exports.
* **Real Competitor Collection & Idea Planning:** Ran live TikTok collections across major creator accounts (such as `@nick.digiovanni` and `@mrbeast`) to confirm upfront credit estimation (`325 estimated credits`), post virality scoring (e.g., `64.18/100`), and one-click conversion into structured reference plans inside the Content Organizer.
* **Script Analyzer & End-to-End Automated Checks:** Tested real draft revisions in the Script Analyzer (comparing a weak opening against a question-based hook with full score breakdowns and B-roll cues) and validated the workspace automatically through our Playwright Chromium test suite.
* **Pricing & Next Validation Step:** Checking our $10 Creator / $19 Studio / $49 Pro plans against tools like vidIQ ($19/mo) and TubeBuddy ($15/mo) confirmed a strong value proposition for an all-in-one multi-platform workspace. Onboarding external creators through our "one post" pilot and completing the Spearman's ρ score backtest are our immediate next steps.

## 5. Citations and External Resources

* **Goldman Sachs Research (2023):** *The Creator Economy Could Approach Half-a-Trillion Dollars by 2027* — projects ~$480B by 2027 and notes ~4% of 50 million creators earn over $100K/year. <https://www.goldmansachs.com/intelligence/pages/the-creator-economy-could-approach-half-a-trillion-dollars-by-2027.html>
* **Salganik, Dodds, & Watts (2006):** *Experimental Study of Inequality and Unpredictability in an Artificial Cultural Market*, *Science*, 311(5762), 854–856. <https://www.science.org/doi/10.1126/science.1121066>
* **Google Developers:** YouTube Data API v3 & YouTube Analytics API Documentation. <https://developers.google.com/youtube/analytics>
* **Google AI for Developers:** Gemini API & `google-genai` Python SDK Documentation. <https://ai.google.dev/gemini-api/docs>
* **FFmpeg & Playwright Documentation:** <https://ffmpeg.org/documentation.html> and <https://playwright.dev/python/>
* **Competitor Pricing Baselines (Checked October 2026):** vidIQ (<https://vidiq.com/plans/>), TubeBuddy (<https://www.tubebuddy.com/pricing/>), and OpusClip (<https://www.opus.pro/>).

## 6. Reflections and Learning

Building Launchpad showed us how much a product evolves between an early proposal and a working application. Starting from a narrow analytics pitch, we expanded into a complete workspace covering Instagram, TikTok, and YouTube competitor research, idea planning, script feedback, video editing, and live OAuth channel metrics in one workflow.

We also learned that making an app easy to run on someone else's computer is just as important as adding new features. Working as a team of four showed us how much clear communication and regular testing save time when merging everyone's code together. Looking back, we would start getting feedback from real creators much earlier so their input could shape the app while we were still building it.
