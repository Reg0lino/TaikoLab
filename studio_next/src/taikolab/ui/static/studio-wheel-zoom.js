// Studio owns zoom. Do not allow Chromium's document zoom to compete with it.
document.addEventListener("wheel", e => {
  if (!e.ctrlKey && !e.metaKey) return;
  const target=e.target;
  // Existing non-passive highway handler owns this gesture.
  e.preventDefault();
  if (target.closest?.("#taikoCanvas")) return;
  if (target.closest?.("#waveform")) {
    const slider=document.getElementById("waveZoom");
    if (!slider || !e.deltaY) return;
    const step=Number(slider.step)||10;
    slider.value=String(Math.max(Number(slider.min),Math.min(Number(slider.max),
      Number(slider.value)+(e.deltaY<0?step:-step))));
    slider.dispatchEvent(new Event("input",{bubbles:true}));
  }
  e.stopPropagation();
},{capture:true,passive:false});
