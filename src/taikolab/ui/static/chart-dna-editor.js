/* Loaded after app.js. Read-only course snapshot analytics, never changes model. */
(function () {
  "use strict";
  const button = document.getElementById("btnChartDna");
  const panel = document.getElementById("chartDnaPanel");
  let requestVersion = 0;
  function invalidate() {
    requestVersion++;
    panel.hidden = true;
    panel.replaceChildren();
    button.setAttribute("aria-expanded", "false");
    button.disabled = !getActiveCourse();
  }
  window.invalidateChartDna = invalidate;
  button.addEventListener("click", async () => {
    if (!panel.hidden) { invalidate(); return; }
    if (chartBuilderDraft) { showToast("Apply or discard Chart Rebuilder changes first."); return; }
    const course = getActiveCourse();
    if (!course) return;
    const version = ++requestVersion;
    const snapshot = JSON.stringify(course);
    const owner = state.data;
    const editSeq = state.editSeq;
    panel.hidden = false;
    button.setAttribute("aria-expanded", "true");
    panel.textContent = "Analyzing accepted chart…";
    const isCurrent = () => version === requestVersion && owner === state.data &&
      editSeq === state.editSeq && course === getActiveCourse() &&
      !chartBuilderDraft && snapshot === JSON.stringify(course);
    try {
      const response = await fetch("/api/chart-dna", {method:"POST", headers:{"Content-Type":"application/json"}, body:snapshot});
      if (!response.ok) throw new Error("Chart DNA analysis failed (" + response.status + ").");
      const result = await response.json();
      if (!isCurrent()) { if (version === requestVersion) invalidate(); return; }
      window.TaikoPatternVisuals.showReport(panel, result);
    } catch (err) {
      if (isCurrent()) panel.textContent = err.message || "Chart DNA analysis failed.";
      else if (version === requestVersion) invalidate();
    }
  });
  invalidate();
})();
