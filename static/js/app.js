document.addEventListener("DOMContentLoaded", () => {
  const body = document.body;
  const themeButton = document.querySelector("[data-theme-toggle]");
  const savedTheme = localStorage.getItem("smarthire-theme");
  if (savedTheme === "dark") body.classList.add("dark-theme");
  if (savedTheme === "light") body.classList.remove("dark-theme");
  const updateThemeLabel = () => {
    const dark = body.classList.contains("dark-theme");
    const icon = document.querySelector("[data-theme-icon]");
    const label = document.querySelector("[data-theme-label]");
    if (icon) icon.textContent = dark ? "☀" : "◐";
    if (label) label.textContent = dark ? "Light mode" : "Dark mode";
    if (themeButton) themeButton.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
  };
  if (themeButton) {
    themeButton.addEventListener("click", () => {
      body.classList.toggle("dark-theme");
      localStorage.setItem("smarthire-theme", body.classList.contains("dark-theme") ? "dark" : "light");
      updateThemeLabel();
    });
  }
  updateThemeLabel();
  document.querySelectorAll("#main-navigation .nav-link").forEach(link => {
    link.addEventListener("click", () => {
      const navigation = document.querySelector("#main-navigation");
      if (navigation?.classList.contains("show") && window.bootstrap) {
        bootstrap.Collapse.getOrCreateInstance(navigation).hide();
      }
    });
  });
  document.querySelectorAll("input[type=file]").forEach(input => input.addEventListener("change", () => {
    const count = input.files.length;
    const button = input.closest("form")?.querySelector("button[type=submit]");
    if (button && count) button.textContent = `Process ${count} resume${count === 1 ? "" : "s"}`;
  }));
  document.querySelectorAll("form[data-loading]").forEach(form => form.addEventListener("submit", () => {
    const button = form.querySelector("button[type=submit]");
    if (button) { button.disabled = true; button.dataset.originalText = button.textContent; button.textContent = "Working…"; }
  }));
  const chartCanvas = document.getElementById("score-distribution");
  if (chartCanvas && window.Chart) {
    new Chart(chartCanvas, {
      type: "bar",
      data: {
        labels: ["0–39", "40–59", "60–79", "80–100"],
        datasets: [{ label: "Candidates", data: JSON.parse(chartCanvas.dataset.values), backgroundColor: ["#94a3b8", "#f59e0b", "#4263eb", "#1f8a5b"], borderRadius: 8 }]
      },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } }
    });
  }
});
