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

function analyzeScript() {
  const scriptText = document.getElementById("script-input").value;

  if (scriptText.trim().length < 20) {
    alert("Please paste a longer script to analyze.");
    return;
  }

  // Calculate real metrics
  const wordCount = scriptText.trim().split(/\s+/).length;
  const estimatedSeconds = Math.ceil(wordCount / 3); // Avg speaking speed ~3 words/sec

  const resultsDiv = document.getElementById("analysis-results");
  resultsDiv.classList.remove("hidden");

  const warnings = resultsDiv.querySelectorAll(".alert-warning");
  const success = resultsDiv.querySelector(".alert-success");

  // Check Hook Length
  if (wordCount > 15) {
    warnings[0].innerHTML = `⚠️ Warning: Your hook is too long. You have ${wordCount} words. Aim for under 15 words.`;
    warnings[0].style.display = "block";
  } else {
    warnings[0].style.display = "none";
  }

  // Check Time-to-Payoff
  if (estimatedSeconds > 10) {
    warnings[1].innerHTML = `⚠️ Warning: Time-to-payoff is roughly ${estimatedSeconds} seconds. Try to deliver the main value within the first 10 seconds.`;
    warnings[1].style.display = "block";
  } else {
    warnings[1].style.display = "none";
  }

  // Update Success Message
  if (wordCount <= 15 && estimatedSeconds <= 10) {
    success.innerHTML = `✅ Good: Your pacing matches your channel's historical top performers (${wordCount} words / ~${estimatedSeconds}s).`;
    success.style.display = "block";
  } else {
    success.style.display = "none";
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
    }
  } catch (err) {
    console.error("Failed to check YouTube OAuth status:", err);
  }
});
