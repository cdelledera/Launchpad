# Launchpad scoring formulas

Each scrape uses the fields published by its own actor. Open **Post details** or **Reference video score** to see the exact equation, inputs and availability for one observation. A score describes the observed performance. A score of 70 does not imply a 70% probability of going viral.

| Source | Actor ID | Available scoring inputs | CSV scenarios |
|---|---|---|---:|
| [Instagram Profile Scraper](https://apify.com/apify/instagram-profile-scraper) | `dSCLg0C3YEZ83HzYX` | `followersCount` on the profile, then `timestamp`, `likesCount`, `commentsCount` and optional `videoViewCount` on each recent post | 243 |
| [TikTok Scraper](https://apify.com/clockworks/tiktok-scraper) | `GdWCkxBtKWOsKjdch` | `playCount` (views), `diggCount` (likes), `commentCount`, `collectCount` (saves), `shareCount`, `authorMeta.fans` and `createTimeISO` or `createTime` | 2,187 |
| [Instagram Post & Reel Details](https://apify.com/data-slayer/instagram-post-details) | `LjQn99w1uTJa26p3T` | `view_count`, `play_count`, `like_count`, `comment_count`, `save_count`, `share_count`, `repost_count`, `owner_follower_count` and `posted_at` or `taken_at`. The actor supplies availability flags for saves and shares. | 19,683 |

### Reading each equation

`F` is the observed follower count. `A = √(24 / max(age in hours, 6))` when age is known, otherwise `A = 1`. `S(x) = 100x / (1+x)` brings a nonnegative ratio onto a 0–100 scale. Build `W` from the visible terms in each actor's formula. If every interaction is unavailable, `W` is unknown. An observed zero stays in the equation.

### Instagram profiles

`W = likes + 2 × comments`. The actor returns up to 12 recent posts per profile. Date and format filters apply within those posts. The profile follower count applies to posts by that creator. Carousel slides do not become separate posts.

| Available evidence | Equation |
|---|---|
| Positive F, observed views V and W | `S(A × (V/F + W/(0.05F)) / 2)` |
| Positive F, W available, views unavailable | `S(A × W/(0.05F))` |
| Positive F, V available, W unavailable | `S(A × V/F)` |
| F unavailable or zero, positive V and observed W | `S(W/(0.05V))` |
| Insufficient evidence or zero views with positive activity | N/A |

The 5% reference level is a design choice. Five weighted interactions per 100 followers at 24 hours gives a photo a score of 50. For example, 40 likes and five comments on a photo with 1,000 followers gives `W = 50` and a score of 50. If only those five comments are visible, `W = 10` and the score is 16.67. The comparison group records the difference in coverage.

### TikTok research and Instagram references

TikTok uses `W = likes + 2 × comments + 3 × saves + 5 × shares`. `D = playCount` supplies the view count once. Repost counts and independent replay counts have no term in this model.

An Instagram reference uses `W = likes + 2 × comments + 3 × saves + 5 × shares + 5 × reposts`. Use reported views for `D`, or use plays when views are unavailable. Both counts may describe overlapping plays. There is no replay multiplier. An explicit `currently_unavailable` flag excludes the affected count even when a numeric placeholder is zero.

| Available evidence | Equation |
|---|---|
| Positive F, positive D, W available | `S((D/F) × A × (1 + min(W/D, 1)))` |
| Positive F, positive D, W unavailable | `S((D/F) × A)` |
| Positive F, D unavailable, W available | `S((W/F) × A)` |
| F unavailable or zero, positive D and observed W | `100 × min(W/D, 1)` |
| Observed zero D, positive F, no conflicting positive activity | 0 |
| Zero D with positive activity, or insufficient evidence | N/A |

For a reference with 2,000 plays, no views, 1,000 followers, five reposts, zero saves and all other interactions unavailable, `W = 25`. With unknown age the score is 66.94. An actor error or a mismatched post produces a failed lookup. A matching post with insufficient data shows N/A.

### Complete actor catalogs

Settings and the `formulas/` folder provide `instagram-profile.csv`, `tiktok-post.csv` and `instagram-reference.csv`. Every supported field takes one of three numeric states: missing, measured zero or measured positive. The catalogs cover all 22,113 combinations. Hidden, disabled, invalid, unsupported and unreported states retain separate labels in each score. When several reasons all remove a term, they share its equation. Each score keeps its model, method and observed-field mask for comparisons. Existing snapshots retain their original version.

## Manual inputs and stored LP-2.0 scores

1. Preserve observed zeros. Keep hidden, disabled, not reported, not applicable and invalid inputs as separate availability states. There is no redistribution or inflation of interaction weights. A provider omission alone does not establish why a field is absent.
2. Build W from the available subset of likes, comments, saves, shares and reposts, using weights 1, 2, 3, 5 and 5. With no visible interaction metrics, W is unknown. With at least one measured zero and all remaining visible counts zero, W is zero.
3. Set D to reported views. When views are unavailable, an independently reported play count is an exposure proxy. Do not replace a measured zero with plays. The default TikTok actor's playCount is the view signal and cannot supply its own replay bonus.
4. Use A = sqrt(24 / max(age in hours, 6)) if publication age is valid. Otherwise omit A. A zero-hour observation uses the six-hour floor. An observation before publication has invalid age.
5. Use B = 0.25 × clamp(plays/views − 1, 0, 1) only with positive views and a separate observed play count. Omit the bonus when unavailable. Record when a measured ratio produces a genuine zero bonus.
6. Positive activity and explicitly zero exposure conflict. Return N/A pending a consistent observation. A genuine zero exposure with a positive follower count and no conflicting positive activity has reach score zero. Omit zero-denominator adjustments.

| Available evidence | Formula | Family |
|---|---|---|
| D available, F positive | x = (D/F) × A × (1 + min(W/D,1)) × (1+B). Score = 100x/(1+x). Omit unavailable adjustments. | View reach or play reach |
| D absent, F positive and W available | x = (W/F) × A. Score = 100x/(1+x). | Interactions per follower |
| D positive, F missing or zero and W available | 100 × min(W/D,1). Neither age nor replay adjusts an engagement rate. | Interactions per exposure |
| No valid denominator, conflicting zero, or insufficient evidence | N/A. Show observed counts and W when known. | Unscored |

W/D uses weighted interactions per exposure, not the percentage of distinct viewers who engaged. Missing interactions leave a partial observed total. For comparable rankings, match platform, family, algorithm version and the observed-input mask. A proxy score of 70 is not interchangeable with a reach score of 70. Missing-not-at-random engagement can bias a ranking even with the same mask.

### Manual examples

- Hidden likes and disabled comments, with only saves and shares visible: W = 3 × saves + 5 × shares. At 10,000 views, 5,000 followers, 24 hours old, 12,500 independent plays, 20 saves and 10 shares, the view-reach score is 68.24.
- Only likes visible at zero: W = likes = 0. If likes are hidden instead and every other interaction is missing, W is unknown. Neither case invents an interaction.
- Followers missing, 1,000 views, six comments and no other engagement: W = 12 and the engagement-only proxy is 1.2. If followers become available, calculate a new observation in the reach family.
- Missing views, 1,200 plays, 600 followers, known age 24 hours, no interactions: play-reach score is 66.67. Omit replay bonus.
- A photo with no view or play counts, 1,000 followers, 20 likes and five saves, unknown age: W = 35, x = 0.035, interaction-per-follower proxy = 3.38.
- Only shares or no usable counts, with neither exposure nor followers: no normalized score. A report of 0 views and 15 likes is also unscored, for a different reason.

### Manual catalogs

There are 32 possible observed engagement subsets. Combined with views, followers, independent plays and age, there are 512 available/unavailable masks. The catalog expands every input to unknown, observed zero and observed positive: 3^9 = 19,683 numeric state patterns per platform. Different privacy reasons that remove the same term have the same arithmetic and different labels. Positive values still follow continuous min/max rules for replay, saturation and age. The CSV lists the actual symbolic expression for each numeric state pattern, not a claim that every expression is algebraically distinct.
