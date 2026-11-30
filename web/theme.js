try {
  const value = localStorage.getItem("launchpad-theme");
  document.documentElement.dataset.theme = value === "dark" || value === "light" ? value :
    (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
} catch { document.documentElement.dataset.theme = "light"; }
