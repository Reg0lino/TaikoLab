/* Only presentation values are reversed. Stored thresholds remain unchanged. */
(function(root) {
  "use strict";
  const specs = {};
  for (const [ids,lo,hi,step] of [
    [["bigNoteInput","ctrlBigNote","secBigNoteThresh"],.60,.98,.02],
    [["vocalMinInput","ctrlVocalMin","secVocalMin"],.15,.84,.03],
    [["guitarMinInput","ctrlGuitarMin","secGuitarMin"],.20,.89,.03],
  ]) for (const id of ids) specs[id]={lo,hi,step,auto:id.startsWith("sec")};
  const round = v => Number(v.toFixed(6));
  function reflect(id,value) {
    const spec=specs[id], v=Number(value);
    if(!spec) return v;
    const {lo,hi,step,auto}=spec;
    if(auto && (value == null || v<lo-1e-7)) return round(lo-step);
    if(!Number.isFinite(v)) return v;
    const snapped=lo+Math.round((Math.max(lo,Math.min(hi,v))-lo)/step)*step;
    return round(lo+hi-snapped);
  }
  function format(id,value) {
    const {lo,hi,auto}=specs[id],v=Number(value);
    if(auto && v<lo-1e-7) return "Auto";
    return Math.round(100*(v-lo)/(hi-lo))+"%";
  }
  function syncBig(checkID,sliderID,resetID) {
    const check=document.getElementById(checkID),slider=document.getElementById(sliderID);
    if(!check || !slider) return;
    slider.disabled=!check.checked;
    const reset=resetID ? document.getElementById(resetID) :
      slider.closest(".slider-field")?.querySelector("button[data-reset=bigNote]");
    if(reset) reset.disabled=slider.disabled;
  }
  function bindBig(checkID,sliderID,resetID) {
    document.getElementById(checkID)?.addEventListener("change",()=>syncBig(checkID,sliderID,resetID));
    syncBig(checkID,sliderID,resetID);
  }
  root.TaikoControlUI={display:reflect,raw:reflect,format,isReversed:id=>Object.hasOwn(specs,id),syncBig,bindBig};
})(typeof window!=="undefined"?window:globalThis);
