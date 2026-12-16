# Final Proposal: Launchpad

**Project Title:** Launchpad — A Workspace for Creators on Instagram, TikTok, and YouTube  
**Team Name:** Evilgoons  
**Team Members:** Jordan Lee, Christian Dell'Edera, Jerry Huang, Nicholas Ting  
**Category:** Social Media / Creator Tools

---

## 1. Problem Statement

Many aspiring and mid-tier content creators struggle to figure out what makes a short-form video perform well on Instagram, TikTok, and YouTube. Without clear data on competitor formats, hooks, pacing, and their own channel metrics, creators bounce between disconnected apps and end up guessing—leading to wasted filming time and inconsistent audience growth.

## 2. Solution (MVP Description)

Launchpad is an all-in-one creator workspace that helps social media creators find their next video idea, organize upcoming posts, improve scripts before filming, edit clips, and track channel performance in one place. Creators can track competitor accounts on Instagram and TikTok with upfront credit estimates and virality scores, turn saved reference posts into structured content plans, get scored feedback on draft scripts, assemble short-form edits in a built-in video editor, track account growth over time, and connect their own YouTube channel via read-only Google OAuth 2.0 for live analytics.

## 3. Target Market

Our target market is aspiring and mid-tier short-form creators on Instagram, TikTok, and YouTube. Goldman Sachs projects the creator economy could approach $480 billion by 2027, yet only about 4% of roughly 50 million creators earn over $100K per year. Because most creators are price-sensitive and work solo without a full production team, Launchpad focuses on affordable plans and a simple onboarding offer: *"Join the pilot with one post you want to make."*

## 4. Why It Is Valuable

Launchpad removes the guesswork and tool-switching from short-form production. Instead of scrolling aimlessly for ideas or only seeing analytics after a video underperforms, creators see which competitor posts earned high virality scores, adapt those concepts into structured plans, tighten weak hooks before filming, edit variations directly in the workspace, and monitor live channel results.

## 5. How We Will Make Money

Launchpad uses a monthly subscription model paired with usage-based credits for competitor research, always displaying the estimated credit cost before a search runs:

| Plan | Monthly Price | Monthly Credits |
| :--- | :--- | :--- |
| **Creator** | $10 | 5,000 |
| **Studio** | $19 | 12,000 |
| **Pro** | $49 | 34,000 |

* **One-Time Credit Pack:** $10 for 5,000 extra credits, available as an add-on with any plan.

**Initial Market Math:** Capturing 2% of a 100,000-creator target audience yields 2,000 paying subscribers. Assuming a realistic split of 60% Creator (1,200 × $10 = $12,000), 30% Studio (600 × $19 = $11,400), and 10% Pro (200 × $49 = $9,800), Launchpad generates **$33,200 in monthly recurring revenue**, before additional revenue from $10 one-time credit packs.

## 6. MVP Features (3 Core Pillars)

1. **Competitor Research & Content Planning (Content Scraper, Creator Groups, Content Organizer):** Track competitor accounts on Instagram and TikTok in saved Creator Groups, preview estimated credits before running a search, inspect post virality scores (out of 100) with views, likes, comments, saves, and shares, download reference media, and click *Plan Content From This Post* to turn any reference into a structured draft with status tracking.
2. **Pre-Filming Feedback & Video Assembly (Script Analyzer & Video Editor):** Paste a draft script into the Script Analyzer to receive a Script Score (out of 100), estimated runtime, hook feedback, hook rewrites, retention drop-off risks, and timestamped B-roll/visual cues; then upload MP4, MOV, or WebM clips (up to 100 MB and 15 minutes) into the Video Editor to make timeline cuts, add text overlays, adjust framing and lighting, generate export variations, and queue renders.
3. **Channel Performance Tracking (YouTube OAuth & Account Analytics):** Connect a YouTube channel via one-click read-only Google OAuth 2.0 to pull live median views, subscribers, 90-day retention, and recent video performance without manual CSV exports, alongside Account Analytics to track multiple Instagram/TikTok accounts, log published posts, monitor follower growth, and compare performance in the Forecast Lab.

## 7. Timeline and Division of Work

* **Week 1:** Christian researched the YouTube OAuth 2.0 flow and set up the core backend structure; Jordan designed the Content Scraper and Creator Groups data flow; Nicholas drafted the virality scoring logic and analytics metrics; Jerry wireframed the workspace sidebar and page layouts.
* **Week 2:** Christian built the YouTube OAuth connection and channel analytics backend; Jordan implemented competitor collection jobs, credit estimation, and Creator Groups; Nicholas refined post engagement scoring and Account Analytics tracking logic; Jerry built the frontend layouts for the Content Organizer and Analytics views.
* **Week 3:** Christian built and integrated the Script Analyzer backend (scoring, hook rewrites, drop-off risks, and visual cues); Jordan expanded the Video Editor features and wrote automated frontend/browser tests; Nicholas debugged scoring edge cases and Forecast Lab comparisons; Jerry refined dark-mode styling, stat cards, and charts.
* **Week 4:** All team members completed final integration, fixed environment and test issues, prepared the pitch deck and recorded demo, and finalized the proposal and appendix.

## 8. Team Roles and Responsibilities

* **Christian Dell'Edera — Lead Programmer (30%):** Core backend architecture, YouTube OAuth 2.0 connection and live channel analytics, Script Analyzer integration, backend debugging, and final integration.
* **Jordan Lee — QA Tester & Data Lead (30%):** Content Scraper, Creator Groups, Video Editor functionality, automated frontend and Playwright browser test suites, and end-to-end quality assurance.
* **Nicholas Ting — Researcher & Algorithm Design (20%):** Short-form engagement research, virality score logic and weighting, Account Analytics benchmarks, and edge-case testing.
* **Jerry Huang — UI/UX Designer (20%):** Workspace navigation, visual layout, dark-mode design, score displays, channel stat cards, and recent-video performance charts.

*(30% + 30% + 20% + 20% = 100%)*

## 9. Viability: How We Will Prove This Works

* **Pilot Program ("One Post" Onboarding):** Invite early campus and independent creators to join the pilot with a single video they want to make—walking them from competitor research and script scoring through editing and YouTube OAuth tracking. We will ask whether the virality score and script feedback saved production time and which monthly tier ($10 Creator, $19 Studio, or $49 Pro) fits their workflow.
* **Score Backtesting & Technical Validation:** Backtest our virality scoring against historical video sets (measuring rank correlation via Spearman's ρ) to confirm it surfaces repeatable high-performing concepts better than chance, while verifying core workflows via automated Playwright browser tests and live YouTube OAuth sync.
* **Competitive Analysis (Checked October 2026):** vidIQ ($19/mo) and TubeBuddy ($15/mo) focus primarily on YouTube SEO, OpusClip centers on clipping and a generalized Virality Score, and native Instagram/TikTok/YouTube analytics only show results after posting. Launchpad stands out by starting at $10/month and combining multi-platform competitor research, reference-to-idea planning, script feedback, basic video editing, and live channel analytics in one workspace.

## 10. Scalability: Roadmap from MVP to 100K Users

* **Phase 1 — MVP (Current Semester):** Local web workspace delivering the core feature set—Content Scraper, Creator Groups, Content Organizer, Video Editor, YouTube OAuth Connection, Account Analytics, and Script Analyzer—using local database storage and pilot onboarding.
* **Phase 2 — Paid Launch (Next 3 Months):** Deploy to hosted cloud infrastructure (managed PostgreSQL and cloud media storage), launch the $10 Creator / $19 Studio / $49 Pro plans and $10 credit packs, and ship an improved virality score, stronger Account Analytics, and expanded Video Editor tools while growing toward 5,000–10,000 users.
* **Phase 3 — AI Expansion & Scale to 100K Users (3–6+ Months):** Roll out multimodal AI capable of watching competitor posts to break down why they work, add an interactive AI creator chatbot, separate API servers from dedicated background worker queues for scraping and FFmpeg rendering, and scale to 50,000–100,000+ creators with mobile support.

## 11. Sources and References

* Goldman Sachs Research (2023), *The Creator Economy Could Approach Half-a-Trillion Dollars by 2027* (projecting $480B by 2027 and noting ~4% of 50M creators earn over $100K): <https://www.goldmansachs.com/intelligence/pages/the-creator-economy-could-approach-half-a-trillion-dollars-by-2027.html>
* Google Developers, *YouTube Data API v3 & YouTube Analytics API Documentation* (OAuth 2.0 and retention metrics): <https://developers.google.com/youtube/analytics>
* Google AI for Developers, *Gemini API & `google-genai` Python SDK Documentation*: <https://ai.google.dev/gemini-api/docs>
* vidIQ Pricing (Checked October 2026): <https://vidiq.com/plans/>
* TubeBuddy Pricing (Checked October 2026): <https://www.tubebuddy.com/pricing/>
* OpusClip (Checked October 2026): <https://www.opus.pro/>
* Salganik, Dodds, & Watts, *Science* (2006), *Experimental Study of Inequality and Unpredictability in an Artificial Cultural Market*: <https://www.science.org/doi/10.1126/science.1121066>
