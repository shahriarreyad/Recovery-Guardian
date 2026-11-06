/* Chart.js defaults for the dark theme + a small registry so charts can be re-rendered. */
(function () {
  const COLORS = {
    blue: '#3b82f6', cyan: '#22d3ee', green: '#10b981', amber: '#f59e0b', red: '#ef4444', violet: '#a78bfa',
    grid: 'rgba(148,163,184,.12)', text: '#9ca3af',
  };
  if (window.Chart) {
    Chart.defaults.color = COLORS.text;
    Chart.defaults.font.family = 'Inter, "Segoe UI", system-ui, sans-serif';
    Chart.defaults.borderColor = COLORS.grid;
    Chart.defaults.plugins.legend.labels.boxWidth = 12;
    Chart.defaults.maintainAspectRatio = false;
  }
  const charts = {};
  window.Charts = {
    COLORS,
    draw(id, config) {
      if (!window.Chart) {
        const el = document.getElementById(id);
        if (el) el.parentElement.innerHTML = '<div class="empty">Chart library not loaded (frontend/vendor/chart.umd.min.js).</div>';
        return null;
      }
      if (charts[id]) charts[id].destroy();
      charts[id] = new Chart(document.getElementById(id), config);
      return charts[id];
    },
  };
})();
