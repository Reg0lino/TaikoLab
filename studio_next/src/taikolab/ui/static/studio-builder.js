// Builder-only layout. Existing controls, field listeners and profile persistence remain intact.
(() => {
  // Shared playability.js creates these once; move the live fields, not copies.
  const mount = document.querySelector("#advancedPlayability [data-hori-controls]");
  const originalGrid = mount?.querySelector(".hori-grid");
  if (originalGrid) {
    const moves = [];
    for (const [rowId, prefix] of [["studioNpsRow", "max_nps_"], ["studioGapRow", "min_gap_ms_"]]) {
      for (const course of ["easy", "normal", "hard", "oni", "ura"]) {
        const field = originalGrid.querySelector('input[aria-label="' + (prefix + course).replaceAll("_", " ") + '"]');
        const destination = document.querySelector("#" + rowId + ' [data-hori-course="' + course + '"]');
        if (field && destination) moves.push([field.closest(".hori-field"), destination]);
      }
    }
    // All-or-nothing: if a future shared widget changes, leave its controls accessible in Advanced.
    if (moves.length === 10 && moves.every(([field, destination]) => field && destination)) {
      for (const [field, destination] of moves) destination.append(field);
      originalGrid.closest(".hori-wrap").hidden = true;
    } else {
      for (const id of ["studioNpsRow", "studioGapRow"]) document.getElementById(id)?.remove();
    }
  }
  const tabs = [...document.querySelectorAll(".studio-tabs [role=tab]")];
  function activate(tab, focus=false) {
    for (const item of tabs) {
      const active = item === tab;
      item.setAttribute("aria-selected", String(active));
      item.tabIndex = active ? 0 : -1;
      document.getElementById(item.getAttribute("aria-controls")).hidden = !active;
    }
    if (focus) tab.focus();
  }
  tabs.forEach((tab,i) => {
    tab.addEventListener("click", () => activate(tab));
    tab.addEventListener("keydown", event => {
      const target = ({ArrowLeft:(i+tabs.length-1)%tabs.length,ArrowRight:(i+1)%tabs.length,Home:0,End:tabs.length-1})[event.key];
      if (target === undefined) return;
      event.preventDefault(); activate(tabs[target], true);
    });
  });
})();
