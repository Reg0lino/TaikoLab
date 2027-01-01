// Report matrix visibility to the native exit prompt, without changing chart state.
(() => {
  const modal = document.getElementById("sectionMatrixModal");
  let last = null;
  function report(open, force = false) {
    if (typeof window.taikolabSetMatrixOpen !== "function") return;
    if (!force && last === open) return;
    last = open;
    try {
      Promise.resolve(window.taikolabSetMatrixOpen(open)).catch(() => { last = null; });
    } catch (_) { last = null; }
  }
  const sync = () => report(Boolean(modal && !modal.classList.contains("hidden")));
  if (modal) new MutationObserver(sync).observe(modal, {attributes: true, attributeFilter: ["class"]});
  // Also clear state on Auto Builder entry and editor navigation.
  sync();
  window.addEventListener("pageshow", () => report(Boolean(modal && !modal.classList.contains("hidden")), true));
  window.addEventListener("pagehide", () => report(false, true));
})();
