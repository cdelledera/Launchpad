function showPage(pageId) {
  document
    .querySelectorAll(".page")
    .forEach((p) => p.classList.remove("active"));
  document.getElementById(pageId).classList.add("active");
}

function simulateOAuth() {
  window.location.href = "/auth/login";
}

window.addEventListener("DOMContentLoaded", async () => {
  const res = await fetch("/api/status");
  const data = await res.json();
  if (data.connected) {
    document.getElementById("connect-section").classList.add("hidden");
    document.getElementById("analytics-section").classList.remove("hidden");
  }
});

function addIdea() {
  const title = document.getElementById("video-title").value;
  const status = document.getElementById("video-status").value;
  if (!title) return alert("Please enter a video title.");
  const list = document.getElementById("ideas-list");
  const card = document.createElement("div");
  card.className = "idea-card";
  card.innerHTML = `<h4>${title}</h4><p>Status:${status}</p>`;
  list.prepend(card);
  document.getElementById("video-title").value = "";
  document.getElementById("video-desc").value = "";
}

function analyzeScript() {
  const script = document.getElementById("script-input").value;
  if (script.length < 20)
    return alert("Please paste a longer script to analyze.");
  document.getElementById("analysis-results").classList.remove("hidden");
}
