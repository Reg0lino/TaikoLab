/* Shared Recovery Manager. Explicit restore creates a new workspace, never changes current chart. */
(function(){
  "use strict";
  let dialog, rows=[], selected=null, inspected=null, busy=false, refreshAfter=null;
  const el=id=>document.getElementById(id);
  function status(message){el("recoveryStatus").textContent=message;}
  async function request(url,options){
    const res=await fetch(url,options);
    const data=await res.json();
    if(!res.ok)throw Error(typeof data.detail==="string"?data.detail:"Recovery request failed.");
    return data;
  }
  function build(){
    dialog=document.createElement("dialog");dialog.id="recoveryDialog";
    dialog.setAttribute("aria-labelledby","recoveryTitle");
    dialog.style.cssText="width:min(1080px,92vw);max-height:86vh;overflow:auto;background:#111;color:#ddd;border:1px solid #586270;border-radius:0;padding:16px;";
    dialog.innerHTML=`<div style="display:flex;align-items:center;justify-content:space-between;gap:12px">
      <strong id="recoveryTitle" style="color:#86bfff;font-size:1.2rem">Recovery Manager</strong>
      <button type="button" id="recoveryClose">Close</button></div>
      <p>Browse archived copies. Recovery creates a separate workspace; no build, export or alignment runs.</p>
      <div style="display:flex;gap:8px;align-items:center">
      <input id="recoverySearch" type="search" placeholder="Filter by song, archive or date" style="flex:1" aria-label="Filter backups">
      <button type="button" id="recoveryRefresh">Refresh</button></div>
      <div style="display:grid;grid-template-columns:minmax(230px,1fr) minmax(280px,1fr);gap:12px;margin:12px 0">
      <select id="recoveryList" size="12" aria-label="Archived backups" style="width:100%;height:320px;background:#161616;color:#ddd"></select>
      <div style="min-width:0"><pre id="recoveryDetails" style="white-space:pre-wrap;overflow-wrap:anywhere;margin:0;max-height:280px;overflow:auto;font:inherit"></pre>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
      <button type="button" id="recoveryFull" class="btn-accent" disabled title="Clone matching analysis, published chart, overrides and local assets into a new workspace.">Restore full workspace…</button>
      <button type="button" id="recoveryTja" disabled title="Clone the TJA and archived assets without creating fake analysis. Open in Customizer, not Auto Builder.">Recover TJA only…</button></div></div></div>
      <div id="recoveryConfirmPanel" hidden style="padding:10px;border:1px solid #de994d;margin-bottom:10px">
      <p id="recoveryConfirmText"></p><button id="recoveryCommit" type="button" class="btn-warn">Confirm restore as NEW workspace</button>
      <button id="recoveryCancel" type="button">Cancel</button></div>
      <div id="recoveryStatus" role="status" style="white-space:pre-wrap;overflow-wrap:anywhere;color:#86bfff"></div>`;
    document.body.append(dialog);
    el("recoveryClose").onclick=()=>{if(!busy)dialog.close();};
    dialog.addEventListener("cancel",e=>{if(busy)e.preventDefault();});
    el("recoverySearch").oninput=render;
    el("recoveryRefresh").onclick=refresh;
    el("recoveryList").onchange=inspect;
    el("recoveryFull").onclick=()=>confirm("full");
    el("recoveryTja").onclick=()=>confirm("tja_only");
    el("recoveryCancel").onclick=()=>{el("recoveryConfirmPanel").hidden=true;};
    el("recoveryCommit").onclick=restore;
  }
  function setBusy(v){
    busy=v;
    for(const id of ["recoveryClose","recoverySearch","recoveryRefresh","recoveryList","recoveryCommit","recoveryCancel"])el(id).disabled=v;
    el("recoveryFull").disabled=v||!inspected?.full;
    el("recoveryTja").disabled=v||!inspected?.tja_only;
  }
  function render(){
    const filter=el("recoverySearch").value.trim().toLowerCase();
    const list=el("recoveryList");
    const found=rows.filter(r=>[r.label,r.archive,r.filename,r.date,r.kind].join(" ").toLowerCase().includes(filter));
    list.replaceChildren(...found.map(r=>new Option(`${r.kind==="workspace"?"WORKSPACE":"SIMULATOR"} | ${r.label} | ${r.archive}`,r.id)));
    if(selected && found.some(r=>r.id===selected.id))list.value=selected.id;
    else{list.selectedIndex=-1;selected=null;inspected=null;el("recoveryDetails").textContent="Select an archive to inspect its chart, timing and available source files.";el("recoveryConfirmPanel").hidden=true;}
    setBusy(false);status(`${found.length} archive(s) shown.`);
  }
  async function refresh(){
    if(busy)return;setBusy(true);status("Reading backup locations…");
    try{rows=(await request("/api/recovery/catalog")).archives||[];selected=null;inspected=null;render();}
    catch(e){status(e.message);setBusy(false);}
  }
  async function inspect(){
    if(busy)return;
    selected=rows.find(r=>r.id===el("recoveryList").value)||null;inspected=null;
    el("recoveryConfirmPanel").hidden=true;if(!selected)return;
    setBusy(true);el("recoveryDetails").textContent="Inspecting backup…";
    try{
      inspected=await request("/api/recovery/inspect?archive_id="+encodeURIComponent(selected.id));
      const d=inspected;
      el("recoveryDetails").textContent=[
        [d.title,d.artist].filter(Boolean).join(" — ")||selected.label,
        d.path,
        "Chart: "+(selected.filename||"Missing"),
        "Audio: "+(d.has_audio?"Present":d.wave||"Missing"),
        "Full workspace: "+(d.full?"Available ("+d.chart_source+")":"Unavailable"),
        ...(d.full?["Original audio: "+d.analysis_audio,"MIDI: "+(d.has_midi?"Present":"Missing")+" | GP: "+(d.has_gp?"Present":"Missing")+" | MusicXML: "+(d.has_musicxml?"Present":"Missing")]:[]),
        ...(d.courses||[]).map(c=>c.difficulty.toUpperCase()+": "+c.bars+" bars · "+c.hits+" hits"),
        ...d.warnings.map(w=>"⚠ "+w)
      ].join("\n");
      status("Review the archive, then choose a recovery mode.");
    }catch(e){el("recoveryDetails").textContent=e.message;status("Inspection failed.");}
    finally{setBusy(false);}
  }
  let mode="";
  function confirm(value){
    if(busy||!inspected?.[value])return;
    mode=value;el("recoveryConfirmPanel").hidden=false;
    el("recoveryConfirmText").textContent=(mode==="full"?"Restore a full copy of the archived workspace.":"Recover a TJA-only workspace for the Customizer.")+" The archive, active workspace and simulator will remain untouched.";
  }
  async function restore(){
    if(busy||!selected||!inspected?.[mode])return;
    setBusy(true);status("Copying archive. Large audio/stem files may take a while…");
    try{
      const d=await request("/api/recovery/restore",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({archive_id:selected.id,token:inspected.token,mode})});
      el("recoveryConfirmPanel").hidden=true;inspected=null;
      const message="Recovered: "+d.song_id+"\n"+d.path+"\n"+(d.mode==="full"?"Select the recovered workspace in either UI.":"Select the recovered TJA in the Customizer.")+"\nNo existing chart changed.";
      status(message+(d.warnings?.length?"\n"+d.warnings.join("\n"):""));
      window.TaikoDiagnostics?.log("editor","Recovery created "+d.song_id);
      try{await refreshAfter?.();}catch(e){status(message+"\nRefresh the song list manually: "+e.message);}
    }catch(e){status(e.message);}
    finally{setBusy(false);}
  }
  window.TaikoRecovery={open(callback){
    if(!dialog)build();
    if(dialog.open)return;
    refreshAfter=callback;dialog.showModal();void refresh();
  }};
})();
