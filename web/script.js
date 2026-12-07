function showPage(pageId) {
  document
    .querySelectorAll(".page")
    .forEach((p) => p.classList.remove("active"));
  const target = document.getElementById(pageId);
  if (target) target.classList.add("active");
}

function simulateOAuth() {
  window.location.href = "/auth/login";
}

async function analyzeScript() {
  const scriptText = document.getElementById("script-input").value.trim();
  const btn = document.getElementById("analyze-script");
  const resultsDiv = document.getElementById("analysis-results");

  if (scriptText.length < 20) {
    alert("Please paste a longer script to analyze.");
    return;
  }

  btn.disabled = true;
  btn.textContent = "Analyzing...";
  resultsDiv.classList.remove("hidden");
  resultsDiv.innerHTML = `<p>Analyzing pacing, hook strength, and retention risks...</p>`;

  try {
    const res = await fetch("/api/analyze-script", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Launchpad": "1",
      },
      body: JSON.stringify({ script: scriptText }),
    });
    const data = await res.json();
    if (!res.ok || data.error)
      throw new Error(data.error || "Analysis failed.");

    if (!data.is_valid_script) {
      resultsDiv.innerHTML = `
        <h3>Analysis Results</h3>
        <div class="alert alert-warning">⚠️ ${data.summary || "This doesn't look like a valid video script."}</div>
      `;
      return;
    }

    const listItems = (arr) =>
      (arr || []).map((item) => `<li>${item}</li>`).join("");

    resultsDiv.innerHTML = `
      <h3>Script Score: ${data.score}/100 (${data.word_count} words · ~${data.estimated_seconds}s)</h3>
      <div class="alert ${data.score >= 75 ? "alert-success" : "alert-warning"}">${data.summary}</div>
      <p><strong>Hook Feedback:</strong> ${data.hook_feedback}</p>
      ${data.hook_rewrites?.length ? `<h4>Hook Rewrites</h4><ul>${listItems(data.hook_rewrites)}</ul>` : ""}
      ${data.retention_risks?.length ? `<h4>Retention Drop-Off Risks</h4><ul>${listItems(data.retention_risks)}</ul>` : ""}
      ${data.broll_cues?.length ? `<h4>B-Roll & Visual Cues</h4><ul>${listItems(data.broll_cues)}</ul>` : ""}
    `;
  } catch (err) {
    resultsDiv.innerHTML = `<div class="alert alert-warning">⚠️ ${err.message}</div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = "Analyze Script";
  }
}

async function loadYouTubeAnalytics() {
  const titleEl = document.getElementById("yt-channel-title");
  const medianEl = document.getElementById("yt-median-views");
  const subsEl = document.getElementById("yt-subscribers");
  const retentionEl = document.getElementById("yt-retention");
  const chartEl = document.getElementById("yt-bar-chart");

  if (medianEl) medianEl.textContent = "Loading...";

  try {
    const res = await fetch("/api/youtube/analytics");
    const data = await res.json();
    if (!res.ok || data.error)
      throw new Error(data.error || "Failed to load analytics");

    if (titleEl && data.channel_title) {
      titleEl.textContent = `${data.channel_title} — Channel Analytics`;
    }
    if (medianEl)
      medianEl.textContent = Number(data.median_views || 0).toLocaleString();
    if (subsEl)
      subsEl.textContent = Number(data.subscribers || 0).toLocaleString();
    if (retentionEl)
      retentionEl.textContent = data.retention ? `${data.retention}%` : "N/A";

    if (chartEl) {
      chartEl.innerHTML = "";
      const videos = (data.recent_videos || []).slice(0, 6);
      if (videos.length === 0) {
        chartEl.textContent = "No recent uploads found on this channel.";
        return;
      }
      const maxViews = Math.max(...videos.map((v) => v.views), 1);
      videos.forEach((v) => {
        const bar = document.createElement("div");
        bar.className = "bar";
        bar.style.height = `${Math.max(10, Math.round((v.views / maxViews) * 100))}%`;
        bar.title = `${v.title} (${v.views.toLocaleString()} views)`;
        const label = document.createElement("span");
        label.textContent =
          v.title.length > 14 ? `${v.title.slice(0, 14)}…` : v.title;
        bar.appendChild(label);
        chartEl.appendChild(bar);
      });
    }
  } catch (err) {
    console.error("YouTube analytics fetch failed:", err);
    if (medianEl) medianEl.textContent = "Error";
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const connectBtn = document.getElementById("connect-youtube");
  if (connectBtn) connectBtn.addEventListener("click", simulateOAuth);

  const analyzeBtn = document.getElementById("analyze-script");
  if (analyzeBtn) analyzeBtn.addEventListener("click", analyzeScript);

  try {
    const res = await fetch("/api/status");
    const data = await res.json();
    if (data.connected) {
      const connectSection = document.getElementById("connect-section");
      const analyticsSection = document.getElementById("analytics-section");
      if (connectSection) connectSection.classList.add("hidden");
      if (analyticsSection) analyticsSection.classList.remove("hidden");
      await loadYouTubeAnalytics();
    }
  } catch (err) {
    console.error("Failed to check YouTube OAuth status:", err);
  }
});
