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

// Use existing control titles as the single source of help text. Retain native
// titles until hover/focus, so dynamic controls and assistive tech keep fallback.
(() => {
  const host=document.querySelector(".studio-tabs")?.parentElement;
  if(!host || !document.body || !document.addEventListener)return;
  const tip=document.createElement("div");
  tip.id="studioControlTooltip";tip.className="studio-control-tooltip";
  tip.setAttribute("role","tooltip");tip.hidden=true;document.body.append(tip);
  let active=null,timer=null,originalTitle=null,originalDescription=null;
  function hide(){
    clearTimeout(timer);timer=null;
    if(active){
      if(originalTitle!=null && active.getAttribute("title")==="")active.setAttribute("title",originalTitle);
      if(active.getAttribute("aria-describedby")===((originalDescription||"")+" "+tip.id).trim()){
        if(originalDescription==null)active.removeAttribute("aria-describedby");
        else active.setAttribute("aria-describedby",originalDescription);
      }
    }
    active=null;originalTitle=null;originalDescription=null;tip.hidden=true;
  }
  function show(el){
    if(active===el)return;
    hide();
    const value=el.getAttribute("title");
    if(!value || value.length<55)return; // concise native tips remain native
    active=el; originalTitle=value;originalDescription=el.getAttribute("aria-describedby");
    el.setAttribute("title","");
    timer=setTimeout(()=>{
      if(active!==el||!el.isConnected)return;
      tip.textContent=value;tip.hidden=false;
      el.setAttribute("aria-describedby",((originalDescription||"")+" "+tip.id).trim());
      const box=el.getBoundingClientRect();
      const x=Math.min(Math.max(10,box.left),Math.max(10,window.innerWidth-tip.offsetWidth-10));
      const below=box.bottom+8;
      const y=below+tip.offsetHeight<=window.innerHeight-10?below:Math.max(10,box.top-tip.offsetHeight-8);
      tip.style.left=x+"px";tip.style.top=y+"px";
    },420);
  }
  function target(node){return node?.closest?.("[title]")}
  host.addEventListener("pointerover",e=>{
    const el=target(e.target);
    if(el && active===el)return;
    if(el && host.contains(el))show(el);
    else if(active&&!active.contains(e.target))hide();
  });
  host.addEventListener("pointerout",e=>{if(active&&!active.contains(e.relatedTarget))hide()});
  host.addEventListener("focusin",e=>{if(e.target.matches?.(":focus-visible")){const el=target(e.target);if(el)show(el)}});
  host.addEventListener("focusout",hide);
  host.addEventListener("pointerdown",hide);
  document.addEventListener("scroll",hide,true);
  document.addEventListener("keydown",e=>{if(e.key==="Escape"||e.key==="Tab")hide()});
  window.addEventListener("resize",hide);
})();
