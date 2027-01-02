/* Shared, bounded local diagnostic history for Auto Builder and Customizer.
   Never observes the render loop, invokes the arranger, or logs note arrays. */
(function(){
  "use strict";
  const key="taikolab-unified-diagnostics-v1", limit=1200;
  let entries=[], timer=null, filter="all", follow=true;
  const page=document.body.classList.contains("wizard-page")?"Builder":"Editor";
  function read(){
    try{
      const stored=JSON.parse(localStorage.getItem(key)||"[]");
      return Array.isArray(stored)?stored.filter(x=>x&&typeof x.message==="string").slice(-limit):[];
    }catch(_){return [];}
  }
  entries=read();
  function persist(){try{localStorage.setItem(key,JSON.stringify(entries));}catch(_){}}
  const categories=["pipeline","groove","rebuild","editor","history","warning","error"];
  const prefsKey="taikolab-diagnostics-preferences-v1";
  try{
    const prefs=JSON.parse(localStorage.getItem(prefsKey)||"{}");
    if(prefs.filter==="all"||categories.includes(prefs.filter))filter=prefs.filter;
    if(typeof prefs.follow==="boolean")follow=prefs.follow;
  }catch(_){}
  function savePreferences(){try{localStorage.setItem(prefsKey,JSON.stringify({filter,follow}));}catch(_){}}
  function setFilter(value){
    if(value!=="all"&&!categories.includes(value))return;
    filter=value;savePreferences();render();
  }
  // Display structured report fields on separate lines, while retaining the
  // original stored message and exact raw copy/export history.
  function readableMessage(message){
    const start=message.indexOf(" {");
    if(start<0||!message.endsWith("}"))return message;
    try{
      const data=JSON.parse(message.slice(start+1));
      if(!data||Array.isArray(data)||typeof data!=="object")return message;
      const fields=Object.entries(data);
      return fields.length>1?message.slice(0,start)+fields.map(([key,value])=>"\n  "+key+": "+JSON.stringify(value)).join(""):message;
    }catch(_){return message;}
  }
  function classify(message,fallback){
    if (/\b(?:SyntaxWarning|RuntimeWarning|DeprecationWarning|FutureWarning|UserWarning|ResourceWarning)\s*:|^\s*\[WARN(?:ING)?\]/i.test(message)) return "warning";
    if(/\b(?:error|failed|failure|exception|traceback|could not|cannot|invalid|unavailable|rejected)\b/i.test(message)&&!/^\[TaikoLab Groove\]/i.test(message))return "error";
    if(/\[TaikoLab (?:Groove|Section Motifs|Arrangement)|fallback_engine|recognized_bars/i.test(message))return "groove";
    return fallback;
  }
  function log(category,message,context=""){
    const msg=String(message??"").trim();if(!msg)return;
    const kind=categories.includes(category)?category:"editor";
    const now=new Date().toISOString();
    // Avoid repeated warning/status messages from a single operation.
    const last=entries.at(-1);
    if(last&&last.category===kind&&last.message===msg&&last.context===context&&Date.now()-Date.parse(last.time)<1200)return;
    entries.push({time:now,page,category:kind,context:String(context||"").slice(0,200),message:msg.slice(0,12000)});
    if(entries.length>limit)entries.splice(0,entries.length-limit);
    // Keep below normal browser storage quotas even for lengthy groove traces.
    let chars=0,keep=entries.length;
    while(keep>0&&chars<1400000){chars+=entries[keep-1].message.length+250;keep--;}
    if(keep>0)entries.splice(0,keep);
    schedule();
  }
  function schedule(){if(timer!==null)return;timer=setTimeout(()=>{timer=null;persist();render();},100);}
  function lines(readable=false){
    return entries.filter(e=>filter==="all"||e.category===filter).map(e=>{
      const stamp=new Date(e.time).toLocaleTimeString([], {hour12:false});
      return stamp+" ["+e.page+" / "+e.category.toUpperCase()+"]"+(e.context?" ["+e.context+"]":"")+" "+(readable?readableMessage(e.message):e.message);
    }).join("\n");
  }
  function render(){
    const text=lines(true);
    document.querySelectorAll("[data-diagnostics-log]").forEach(el=>{
      const top=el.scrollTop;
      el.textContent=text||"No diagnostic events yet.";
      if(follow)el.scrollTop=el.scrollHeight;else el.scrollTop=top;
    });
    document.querySelectorAll("[data-diagnostics-count]").forEach(el=>el.textContent=entries.length+" events");
    document.querySelectorAll("[data-diagnostics-filter]").forEach(el=>el.value=filter);
    document.querySelectorAll("[data-diagnostics-filter-button]").forEach(el=>el.setAttribute("aria-pressed",String(el.dataset.diagnosticsFilterButton===filter)));
    document.querySelectorAll("[data-diagnostics-follow]").forEach(el=>el.checked=follow);
  }
  async function copy(){
    const value=lines();
    try{await navigator.clipboard.writeText(value);}
    catch(_){
      const target=[...document.querySelectorAll("[data-diagnostics-log]")].find(x=>x.getClientRects().length);
      if(target){const range=document.createRange();range.selectNodeContents(target);const sel=window.getSelection();sel?.removeAllRanges();sel?.addRange(range);}
      // Clipboard unavailable; visible log remains selected for Ctrl+C.
    }
  }
  async function download(){
    const buttons=[...document.querySelectorAll("[data-diagnostics-export]")];
    buttons.forEach(el=>el.disabled=true);
    try {
      const response=await fetch("/api/diagnostics/export",{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({text:lines()+"\n"})
      });
      const data=await response.json();
      if(!response.ok)throw new Error(data.detail||("HTTP "+response.status));
      log("editor","Diagnostics saved: "+data.path);
    } catch(error){
      log("error","Could not save diagnostics: "+error.message);
    } finally {
      buttons.forEach(el=>el.disabled=false);
      persist();render();
    }
  }
  async function clear(){
    const approved=typeof window.labConfirm==="function"?await window.labConfirm("Clear diagnostics?","Clear the shared history in both interfaces. No chart changes.","Clear history"):window.confirm("Clear shared diagnostic history? No chart changes.");
    if(!approved)return;
    entries=[];persist();render();
  }
  function mount(){
    for(const el of document.querySelectorAll("[data-diagnostics-filter]"))el.addEventListener("change",()=>setFilter(el.value));
    for(const el of document.querySelectorAll("[data-diagnostics-filter-button]"))el.addEventListener("click",()=>setFilter(el.dataset.diagnosticsFilterButton));
    for(const el of document.querySelectorAll("[data-diagnostics-follow]"))el.addEventListener("change",()=>{follow=el.checked;savePreferences();render();});
    for(const el of document.querySelectorAll("[data-diagnostics-copy]"))el.addEventListener("click",copy);
    for(const el of document.querySelectorAll("[data-diagnostics-export]"))el.addEventListener("click",download);
    for(const el of document.querySelectorAll("[data-diagnostics-clear]"))el.addEventListener("click",clear);
    // The native CSS resize handle changes the inline height. Save each
    // panel independently, never persisting a zero-height collapsed drawer.
    for(const el of document.querySelectorAll("[data-diagnostics-log]")){
      const sizeKey="taikolab-diagnostics-height-"+page+"-"+(el.closest(".side-diagnostics-live")?"side":"bottom");
      try{
        const saved=Number(localStorage.getItem(sizeKey));
        if(saved>=42&&saved<=2000)el.style.height=saved+"px";
      }catch(_){}
      if(typeof MutationObserver!=="undefined")new MutationObserver(()=>{
        const height=parseFloat(el.style.height);
        if(Number.isFinite(height)&&height>=42&&height<=2000)try{localStorage.setItem(sizeKey,String(height));}catch(_){}
      }).observe(el,{attributes:true,attributeFilter:["style"]});
    }
    render();
  }
  // Preserve full structured reports on the course/server. Bound only the
  // diagnostic log's phrase examples so long songs remain navigable.
  function compactRoutingReport(route){
    if(!route)return route;
    if(route.mode==="section_variants")return {...route,zones:(route.zones||[]).map(z=>({...z,routing:compactRoutingReport(z.routing)}))};
    const result={...route};
    const bounded=(object,key)=>{
      if(Array.isArray(object[key])&&object[key].length>12){
        object[key+"_total"]=object[key].length;
        object[key]=object[key].slice(0,12);
      }
    };
    bounded(result,"phrase_leads");
    if(route.handoff){
      result.handoff={...route.handoff};
      bounded(result.handoff,"spans");bounded(result.handoff,"fallbacks");
    }
    return result;
  }
  function report(payload,context,label){
    // Section splicing drops the whole-candidate report deliberately. The
    // server returns compact diagnostics, explicitly marked candidate-only.
    const reports=Array.isArray(payload?.arrangement_diagnostics)?payload.arrangement_diagnostics:
      (payload?.chart?.courses||[]).filter(c=>c.build_report).map(c=>({
        difficulty:c.difficulty,scope:"returned course report",engines:c.build_report.engines,
        groove:c.build_report.groove,section_motifs:c.build_report.section_motifs,effective_limits:c.build_report.effective_limits,active_recovery:c.build_report.active_recovery,roll_spacing:c.build_report.roll_spacing,extended_rolls:c.build_report.extended_rolls,roll_evidence:c.build_report.roll_evidence,effective_controls:c.build_report.effective_controls,midi_routing:c.build_report.midi_routing
      }));
    if(!reports.length){log("rebuild",label+": no arrangement trace returned.",context);return;}
    for(const r of reports){
      const prefix=label+" · "+String(r.difficulty||"?").toUpperCase()+" ("+(r.scope||"course")+")";
      const g=r.groove||{},m=r.section_motifs||{};
      if(r.active_recovery)log("groove",prefix+" | Breathing Room "+JSON.stringify(r.active_recovery),context);
      if(r.effective_controls)log("rebuild",prefix+" | Effective Controls "+JSON.stringify(r.effective_controls),context);
      if(r.midi_routing){
        const route=r.midi_routing;
        if(route.feedback_check)log("groove",prefix+" | Drum feedback "+JSON.stringify({...route.feedback_check,boundary_rejections:route.source_intent?.boundary_quantization_rejections}),context);
        if(route.instrument_development){
          const {status,strength,eligible_bars,changed,pockets,pockets_per_bar_cap,stream_rate_limit,added,retained,rejections,families}=route.instrument_development;
          log("groove",prefix+" | Pattern development "+JSON.stringify({status,strength,eligible_bars,changed,pockets,pockets_per_bar_cap,stream_rate_limit,added,retained,rejections,families}),context);
        }
        log("groove",prefix+" | MIDI Routing "+JSON.stringify(compactRoutingReport(route)),context);
      }
      if(r.roll_evidence)log("groove",prefix+" | Roll Evidence "+JSON.stringify(r.roll_evidence),context);
      if(r.extended_rolls)log("groove",prefix+" | Extended Rolls "+JSON.stringify(r.extended_rolls),context);
      if(r.roll_spacing)log("groove",prefix+" | Roll Spacing "+JSON.stringify(r.roll_spacing),context);
      if(r.scoped_roll_spacing)log("groove",prefix+" | Scoped Roll Spacing "+JSON.stringify(r.scoped_roll_spacing),context);
      if(r.effective_limits)log("rebuild",prefix+" | Effective limits: "+JSON.stringify(r.effective_limits),context);
      if(r.course_unlinked_from)log("rebuild",prefix+" | Now using independent Ura rules (formerly linked to "+r.course_unlinked_from+").",context);
      log("groove",prefix+" | Engines: "+JSON.stringify(r.engines||{}),context);
      if(Object.keys(g).length){
        const actual=g.fallback_changed;
        const fallback=actual>0?(g.fallback_engine||"fallback")+" changed "+actual+" bar(s)":
          actual===0?(g.fallback_engine||"Fallback")+" changed 0 bars": "fallback outcome not reported";
        log("groove",prefix+" | "+fallback+" | "+JSON.stringify(g),context);
      }
      if(Object.keys(m).length)log("groove",prefix+" | Section motifs "+JSON.stringify(m),context);
    }
  }
  window.TaikoDiagnostics={log,classify,report,copy,download,clear,render};
  window.addEventListener("pagehide",()=>{if(timer!==null)clearTimeout(timer);persist();});
  window.addEventListener("storage",e=>{if(e.key===key){entries=read();render();}});
  window.addEventListener("error",e=>log("error",e.message||"JavaScript error"));
  window.addEventListener("unhandledrejection",e=>log("error",e.reason?.message||String(e.reason||"Unhandled rejection")));
  // Retain the previously persisted build log once, if no shared log exists.
  if(!entries.length){
    try{
      const old=sessionStorage.getItem("taikolab-build-monitor-log-v1");
      if(old){for(const line of old.split("\n").slice(-limit))log(classify(line,"pipeline"),line,"Previous build");sessionStorage.removeItem("taikolab-build-monitor-log-v1");}
    }catch(_){}
  }
  mount();
})();
