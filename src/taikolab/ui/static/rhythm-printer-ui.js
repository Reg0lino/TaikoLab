/* Connect the manual printer to the existing highway selection, ledger and undo. */
(function(){
  "use strict";
  const $=id=>document.getElementById(id);
  const dialog=$("rhythmPrinterDialog"),menu=$("lanePrintSubmenu"),trigger=$("lanePrintTrigger");
  if(!dialog||!menu||!trigger)return;
  const printer=globalThis.TaikoRhythmPrinter;
  const api=globalThis.TaikoSelectionTools;
  let context=null,preview=null,last=null,seed=1,remembered=null;
  const fieldIds=["printPattern","printPulse","printPace","printFamily","printCeiling","printDensity","printVariation","printColors","printRest"];
  // Older editor builds do not expose the continuous-overwrite helpers.
  // Do not assume those globals exist, especially during workspace opening.
  const signature=()=>JSON.stringify([[...(state.selectedKeys||[])].sort(),[...(state.selectedRollKeys||[])].sort()]);
  function exactRange(course){
    if(typeof getOverwriteRange==="function")return getOverwriteRange(course);
    if(typeof comparisonSelectionRange==="function")return comparisonSelectionRange(course);
    return null;
  }
  function editingAvailable(){
    return !!printer?.plan&&!!api?.planWrites&&
      typeof getActiveCourse==="function"&&typeof selectionOperationReady==="function"&&
      typeof activeSelectedNotes==="function"&&typeof computeFlattenedEvents==="function"&&
      typeof saveUndoPoint==="function"&&typeof finishLocalNoteEdit==="function"&&
      typeof updateSelectionUI==="function";
  }
  const seedNext=s=>(s+0x9e3779b9)>>>0;
  function canPrint(){
    if(!editingAvailable()||typeof state==="undefined"||!state.data)return false;
    const course=getActiveCourse();
    return !!course&&((state.selectedKeys?.size||0)>0||!!exactRange(course))&&!(state.selectedRollKeys?.size);
  }
  function refresh(){
    // This is an optional tool; a failure here must never stop workspace loading.
    let enabled=false;
    try{enabled=canPrint();}catch(err){console.warn("Rhythm Printer selection unavailable:",err);}
    $("btnPrintRhythm").disabled=!enabled;
    $("btnRepeatLastPrint").disabled=!enabled||!last;
    trigger.disabled=!enabled;
    $("printLastStatus").textContent=last?
      "Last: "+printer.patterns[last.pattern]+" · "+last.pulse+"× pulse · "+last.pace+" · cap "+last.cap:
      (typeof getOverwriteRange==="function"?"Select a continuous passage. Print replaces only that range.":
       "Select a continuous group of ordinary notes. Print uses the first and last selected notes.");
  }
  function hideSub(){
    menu.hidden=true;trigger.setAttribute("aria-expanded","false");
  }
  function toggleSub(){
    if(trigger.disabled)return;
    menu.hidden=!menu.hidden;
    trigger.setAttribute("aria-expanded",String(!menu.hidden));
    if(!menu.hidden)menu.querySelector("button")?.focus({preventScroll:true});
  }
  function capture(){
    if(!canPrint()||!selectionOperationReady())return null;
    const course=getActiveCourse(),data=state.data,seq=state.editSeq;
    const range=exactRange(course);
    if(range)return {course,data,seq,signature:signature(),range,explicit:true};
    const active=activeSelectedNotes();if(!active?.selected.length)return null;
    const selected=active.selected.map(n=>n.mIdx+n.sIdx/n.grid);
    const lo=Math.min(...selected),hi=Math.max(...selected);
    // Ctrl-clicked nonconsecutive notes must never destroy unselected events.
    const between=computeFlattenedEvents(course).notes.filter(n=>{
      const u=n.mIdx+n.sIdx/n.grid;return u>=lo-1e-8&&u<=hi+1e-8;
    });
    if(between.some(n=>!n.key||n.identityAmbiguous||!state.selectedKeys.has(n.key))){
      showToast("Print needs a continuous range. Ctrl-drag the passage instead of selecting disconnected hits.");
      return null;
    }
    return {course,data,seq,signature:signature(),range:{lo,hi,inclusive:true},explicit:false};
  }
  function stillValid(){
    return context&&context.data===state.data&&context.seq===state.editSeq&&
      context.course===getActiveCourse()&&context.signature===signature();
  }
  function readSettings(){
    return {pattern:$("printPattern").value,pulse:Number($("printPulse").value),pace:$("printPace").value,
      family:$("printFamily").value,cap:Number($("printCeiling").value),density:Number($("printDensity").value),
      variation:Number($("printVariation").value),colors:$("printColors").value,rest:$("printRest").checked,seed};
  }
  function setSettings(o){
    $("printPattern").value=o.pattern;$("printPulse").value=String(o.pulse);$("printPace").value=o.pace;
    $("printFamily").value=o.family;$("printCeiling").value=String(o.cap);$("printDensity").value=String(o.density);
    $("printVariation").value=String(o.variation);$("printColors").value=o.colors;$("printRest").checked=o.rest;
  }
  function refreshReadouts(){
    $("printCeilingValue").textContent=$("printCeiling").value+" BPM";
    $("printDensityValue").textContent=$("printDensity").value+"%";
    $("printVariationValue").textContent=$("printVariation").value+"%";
  }
  function displayPlan(){
    refreshReadouts();
    const box=$("printPreview");box.replaceChildren();
    preview=null;$("btnApplyPrintedRhythm").disabled=true;
    if(!stillValid()){$("printSummary").textContent="Selection changed. Close and reopen the printer.";return;}
    try{
      const plan=printer.plan(api,context.course,context.range,state.data.overrides.note_edits,readSettings());
      if(plan.error){$("printSummary").textContent=plan.error;return;}
      preview=plan;
      const lo=context.range.lo,hi=context.range.hi;
      $("printSummary").textContent=
        context.course.difficulty.toUpperCase()+" · #"+Math.floor(lo)+"–#"+Math.min(context.course.measures.length-1,Math.floor(hi-(context.range.inclusive?0:1e-8)))+
        " · Replace "+plan.removed+" ordinary hits with "+plan.added+
        " · Max burst "+plan.maxRate+" BPM equivalent"+
        (plan.skipped.length?" · "+plan.skipped.length+" bar(s) left unchanged":"")+
        " · One undo step";
      for(const row of plan.preview.slice(0,12)){
        const line=document.createElement("div");line.style.display="flex";line.style.alignItems="center";line.style.gap="2px";line.style.margin="3px 0";
        const label=document.createElement("span");label.textContent="#"+row.bar;label.style.minWidth="54px";label.style.color="#abb3c2";line.append(label);
        for(const ch of row.pattern){
          const dot=document.createElement("span");dot.textContent=ch==="·"?"·":"●";
          dot.style.fontFamily="monospace";dot.style.fontSize="12px";dot.style.color=ch==="D"?"#e75139":ch==="K"?"#62b9ef":"#555";
          line.append(dot);
        }
        box.append(line);
      }
      if(plan.preview.length>12){const note=document.createElement("div");note.textContent="… "+(plan.preview.length-12)+" more bar(s)";box.append(note);}
      if(plan.skipped.length){
        const note=document.createElement("div");note.style.color="#dfa965";
        note.textContent="Unchanged: "+plan.skipped.slice(0,8).map(x=>"#"+x.bar+" "+x.reason).join(" · ");
        box.append(note);
      }
      $("btnApplyPrintedRhythm").disabled=false;
    }catch(err){$("printSummary").textContent="Preview unavailable: "+err.message;console.error(err);}
  }
  function open(pattern=null,repeat=false){
    if(dialog.open)return;
    let target;
    try{target=capture();}catch(err){console.warn("Rhythm Printer selection unavailable:",err);showToast("Print selection unavailable: "+err.message);return;}
    if(!target)return;
    context=target;preview=null;
    const ov=context.data.overrides||{};
    let settings=remembered||{pattern:"punk",pulse:ov.rhythm_pulse_multiplier||1,
      pace:ov.rhythm_speed_mode==="auto"||!ov.rhythm_speed_mode?"mixed":ov.rhythm_speed_mode,
      family:"native",cap:ov.burst_speed_ceiling||220,density:90,variation:30,colors:"calls",rest:true,seed:1};
    if(repeat&&last){settings={...last};seed=seedNext(last.seed);}
    else{settings={...settings};seed=(Math.random()*0xffffffff)>>>0;}
    if(pattern)settings.pattern=pattern;
    setSettings(settings);
    dialog.classList.add("lab-overlay");
    dialog.showModal();
    displayPlan();
  }
  function close(){
    if(dialog.open)dialog.close();
    dialog.classList.remove("lab-overlay");
    context=null;preview=null;
  }
  function commit(){
    if(!preview||!stillValid()||!selectionOperationReady()){close();return;}
    const p=preview,{course,data,range}=context;
    // Recompute on commit against the unchanged ledger, then apply once.
    const next=printer.plan(api,course,range,data.overrides.note_edits,readSettings());
    if(next.error){$("printSummary").textContent=next.error;return;}
    saveUndoPoint("Print Rhythm — "+printer.patterns[next.options.pattern]);
    Object.assign(data.overrides.note_edits ||= {},next.patch);
    for(const [i,notes] of next.arrays)course.measures[i].notes=notes;
    state.selectedKeys=new Set(next.generated.map(n=>api.key(course.difficulty,n.m,n.n,n.d)));
    state.selectedRollKeys=new Set();
    last={...next.options};remembered={...next.options};
    close();
    finishLocalNoteEdit();
    if(typeof rememberOverwriteRange==="function")rememberOverwriteRange(range,course);
    updateSelectionUI();
    const message="Printed "+next.added+" hits ("+printer.patterns[last.pattern]+"); "+next.removed+" replaced, "+next.skipped.length+" bar(s) unchanged.";
    window.TaikoDiagnostics?.log("editor",message,state.songId);
    showToast(message);
  }
  trigger.addEventListener("click",event=>{event.stopPropagation();toggleSub();});
  menu.addEventListener("click",event=>{
    const button=event.target.closest("[data-print-choice]");
    if(!button)return;event.stopPropagation();
    const pattern=button.dataset.printChoice;
    hideLaneContextMenu();
    open(pattern==="configure"?null:pattern,false);
  });
  $("btnPrintRhythm").addEventListener("click",()=>open());
  $("btnRepeatLastPrint").addEventListener("click",()=>open(null,true));
  $("btnCancelPrintedRhythm").addEventListener("click",close);
  $("btnRerollPrintedRhythm").addEventListener("click",()=>{seed=seedNext(seed);displayPlan();});
  $("btnApplyPrintedRhythm").addEventListener("click",commit);
  for(const id of fieldIds)$(id).addEventListener($(id).type==="range"?"input":"change",displayPlan);
  dialog.addEventListener("cancel",event=>{event.preventDefault();close();});
  dialog.addEventListener("close",()=>{dialog.classList.remove("lab-overlay");context=null;preview=null;});
  globalThis.TaikoRhythmPrinterUI={refresh,hideSub};
  refresh();
})();
