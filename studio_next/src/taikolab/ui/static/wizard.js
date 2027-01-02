// Source checkboxes and the canonical follow-mode dropdown stay in sync.
const rhythmSourceModes = {
  drums:["drums"], vocals:["vocals"], guitar:["guitar"],
  hybrid:["drums","guitar"], drums_vocals:["drums","vocals"],
  vocals_guitar:["vocals","guitar"], all_balanced:["drums","vocals","guitar"],
};
function syncRhythmSourceChecks(id) {
  const select = document.getElementById(id);
  const sources = rhythmSourceModes[select?.value] || [];
  document.querySelectorAll(`[data-rhythm-mode="${id}"] [data-rhythm-source]`).forEach(
    box => { box.checked = sources.includes(box.dataset.rhythmSource); });
}
function bindRhythmSourceChecks() {
  document.querySelectorAll("[data-rhythm-mode]").forEach(row => {
    const id = row.dataset.rhythmMode;
    const select = document.getElementById(id);
    if (!select) return;
    select.addEventListener("change", () => syncRhythmSourceChecks(id));
    row.addEventListener("change", () => {
      const sources = [...row.querySelectorAll("[data-rhythm-source]:checked")].map(b => b.dataset.rhythmSource);
      select.value = Object.keys(rhythmSourceModes).find(
        mode => rhythmSourceModes[mode].length === sources.length &&
                sources.every(s => rhythmSourceModes[mode].includes(s))) || "auto";
      select.dispatchEvent(new Event("change", {bubbles:true}));
    });
    syncRhythmSourceChecks(id);
  });
}

// Workspace identity is shared with the console; an explicit URL always wins.
const ACTIVE_WORKSPACE_KEY = "taikolab-active-workspace-v1";
let activeWorkspace = "";
let activeDraft = "";
let projectMetadataKey = "";
let wizardReady = false;
let workspaceBaseline="", workspaceLoading=false;
let lockedTarget = null;
let lockedBaseline = null;
let fullStudioValues=null,lockedStudioValues=null,lastStudioMode="full";
const lockedIgnore = new Set(["auto_section_on_build","include_ura","scene_preset"]);
function arrangementGridKey(chart) {
  return JSON.stringify((chart?.courses||[]).map(c=>[c.difficulty,c.measures.map(m=>[
    m.measure_idx,m.start_sec,m.end_sec,m.bpm,m.numerator,m.denominator
  ])]));
}
function updateArrangementMode(){
  const select=document.getElementById("arrangementBuildMode");
  const enabled=Boolean(lockedTarget&&activeWorkspace===lockedTarget.song&&(activeDraft||"")===lockedTarget.draft);
  select.querySelector('[value="locked"]').disabled=!enabled;
  if(!enabled)select.value="full";
  const locked=select.value==="locked";
  if((locked?"locked":"full")!==lastStudioMode){
    midiInventoryResult=null;midiInventoryPath=null;++midiInventoryToken;clearTimeout(midiInventoryTimer);
  }
  if(locked&&lastStudioMode==="full"){
    fullStudioValues=collectChartControls();
    if(lockedStudioValues)applyChartControls(lockedStudioValues);
  }else if(!locked&&lastStudioMode==="locked"){
    lockedStudioValues=collectChartControls();
    if(fullStudioValues)applyChartControls(fullStudioValues);
  }
  lastStudioMode=locked?"locked":"full";
  document.body.classList.toggle("grid-locked-mode",locked);
  document.body.classList.toggle("realign-existing",!locked&&!!activeWorkspace);
  document.getElementById("arrangementModeHint").textContent=locked
    ?"Existing saved grid, audio, sections and course list stay fixed. Source files, title/tag, scene and auto-section settings are ignored. Adjust the course matrix, then review and apply in the editor."
    :(activeWorkspace?"FULL REALIGN: a new grid will be calculated. Keep existing creates a separate revision; Archive & Replace replaces the live chart and grid.":"Full build: analyze input files, align timing and export.");
  document.getElementById("btnBuildAndLaunch").querySelector("span").textContent=locked?"STAGE GRID-LOCKED REBUILD":">>> BUILD & EXPORT CHART <<<";
  for(const id of ["chkAutoSection","chkIncludeUra","scenePresetSelect"])document.getElementById(id).disabled=locked;
  if(locked&&!lockedBaseline){
    resetStudioControlsToDefaults();
    applyChartControls(lockedTarget.overrides,true);
    lockedBaseline=collectChartControls();
  }
  const noExistingUra=locked&&!lockedTarget.overrides.include_ura;
  for(const el of document.querySelectorAll(".course-matrix tbody tr:not([data-studio-hori]) td:last-child input,.course-matrix tbody tr:not([data-studio-hori]) td:last-child select,.course-matrix tbody tr:not([data-studio-hori]) td:last-child button"))el.disabled=noExistingUra;
  paintMidiRouting();
  refreshMidiInventory();
}
function changedStudioValues(before,after){
  const result={};
  for(const [key,value] of Object.entries(after)){
    if(JSON.stringify(value)===JSON.stringify(before?.[key]))continue;
    if(key==="hori_overrides"){result[key]=value;continue;}
    if(value&&typeof value==="object"&&!Array.isArray(value)){
      const nested=changedStudioValues(before?.[key]||{},value);
      if(Object.keys(nested).length)result[key]=nested;
    }else result[key]=value;
  }
  return result;
}
async function stageLockedArrangement(){
  if(!lockedTarget||!lockedBaseline)return labNotice("Open an existing generated chart or saved draft first.");
  if(!midiRoutingGuard())return;
  let sourceArrangement;
  try{sourceArrangement=readStudioSource();}catch(e){return labNotice(e.message);}
  if(sourceArrangement&&(lockedTarget.overrides.sections||[]).some(sec=>
    (sec.midi_routing_mode||"inherit")!=="inherit"||Object.values(sec.difficulty_rules||{}).some(r=>(r.midi_routing_mode||"inherit")!=="inherit")))
    return labNotice("This workspace has explicit section MIDI routing. Section migration is required before switching to source-guided rebuilding.");
  if(!sourceArrangement&&lockedTarget.overrides.source_arrangement&&
     !(await labConfirm("Switch arrangement engine?","This staged rebuild removes the saved source-guided rules. The accepted chart stays unchanged until you apply.","Stage current engine")))return;
  const currentControls=collectChartControls();
  const profileKey=studioProfileByMode.locked||"";
  const profileName=profileKey?TaikoProfiles.title(profileKey):"";
  // Explicitly loaded profiles stage the whole visible control set (including
  // intentional zero values), not just differences from a normalized baseline.
  // Manual-only drafts keep the original diff semantics. Section overrides and
  // unexposed project settings remain owned by the editor.
  const changes=profileKey?structuredClone(currentControls):changedStudioValues(lockedBaseline,currentControls);
  delete changes.studio_source_options;
  changes.source_arrangement=sourceArrangement; // atomic; no partial scope merge
  changes.midi_routing=currentControls.midi_routing; // atomic, never merge partial track IDs
  changes.groove_triple_style=currentControls.groove_triple_style;
  for(const key of ["rhythm_pulse_multiplier","rhythm_speed_mode","burst_speed_ceiling"])changes[key]=currentControls[key];
  window.TaikoDiagnostics?.log("rebuild","Staging phrase style: "+currentControls.groove_triple_style+" (explicit section styles retained).",activeWorkspace);
  for(const key of lockedIgnore)delete changes[key];
  const target=lockedTarget.draft?"project:"+lockedTarget.draft:lockedTarget.song;
  try{
    sessionStorage.setItem("taikolab-arrangement-handoff",JSON.stringify({
      song:lockedTarget.song,draft:lockedTarget.draft,grid:lockedTarget.grid,changes,profileName,profileKey
    }));
  }catch(_e){return labNotice("Could not stage settings in this browser session.");}
  saveWizardSession();
  window.TaikoDiagnostics?.log("rebuild","Staged grid-locked rebuild from Studio · "+(profileName||"Custom settings")+" · all existing difficulties; awaiting editor confirmation.",activeWorkspace);
  location.assign("/console?song="+encodeURIComponent(target)+"&arrangement=1");
}

function rememberWorkspace(songId) {
  activeWorkspace = songId || "";
  try {
    if (activeWorkspace) localStorage.setItem(ACTIVE_WORKSPACE_KEY, activeWorkspace);
    else localStorage.removeItem(ACTIVE_WORKSPACE_KEY);
  } catch (_) {}
  const url = new URL(window.location.href);
  if (activeWorkspace) {
    url.searchParams.set("song", activeWorkspace);
    url.searchParams.delete("new");
  }
  else url.searchParams.delete("song");
  if (activeDraft) url.searchParams.set("draft", activeDraft);
  else url.searchParams.delete("draft");
  history.replaceState(null, "", url);
  document.getElementById("activeWorkspaceLabel").textContent = activeWorkspace || "New song";
  document.getElementById("workspaceSelect").value=activeDraft?"project:"+activeDraft:activeWorkspace;
}

function readWizardSession() {
  try { return JSON.parse(localStorage.getItem(WIZARD_SESSION_KEY) || "null"); }
  catch (_) { return null; }
}

const sourceFields = {audio:"Audio",midi:"Midi",gp:"Gp",musicxml:"Musicxml"};
let workspaceSources = {}, sourceSearchKind = "", sourceSearchToken = 0;
const sourceInput = kind => document.getElementById(sourceFields[kind].toLowerCase()+"PathInput");
function renderSourceNotes(){
  for (const [kind,name] of Object.entries(sourceFields)){
    const note=document.getElementById("sourceNote"+name), item=workspaceSources[kind];
    const input=sourceInput(kind);
    const current=input.value.trim();
    note.textContent=activeWorkspace&&item?(current===(item.path||"")?item.message:current?"Replacement selected for next full build.":"Source cleared for next full build."):"";
    note.style.color=item&&["fallback","decoded","missing"].includes(item.status)?"#f0b35c":"";
    note.title=item?.original?"Original: "+item.original:"";
    document.getElementById("btnFind"+name).disabled=!activeWorkspace;
    const browse=document.getElementById("btnBrowse"+name);
    browse.title="Choose "+name+" source. Last external folder: "+(wizardState.directories[kind]||"not set");
  }
}
function closeSourceRecovery(){
  sourceSearchToken++;
  sourceSearchKind="";
  document.getElementById("btnUseSource").disabled=true;
  document.getElementById("sourceRecoveryPanel").hidden=true;
}

function sourceFindLog(level,message){
  console.log("[Sources] "+message);
  window.TaikoDiagnostics?.log(level,message,activeWorkspace);
}
async function sourceFindJson(res){
  let data;
  try{data=await res.json();}catch(e){throw Error("HTTP "+res.status+" (invalid response)");}
  if(!res.ok)throw Error(typeof data.detail==="string"?data.detail:"HTTP "+res.status);
  return data;
}
async function searchSourceCandidates(kind,directory=""){
  if(!activeWorkspace||workspaceLoading||wizardState.building)return;
  sourceSearchKind=kind;
  const token=++sourceSearchToken, song=activeWorkspace;
  const panel=document.getElementById("sourceRecoveryPanel"), select=document.getElementById("sourceCandidateSelect"), status=document.getElementById("sourceRecoveryStatus");
  panel.hidden=false;
  document.getElementById("sourceRecoveryTitle").textContent="Find "+sourceFields[kind]+" source";
  select.replaceChildren();
  document.getElementById("btnUseSource").disabled=true;
  document.getElementById("sourceFolderPath").value=directory||"";
  sourceFindLog("editor","Find "+kind+" source: "+(directory||"remembered folders"));
  status.textContent="Searching local files…";
  try{
    const res=await fetch("/api/wizard/source-candidates",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({song_id:song,kind,directory,title:baseSongTitle(document.getElementById("titleInput").value),artist:document.getElementById("artistInput").value})});
    if(token!==sourceSearchToken||activeWorkspace!==song)return;
    const data=await sourceFindJson(res);
    for(const row of data.results||[]){
      const name=row.path.split(/[\\/]/).pop();
      const label=[name,row.artist&&row.title?row.artist+" — "+row.title:"",row.duration?row.duration+"s":"",row.difference!=null?"duration Δ "+row.difference+"s":"",row.version_warning?"VERSION CHECK":""].filter(Boolean).join(" · ");
      const option=new Option(label,row.path);option.title=row.path;select.append(option);
    }
    status.textContent=(select.options.length?select.options.length+" candidate(s). Select and verify the recording.":"No likely candidates. Try Search folder or Browse.")+" "+data.scanned+" entries checked."+(data.limited?" Search capped; choose a narrower folder.":"");
    document.getElementById("btnUseSource").disabled=!select.value;
    sourceFindLog("editor",status.textContent);
  }catch(error){if(token===sourceSearchToken){status.textContent="Search failed: "+error.message;sourceFindLog("error",status.textContent);}}
}
async function chooseReplacement(kind,path){
  const song=activeWorkspace;
  if(!song)return false;
  if(path===sourceInput(kind).value)return true;
  if(!(await labConfirm("Use replacement source?",path+"\n\nFilename and metadata do not prove this is the same recording or score. This changes only the next full build's input, not the saved chart or grid.","Use this source")))return false;
  if(activeWorkspace!==song||wizardState.building)return false;
  sourceInput(kind).value=path;
  renderSourceNotes();saveWizardSession();updatePreview();
  return true;
}
function clearWorkspaceFields() {
  midiInventoryResult=null;applyMidiRouting(null);
  workspaceSources={};closeSourceRecovery();
  for (const id of ["audioPathInput", "midiPathInput", "gpPathInput", "musicxmlPathInput", "titleInput", "artistInput"]) {
    document.getElementById(id).value = "";
  }
  refreshMidiInventory();
}

function baseSongTitle(title,tag=""){
  const text=String(title||"").trim();
  const suffix=tag&&text.endsWith(" "+tag)?" "+tag:"";
  return (suffix?text.slice(0,-suffix.length):text).replace(/\s*--?auto[\s-]*v?\d+(?:[.\-]\d+)*$/i,"").trim();
}
function workspaceLabel(item){
  const title=baseSongTitle(item.title||item.label?.split(" — ")[0]||item.song_id,item.tag||"");
  const artist=item.artist||item.label?.split(" — ").slice(1).join(" — ")||"";
  const revision=item.song_id.match(/-v(\d+)$/i)?.[1]||"1";
  return [title,artist].filter(Boolean).join(" — ")+"  ·  v"+revision+(item.recovered?"  ·  Recovered":"")+(item.tag&&!/^--?auto/i.test(item.tag)?"  ·  "+item.tag:"");
}
async function refreshWorkspaceChoices(){
  const select=document.getElementById("workspaceSelect"),previous=activeDraft?"project:"+activeDraft:activeWorkspace;
  try{
    const [songs,projects]=await Promise.all([fetch("/api/songs?labels=true"),fetch("/api/projects")]);
    if(!songs.ok||!projects.ok)throw Error("workspace catalog unavailable");
    const songRows=(await songs.json()).songs||[],draftRows=(await projects.json()).projects||[];
    const options=[new Option("New Song","")],group=document.createElement("optgroup");group.label="Workspace songs";
    for(const item of songRows.sort((a,b)=>workspaceLabel(a).localeCompare(workspaceLabel(b),undefined,{numeric:true}))){
      const o=new Option(workspaceLabel(item),item.song_id);o.title=item.song_id;group.append(o);
    }
    options.push(group);
    const drafts=document.createElement("optgroup");drafts.label="Saved drafts";
    for(const item of draftRows.filter(p=>p.mode==="song"&&p.song_id)){
      const o=new Option("★ "+item.project_name,"project:"+item.project_id);o.dataset.song=item.song_id;o.title=item.song_id;drafts.append(o);
    }
    options.push(drafts);select.replaceChildren(...options);select.value=previous;
  }catch(e){setProfileStatus("Could not fetch workspace catalog: "+e.message);}
}
function workspaceStamp(){
  return JSON.stringify([collectChartControls(),...["audioPathInput","midiPathInput","gpPathInput","musicxmlPathInput","titleInput","artistInput","titleAppendInput","arrangementBuildMode"].map(id=>document.getElementById(id).value),document.getElementById("chkAppendVersion").checked]);
}
function markWorkspaceClean(){workspaceBaseline=workspaceStamp();}
async function selectWorkspace(value,{initial=false,explicitDraft=""}={}){
  const select=document.getElementById("workspaceSelect"),prior=activeDraft?"project:"+activeDraft:activeWorkspace;
  if(workspaceLoading||wizardState.building){select.value=prior;return;}
  if(!initial&&workspaceBaseline&&workspaceBaseline!==workspaceStamp()&&!(await labConfirm("Discard unsaved Builder settings?","Source choices and staged arrangement settings will be discarded. Saved charts and drafts will not change.","Discard and switch"))){select.value=prior;return;}
  const priorSong=activeWorkspace,priorDraft=activeDraft;
  const wasDirty=Boolean(workspaceBaseline&&workspaceBaseline!==workspaceStamp());
  let loaded=false;
  workspaceLoading=true;select.disabled=true;document.getElementById("btnBuildAndLaunch").disabled=true;
  try{
    let song=value,draft=explicitDraft,chart,overrides,summary;
    if(value.startsWith("project:")){draft=value.slice(8);song=select.selectedOptions[0]?.dataset.song||"";}
    if(song){
      const res=await fetch("/api/songs/"+encodeURIComponent(song));
      if(!res.ok)throw Error("Workspace unavailable (HTTP "+res.status+").");
      const data=await res.json();summary=data.analysis_summary||{};overrides=data.overrides||{};chart=data.chart;
      if(draft){
        const r=await fetch("/api/projects/"+encodeURIComponent(draft)+"/open",{method:"POST"});
        if(!r.ok)throw Error("Saved draft unavailable.");
        const {project}=await r.json();
        if(project.mode!=="song"||project.song_id!==song)throw Error("Saved draft workspace mismatch.");
        chart=project.chart_snapshot;overrides=project.overrides||overrides;
      }
    }
    // Only replace UI state after all requests succeed.
    lockedTarget=null;lockedBaseline=null;lockedStudioValues=null;fullStudioValues=null;lastStudioMode="full";
    activeDraft=draft;rememberWorkspace(song);
    if(song||!initial||readWizardSession()?.workspaceId)studioSourceOptions=TaikoStudioSource.defaults();
    midiInventoryResult=null;
    midiInventoryPath=null;
    ++midiInventoryToken;
    clearTimeout(midiInventoryTimer);
    studioRestored=false;loadedStudioProfile="";studioProfileByMode={full:"",locked:""};
    document.getElementById("sliderProfileSelect").value="";
    document.getElementById("sliderProfileNameInput").value="";
    updateWizardProfileDetails();
    document.getElementById("arrangementBuildMode").value="full";
    if(song){
      clearWorkspaceFields();
      for(const el of document.querySelectorAll(".course-matrix tbody tr:not([data-studio-hori]) td:last-child input,.course-matrix tbody tr:not([data-studio-hori]) td:last-child select,.course-matrix tbody tr:not([data-studio-hori]) td:last-child button"))el.disabled=false;
      resetStudioControlsToDefaults();
      const fullTitle=overrides.title||chart?.title||summary.title||"";
      document.getElementById("titleInput").value=baseSongTitle(fullTitle,overrides.editor_append_tag);
      document.getElementById("artistInput").value=overrides.artist||summary.artist||"";
      for(const [field,key] of [["audioPathInput","source_audio_path"],["midiPathInput","source_midi_path"],["gpPathInput","source_gp_path"],["musicxmlPathInput","source_musicxml_path"]])document.getElementById(field).value=summary[key]||"";
      workspaceSources=summary.source_details||{};
      renderSourceNotes();
      applyChartControls({...overrides,source_arrangement:overrides.source_arrangement??null,include_ura:chart?.courses?.some(c=>c.difficulty==="ura")||false},true);
      projectMetadataKey=JSON.stringify([fullTitle,overrides.artist||summary.artist||"",overrides.editor_append_tag||""]);
      const warnings=summary.source_warnings||[];
      if(!summary.source_audio_path&&!warnings.length)warnings.push("Audio not found.");
      document.getElementById("workspaceSourceStatus").textContent=warnings.length?warnings.join(" · "):"Source files loaded.";
      if(warnings.length)setProfileStatus(warnings.join(" | "));
      if(chart?.courses?.length&&chart.courses.every(c=>c.measures?.length)){
        lockedTarget={song,draft,grid:arrangementGridKey(chart),overrides:{...overrides,include_ura:chart.courses.some(c=>c.difficulty==="ura")}};
        document.getElementById("arrangementBuildMode").querySelector('[value="locked"]').disabled=false;
        document.getElementById("arrangementBuildMode").value="locked";
      }
    }else{
      if(!initial||readWizardSession()?.workspaceId)clearWorkspaceFields();
      projectMetadataKey="";
      document.getElementById("workspaceSourceStatus").textContent="";
    }
    renderSourceNotes();updateArrangementMode();restoreLastAppendTag();updatePreview();
    acceptedStudioControls=collectChartControls();
    markWorkspaceClean();
    if(!initial&&wasDirty)discardStudioDraft(priorSong,priorDraft);
    // Source paths are freshly resolved above; restore arrangement only,
    // never stale library paths, timing, title or manual chart changes.
    restoreStudioDraft(readStudioDrafts()[studioKey()]);
    loaded=true;
    window.TaikoDiagnostics?.log("editor",song?"Opened workspace in Auto Builder":"New Song selected",song);
  }catch(e){
    select.value=prior;
    document.getElementById("workspaceSourceStatus").textContent="Load failed: "+e.message;
    setProfileStatus("Workspace load failed: "+e.message);
  }finally{workspaceLoading=false;select.disabled=false;document.getElementById("btnBuildAndLaunch").disabled=false;if(loaded)saveWizardSession();}
}
async function checkUrlSongParam(){
  await refreshWorkspaceChoices();
  const params=new URLSearchParams(location.search),song=params.get("song")||"",draft=params.get("draft")||"";
  await selectWorkspace(song,{initial:true,explicitDraft:draft});
}
// TaikoLab Web Wizard Frontend Controller

let wizardState = {
  profiles: {},
  builtinProfiles: {},
  building: false,
  directories: {},
};

const WIZARD_SESSION_KEY = "taikolab-wizard-session-v1";
const BUILD_LOG_SESSION_KEY = "taikolab-build-monitor-log-v1";
const STUDIO_DRAFT_KEY = "taikolab-studio-drafts-v1";
let acceptedStudioControls=null;
let studioRestored=false;
let loadedStudioProfile="";
let studioProfileByMode={full:"",locked:""};
function studioKey(song=activeWorkspace,draft=activeDraft){return JSON.stringify([song||"",draft||""]);}
function readStudioDrafts(){
  try {return JSON.parse(localStorage.getItem(STUDIO_DRAFT_KEY)||"{}")||{};}catch(_){return {};}
}
function canonicalStudio(v){
  if(Array.isArray(v))return v.map(canonicalStudio);
  if(v&&typeof v==="object")return Object.fromEntries(Object.keys(v).sort().map(k=>[k,canonicalStudio(v[k])]));
  return v;
}
function studioEqual(a,b){return JSON.stringify(canonicalStudio(a))===JSON.stringify(canonicalStudio(b));}
// Overlay only values changed in the Builder and untouched in the accepted
// editor. A conflicting accepted edit wins instead of silently reverting it.
function mergeStudioDraft(base,staged,fresh,state){
  if(studioEqual(base,staged)||studioEqual(staged,fresh))return fresh;
  if(studioEqual(base,fresh))return staged;
  if(base&&staged&&fresh&&[base,staged,fresh].every(v=>typeof v==="object"&&!Array.isArray(v))){
    const result={...fresh};
    for(const key of Object.keys(staged)){
      const merged=mergeStudioDraft(base[key],staged[key],fresh[key],state);
      if(merged!==undefined)result[key]=merged;
    }
    return result;
  }
  state.conflicts++;
  return fresh;
}
function saveStudioDraft(){
  if(!wizardReady||workspaceLoading)return;
  const mode=document.getElementById("arrangementBuildMode").value;
  const current=collectChartControls();
  const all=readStudioDrafts();
  all[studioKey()]={accepted:acceptedStudioControls,full:mode==="full"?current:fullStudioValues,
    locked:mode==="locked"?current:lockedStudioValues,mode,
    profile:document.getElementById("sliderProfileSelect").value,
    loadedProfile:loadedStudioProfile,profileByMode:{...studioProfileByMode},name:document.getElementById("sliderProfileNameInput").value,
    at:Date.now()};
  const limited=Object.fromEntries(Object.entries(all).sort((a,b)=>(b[1]?.at||0)-(a[1]?.at||0)).slice(0,24));
  try{localStorage.setItem(STUDIO_DRAFT_KEY,JSON.stringify(limited));}catch(_){}
}
function discardStudioDraft(song,draft){
  const all=readStudioDrafts();delete all[studioKey(song,draft)];
  try{localStorage.setItem(STUDIO_DRAFT_KEY,JSON.stringify(all));}catch(_){}
}
function restoreStudioDraft(saved){
  if(!saved)return;
  const select=document.getElementById("sliderProfileSelect");
  if([...select.options].some(o=>o.value===saved.profile))select.value=saved.profile;
  loadedStudioProfile=saved.loadedProfile||"";
  studioProfileByMode={full:"",locked:"",...(saved.profileByMode||{})};
  if(!saved.profileByMode&&["full","locked"].includes(saved.mode))
    studioProfileByMode[saved.mode]=loadedStudioProfile;
  document.getElementById("sliderProfileNameInput").value=saved.name||"";
  updateWizardProfileDetails();
  if(!saved.accepted||!acceptedStudioControls)return; // fresh build: accepted settings already applied.
  const stats={conflicts:0};
  const fresh=acceptedStudioControls;
  const editedKeys=new Set(["scene_preset","auto_section_on_build","include_ura"]);
  function mergeMode(mode){
    if(!saved[mode])return null;
    const v=mergeStudioDraft(saved.accepted,saved[mode],fresh,stats);
    // Existing course list and scene are owned by the accepted chart in a
    // locked rebuild. Never reintroduce deleted courses through a draft.
    if(mode==="locked")for(const k of editedKeys)v[k]=fresh[k];
    return v;
  }
  const savedFull=mergeMode("full"),savedLocked=mergeMode("locked");
  if(saved.mode==="full"&&savedFull){
    document.getElementById("arrangementBuildMode").value="full";
    updateArrangementMode();
    applyChartControls(savedFull,true);
    fullStudioValues=savedFull;
    lockedStudioValues=savedLocked;
  }else if(savedLocked&&lockedTarget){
    document.getElementById("arrangementBuildMode").value="locked";
    updateArrangementMode();
    applyChartControls(savedLocked,true);
    lockedStudioValues=savedLocked;
    fullStudioValues=savedFull;
  }else if(!lockedTarget&&savedFull){
    applyChartControls(savedFull,true);
    fullStudioValues=savedFull;
  }
  studioRestored=true;
  if(stats.conflicts)setProfileStatus("Restored staged Builder settings; kept "+stats.conflicts+" newer accepted editor setting(s).");
  else if(loadedStudioProfile)setProfileStatus("Restored Builder settings — "+TaikoProfiles.title(loadedStudioProfile));
}

let wizardSessionSaveTimer = null;

async function initWizard() {
  await loadDisplayPrefs();
  TaikoTomUI.mount("wizardTomControls","wizardTom");
  setupEventListeners();
  TaikoControlUI.bindBig("chkBigNotes","bigNoteInput");
  await loadWizardSettings();
  restoreBuildLog();
  await checkUrlSongParam();
  restoreLastAppendTag();updatePreview();
  if(lockedTarget&&new URLSearchParams(location.search).get("mode")==="locked"){
    document.getElementById("arrangementBuildMode").querySelector('[value="locked"]').disabled=false;
    document.getElementById("arrangementBuildMode").value="locked";
  }
  updateArrangementMode();
  wizardReady = true;
  if(!studioRestored)markWorkspaceClean();
  saveWizardSession();
  updatePreview();
}

async function loadDisplayPrefs() {
  let webviewZoom = normalizeWebviewZoom(localStorage.getItem("taikolab-builder-webview-zoom") ?? localStorage.getItem("taikolab-webview-zoom"));
  try {
    const response = await fetch("/api/ui-preferences");
    if (response.ok) {
      const prefs = await response.json();
      if (typeof (prefs.ui_builder_webview_zoom ?? prefs.ui_webview_zoom) === "number") {
        webviewZoom = normalizeWebviewZoom(prefs.ui_builder_webview_zoom ?? prefs.ui_webview_zoom);
      }
    }
  } catch (error) {
    console.error("Could not load shared display preferences:", error);
  }
  document.body.dataset.theme = "taiko-dark";
  try { localStorage.setItem("taikolab-theme","taiko-dark"); } catch (_e) {}
  try {
    await applyWizardWebviewZoom(webviewZoom, false);
  } catch (error) {
    console.error("Could not restore WebView zoom:", error);
  }
}


let wizardWebviewZoom = 1.0;
const MIN_WEBVIEW_ZOOM = 0.25;
const MAX_WEBVIEW_ZOOM = 5.0;
const WEBVIEW_ZOOM_STEP = 0.1;

function normalizeWebviewZoom(value) {
  if (value === null || value === "") return 1.0;
  const numericValue = Number(value);
  if (!Number.isFinite(numericValue) || numericValue <= 0) return 1.0;
  return Math.max(MIN_WEBVIEW_ZOOM, Math.min(MAX_WEBVIEW_ZOOM, numericValue));
}

function renderWizardWebviewZoom() {
  document.querySelectorAll(".webview-zoom-level").forEach((output) => {
    output.textContent = `${Math.round(wizardWebviewZoom * 100)}%`;
  });
  document.querySelectorAll('[data-webview-zoom="out"]').forEach((button) => {
    button.disabled = wizardWebviewZoom <= MIN_WEBVIEW_ZOOM;
  });
  document.querySelectorAll('[data-webview-zoom="in"]').forEach((button) => {
    button.disabled = wizardWebviewZoom >= MAX_WEBVIEW_ZOOM;
  });
}

async function applyWizardWebviewZoom(value, persist = true) {
  const zoom = normalizeWebviewZoom(value);
  if (typeof window.taikolabSetZoomFactor === "function") {
    const bridgeResponse = await window.taikolabSetZoomFactor(zoom);
    const result = Array.isArray(bridgeResponse) ? bridgeResponse[0] : bridgeResponse;
    if (!result || result.ok !== true) {
      throw new Error(result?.error || "The embedded WebView did not confirm the zoom change.");
    }
    document.documentElement.style.zoom = "";
  } else {
    document.documentElement.style.zoom = `${zoom * 100}%`;
  }
  wizardWebviewZoom = zoom;
  try {
    localStorage.setItem("taikolab-builder-webview-zoom", String(zoom));
  } catch (error) {
    console.error("Could not save WebView zoom to local storage:", error);
  }
  renderWizardWebviewZoom();
  if (persist) persistDisplayPreference({ ui_builder_webview_zoom: zoom });
}

function persistDisplayPreference(patch) {
  fetch("/api/ui-preferences", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  }).then((response) => {
    if (!response.ok) throw new Error(`Display preferences save failed (${response.status}).`);
  }).catch((error) => console.error("Could not save shared display preferences:", error));
}

document.querySelectorAll("[data-webview-zoom]").forEach((button) => {
  button.addEventListener("click", async () => {
    const action = button.dataset.webviewZoom;
    const nextZoom = action === "reset"
      ? 1.0
      : wizardWebviewZoom + (action === "in" ? WEBVIEW_ZOOM_STEP : -WEBVIEW_ZOOM_STEP);
    try {
      await applyWizardWebviewZoom(nextZoom);
    } catch (error) {
      console.error("Could not change WebView zoom:", error);
      labNotice(`Could not change WebView zoom: ${error.message || error}`);
    }
  });
});

let savedExportPath = "";
let exportSettingsLoaded = false;
function paintExportDestination(data) {
  const input = document.getElementById("songsDirInput");
  input.value = data.songs_dir || "";
  savedExportPath = data.export_destination_saved ? input.value : "";
  const meta = data.box_metadata || {};
  document.getElementById("exportBoxDetails").hidden = !savedExportPath || !meta.enabled;
  document.getElementById("boxTitleInput").value = meta.title || "";
  document.getElementById("boxSubtitleInput").value = meta.subtitle || "";
  document.getElementById("exportDestinationStatus").textContent = savedExportPath
    ? (meta.enabled ? "Saved · exports directly into this folder." : "Saved · Songs root, no box.def changes.")
    : "Choose and save your export destination.";
}
async function persistSongsDirectory(saveBox = false) {
  const input = document.getElementById("songsDirInput");
  const status = document.getElementById("exportDestinationStatus");
  const path = input.value.trim();
  try {
    const payload = {songs_dir:path};
    if (saveBox) {
      if (path !== savedExportPath) throw new Error("Save the destination first.");
      Object.assign(payload,{save_box:true,box_title:document.getElementById("boxTitleInput").value,
        box_subtitle:document.getElementById("boxSubtitleInput").value});
    }
    const res = await fetch("/api/wizard/settings", {
      method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    if (input.value.trim() !== path) return false;
    paintExportDestination(data);
    return true;
  } catch(error) {
    status.textContent = error.message;
    document.getElementById("exportSettingsDrawer").open = true;
    return false;
  }
}

async function loadWizardSettings() {
  try {
    const res = await fetch("/api/wizard/state");
    if (!res.ok) return;
    const data = await res.json();
    const apiKeyInput = document.getElementById("apiKeyInput");
    if (apiKeyInput) {
      apiKeyInput.value = "";
      const hasSavedKey = data.audiometa_key_saved === true;
      apiKeyInput.dataset.savedKey = hasSavedKey ? "true" : "false";
      apiKeyInput.placeholder = hasSavedKey
        ? "\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022 (saved; enter a new key to replace)"
        : "API Key";
    }
    const songsInput = document.getElementById("songsDirInput");
    if (songsInput) {
      paintExportDestination(data);
      document.getElementById("exportSettingsDrawer").open = data.export_settings_open !== false;
      exportSettingsLoaded = true;
    }
    if (data.scene_preset) document.getElementById("scenePresetSelect").value = data.scene_preset;
    document.getElementById("musicLibraryRoot").value=data.source_libraries?.music||"";
    document.getElementById("scoreLibraryRoot").value=data.source_libraries?.scores||"";
    wizardState.directories = {
      audio: data.audio_directory || "",
      midi: data.midi_directory || "",
      gp: data.gp_directory || "",
      musicxml: data.musicxml_directory || "",
    };
    applyChartControls(data.chart_controls || {});
    wizardState.profiles = data.slider_profiles || {};
    wizardState.builtinProfiles = data.builtin_profiles || {};
    wizardState.builtinProfileInfo = data.builtin_profile_info || {};
    populateProfiles();
  } catch (err) {
    console.error("Failed to load wizard settings:", err);
  } finally {
    restoreWizardSession();
  }
}

function updateWizardProfileDetails() {
  const key = document.getElementById("sliderProfileSelect").value;
  const host = document.getElementById("wizardProfileDetails");
  const info = wizardState.builtinProfileInfo || {};
  const profile = TaikoProfiles.resolve(key, wizardState.builtinProfiles || {}, wizardState.profiles || {});
  TaikoProfiles.detail(host, key, info, profile);
  if(!profile)host.textContent="Profiles load starting source, rhythm and difficulty settings. Choose a profile and click Load; tune its controls before building.";
  if (profile) {
    const recipe = TaikoProfiles.profileRecipe(key, info, profile);
    const rows = host.querySelectorAll(".profile-stats");
    if (recipe && rows.length && !TaikoProfiles.studioRecipe(key,info,profile)) {
      const stats = rows[rows.length - 1];
      stats.textContent = stats.textContent.replace(/^ONI · .*? · Density /, "ONI · MIDI track routing · Density ");
    } else if (recipe === null && rows.length > 1) {
      rows[0].textContent = "Course source rules";
    }
  }
}
function populateProfiles() {
  const sel = document.getElementById("sliderProfileSelect");
  if (!sel) return;
  TaikoProfiles.populate(sel, wizardState.builtinProfiles || {}, wizardState.profiles || {},
    wizardState.builtinProfileInfo || {}, "-- Choose Profile --", true);
  updateWizardProfileDetails();
}

function setControlValue(id, value, multiplier = 1) {
  const control = document.getElementById(id);
  if (!control || value == null) return;
  if (control instanceof HTMLSelectElement) {
    const selected = String(value);
    if (![...control.options].some((option) => option.value === selected)) return;
    control.value = selected;
  } else {
    const numericValue = Number(value) * multiplier;
    if (!Number.isFinite(numericValue)) return;
    control.value = String(TaikoControlUI.display(id, numericValue));
  }
  control.dispatchEvent(new Event(control.type === "range" ? "input" : "change", { bubbles: true }));
}

function setCheckbox(id, value) {
  const control = document.getElementById(id);
  if (control && value != null) control.checked = Boolean(value);
  if (id === "chkBigNotes") TaikoControlUI.syncBig("chkBigNotes","bigNoteInput");
}

function resetStudioControlsToDefaults() {
  TaikoHoriUI.write({});
  document.querySelectorAll("button[data-reset]").forEach((btn) => btn.click());
  setControlValue("blendStyleSelect", "simultaneous");
  setControlValue("leadSourceSelect", "auto");
  setCheckbox("chkSelectivePhrase", false);
  setControlValue("tripleStyleSelect", "pockets");
  setControlValue("rhythmPulseSelect","1");
  setControlValue("rhythmSpeedSelect","auto");
  setControlValue("burstCeilingInput",220);
  setControlValue("phraseCadenceSelect", "classic_4bar");
  for(const cap of ["Easy","Normal","Hard","Oni","Ura"])setControlValue("recovery"+cap+"Select","adaptive");
  setControlValue("quietBehaviorSelect", "downbeat");
  setControlValue("rideModeSelect", "accents_and_solo");
  setControlValue("hihatModeSelect", "legacy");
  TaikoTomUI.write("wizardTomControls");
  setCheckbox("chkAutoSection", true);
  setCheckbox("chkIncludeUra", false);
  setCheckbox("chkBigNotes", false);
  setCheckbox("chkFoldBlasts", false);
  setControlValue("followEasySelect", "vocals");
  setControlValue("followNormalSelect", "vocals");
  setControlValue("followHardSelect", "drums");
  setControlValue("followOniSelect", "hybrid");
  setControlValue("followUraSelect", "hybrid");
  for(const cap of ["Easy","Normal","Hard","Oni","Ura"])setControlValue("policy"+cap+"Select","strict");
}

function setProfileStatus(msg) {
  const spinner = document.getElementById("buildSpinner");
  if (spinner && !wizardState.building) {
    spinner.textContent = msg;
    spinner.style.borderColor = "var(--accent)";
  }
  appendBuildLog(`[Profile] ${msg}`);
}

const COURSE_SPEED_FACTORS={Easy:.70,Normal:.82,Hard:.93,Oni:1,Ura:1};
function defaultCourseSpeed(cap, master){
  return Math.round(Math.max(70,Math.min(280,Number(master||101.343)*COURSE_SPEED_FACTORS[cap])));
}
function setWizardCourseSpeeds(controls, legacyEqual=false){
  const master=controls.target_highway_speed??Number(document.getElementById("highwaySpeedInput").value);
  for(const cap of Object.keys(COURSE_SPEED_FACTORS)){
    const value=controls.target_highway_speed_by_course?.[cap.toLowerCase()] ??
      (legacyEqual?master:defaultCourseSpeed(cap,master));
    setControlValue("speed"+cap+"Input",value);
  }
}
function applyChartControls(controls, legacyEqual=false) {
  if (!controls || typeof controls !== "object") return;
  if(Object.hasOwn(controls,"studio_source_options")){
    studioSourceOptions={...TaikoStudioSource.defaults(),...controls.studio_source_options};
    if(Object.hasOwn(controls,"midi_routing"))applyMidiRouting(controls.midi_routing);
  }else if(Object.hasOwn(controls,"source_arrangement")){
    const restored=TaikoStudioSource.restore(controls.source_arrangement,controls.midi_routing);
    studioSourceOptions=restored.options;applyMidiRouting(restored.route);
  }else if(Object.hasOwn(controls,"midi_routing"))applyMidiRouting(controls.midi_routing);
  paintStudioSource();
  TaikoTomUI.write("wizardTomControls", controls);
  TaikoHoriUI.write(controls.hori_overrides || {});
  const scalarControls = [
    ["highwaySpeedInput", controls.target_highway_speed],
    ["bigNoteInput", controls.big_note_threshold],
    ["quietThreshInput", controls.quiet_guitar_rms_threshold],
    ["quietBehaviorSelect", controls.quiet_guitar_behavior],
    ["secVarietyInput", controls.section_phrase_variety, 100],
    ["tripleStyleSelect", controls.groove_triple_style],
    ["rhythmPulseSelect", controls.rhythm_pulse_multiplier ?? 1],
    ["rhythmSpeedSelect", controls.rhythm_speed_mode ?? "auto"],
    ["burstCeilingInput", controls.burst_speed_ceiling ?? 115],
    ["phraseCadenceSelect", controls.groove_phrase_cadence],
    ["snareUpbeatInput", controls.snare_upbeat_triple_chance, 100],
    ["syncopationInput", controls.groove_syncopation_variety, 100],
    ["donKatBalanceInput", controls.groove_don_kat_balance, 100],
    ["patternPocketsSelect", controls.pattern_pockets_per_bar ?? 1],
    ["streamRateSelect", controls.stream_rate_limit ?? "auto"],
    ["CymbalKaInput", controls.isolated_cymbal_ka_ratio ?? 1.0, 100],
    ["UnknownDrumKaInput", controls.unknown_drum_ka_ratio ?? 0.5, 100],
    ["AudioFoundKaInput", controls.audio_found_ka_ratio ?? -0.05, 100],
    ["SourceBalloonShareInput", controls.source_balloon_share ?? 0, 100],

    ["tripleBpmInput", controls.groove_triple_max_bpm],
    ["tripleHitsInput", controls.groove_triple_max_hits],
    ["tripleRampInput", controls.groove_triple_ramp, 100],
    ["kusudamaInput", controls.kusudama_density, 100],
    ["blendStyleSelect", controls.default_blend_style],
    ["leadSourceSelect", controls.default_phrasing_lead],
    ["vocalMinInput", controls.vocal_min_strength],
    ["guitarMinInput", controls.guitar_min_strength],
    ["cymbalSensInput", controls.cymbal_sensitivity, 100],
    ["rideModeSelect", controls.ride_cymbal_mode],
    ["hihatModeSelect", controls.hihat_mode || "legacy"],
    ["scenePresetSelect", controls.scene_preset],
  ];
  scalarControls.forEach(([id, value, multiplier = 1]) => setControlValue(id, value, multiplier));
  setWizardCourseSpeeds(controls,legacyEqual);
  for(const cap of ["Easy","Normal","Hard","Oni","Ura"])setControlValue("recovery"+cap+"Select",controls.recovery_cadence_by_course?.[cap.toLowerCase()]||"adaptive");

  setCheckbox("chkAutoSection", controls.auto_section_on_build);
  setCheckbox("chkIncludeUra", controls.include_ura ?? false);
  setCheckbox("chkBigNotes", controls.enable_big_notes);
  setCheckbox("chkFoldBlasts", false);
  setCheckbox("chkSelectivePhrase", controls.selective_phrase_parts);

  const courseInputs = [
    ["easy", "rollsEasyInput", controls.fill_roll_density_by_course],
    ["easy", "breathEasyInput", controls.breathing_room_by_course],
    ["normal", "rollsNormalInput", controls.fill_roll_density_by_course],
    ["normal", "breathNormalInput", controls.breathing_room_by_course],
    ["hard", "rollsHardInput", controls.fill_roll_density_by_course],
    ["hard", "breathHardInput", controls.breathing_room_by_course],
    ["oni", "rollsOniInput", controls.fill_roll_density_by_course],
    ["oni", "breathOniInput", controls.breathing_room_by_course],
    ["ura", "rollsUraInput", controls.fill_roll_density_by_course],
    ["ura", "breathUraInput", controls.breathing_room_by_course],
    ["easy", "triplesEasyInput", controls.groove_triple_density_by_course],
    ["normal", "triplesNormalInput", controls.groove_triple_density_by_course],
    ["hard", "triplesHardInput", controls.groove_triple_density_by_course],
    ["oni", "triplesOniInput", controls.groove_triple_density_by_course],
    ["ura", "triplesUraInput", controls.groove_triple_density_by_course],
    ["easy", "doublesEasyInput", controls.groove_double_density_by_course],
    ["normal", "doublesNormalInput", controls.groove_double_density_by_course],
    ["hard", "doublesHardInput", controls.groove_double_density_by_course],
    ["oni", "doublesOniInput", controls.groove_double_density_by_course],
    ["ura", "doublesUraInput", controls.groove_double_density_by_course],
    ["easy", "quadsEasyInput", controls.groove_quad_density_by_course],
    ["normal", "quadsNormalInput", controls.groove_quad_density_by_course],
    ["hard", "quadsHardInput", controls.groove_quad_density_by_course],
    ["oni", "quadsOniInput", controls.groove_quad_density_by_course],
    ["ura", "quadsUraInput", controls.groove_quad_density_by_course],
    ["hard", "streamsHardInput", controls.groove_stream_density_by_course || {"hard":0,"oni":0}],
    ["oni", "streamsOniInput", controls.groove_stream_density_by_course || {"hard":0,"oni":0}],
    ["ura", "streamsUraInput", controls.groove_stream_density_by_course || {"hard":0,"oni":0,"ura":0}],
    ["normal", "compNormalInput", controls.groove_triple_complexity_by_course],
    ["hard", "compHardInput", controls.groove_triple_complexity_by_course],
    ["oni", "compOniInput", controls.groove_triple_complexity_by_course],
    ["ura", "compUraInput", controls.groove_triple_complexity_by_course],
  ];
  courseInputs.forEach(([difficulty, id, values]) => {
    let value = values && (values[difficulty] ?? (difficulty==="ura"?values.oni:undefined));
    if (id.startsWith("rolls") && value == null && controls.fill_rolls_by_course) {
      value = Math.min(100, Number(controls.fill_rolls_by_course[difficulty] || 0) * 15) / 100;
    }
    if (id.startsWith("streams") && value == null) value = 0;
    if (id.startsWith("breath") && value == null) value = 0;
    setControlValue(id, value, 100);
  });

  const difficultyOverrides = {...controls.difficulty_overrides};
  difficultyOverrides.ura ||= difficultyOverrides.oni;
  const variationInputs = { hard: "varHardInput", oni: "varOniInput", ura:"varUraInput" };
  Object.keys(difficultyOverrides).forEach((difficulty) => {
    const rule = difficultyOverrides[difficulty] || {};
    const cap = difficulty[0].toUpperCase() + difficulty.slice(1);
    setControlValue(`density${cap}Input`, rule.density_scale, 100);
    if (variationInputs[difficulty]) setControlValue(variationInputs[difficulty], rule.phrase_variation, 100);
    setControlValue(`follow${cap}Select`, rule.follow_mode);
    setControlValue(`policy${cap}Select`, rule.source_policy || "strict");
    syncRhythmSourceChecks(`follow${cap}Select`);
  });
}

function collectChartControls() {
  const number = (id, divisor = 1) => TaikoControlUI.raw(id, document.getElementById(id).value) / divisor;
  const selectValue = (id, fallback) => {
    const control = document.getElementById(id);
    const value = control.value;
    return value && [...control.options].some((option) => option.value === value) ? value : fallback;
  };
  const difficultyOverrides = {};
  ["easy", "normal", "hard", "oni", "ura"].forEach((difficulty) => {
    const cap = difficulty[0].toUpperCase() + difficulty.slice(1);
    difficultyOverrides[difficulty] = {
      follow_mode: selectValue(`follow${cap}Select`, { easy: "vocals", normal: "vocals", hard: "drums", oni: "hybrid", ura:"hybrid" }[difficulty]),
      source_policy: selectValue(`policy${cap}Select`, "strict"),
      density_scale: number(`density${cap}Input`, 100),
      phrase_variation: ["hard", "oni", "ura"].includes(difficulty)
        ? number(`var${cap}Input`, 100)
        : 0,
    };
  });
  const byCourse = (prefix, courses) => Object.fromEntries(
    courses.map((difficulty) => [
      difficulty,
      number(`${prefix}${difficulty[0].toUpperCase()}${difficulty.slice(1)}Input`, 100),
    ]),
  );
  return {
    target_highway_speed: number("highwaySpeedInput"),
    target_highway_speed_by_course: Object.fromEntries(Object.keys(COURSE_SPEED_FACTORS).map(cap=>[cap.toLowerCase(),number("speed"+cap+"Input")])) ,
    big_note_threshold: number("bigNoteInput"),
    quiet_guitar_rms_threshold: number("quietThreshInput"),
    quiet_guitar_behavior: selectValue("quietBehaviorSelect", "downbeat"),
    fill_roll_density_by_course: byCourse("rolls", ["easy", "normal", "hard", "oni", "ura"]),
    breathing_room_by_course: byCourse("breath", ["easy", "normal", "hard", "oni", "ura"]),
    recovery_cadence_by_course:Object.fromEntries(["Easy","Normal","Hard","Oni","Ura"].map(cap=>[cap.toLowerCase(),selectValue("recovery"+cap+"Select","adaptive")])),
    groove_triple_density_by_course: byCourse("triples", ["easy", "normal", "hard", "oni", "ura"]),
    groove_double_density_by_course: byCourse("doubles", ["easy", "normal", "hard", "oni", "ura"]),
    groove_quad_density_by_course: byCourse("quads", ["easy", "normal", "hard", "oni", "ura"]),
    groove_stream_density_by_course: byCourse("streams", ["hard", "oni", "ura"]),
    include_ura: document.getElementById("chkIncludeUra").checked,
    groove_triple_complexity_by_course: byCourse("comp", ["normal", "hard", "oni", "ura"]),
    groove_phrase_cadence: selectValue("phraseCadenceSelect", "classic_4bar"),
    snare_upbeat_triple_chance: number("snareUpbeatInput", 100),
    groove_syncopation_variety: number("syncopationInput", 100),
    groove_don_kat_balance: number("donKatBalanceInput", 100),
    stream_rate_limit:selectValue("streamRateSelect","auto")==="auto"?null:Number(selectValue("streamRateSelect","auto")),
    pattern_pockets_per_bar:Number(selectValue("patternPocketsSelect","1")),
    isolated_cymbal_ka_ratio: number("CymbalKaInput",100),
    unknown_drum_ka_ratio: number("UnknownDrumKaInput",100),
    audio_found_ka_ratio: number("AudioFoundKaInput",100)<0?null:number("AudioFoundKaInput",100),
    source_balloon_share: number("SourceBalloonShareInput",100),

    kusudama_density: number("kusudamaInput", 100),
    scene_preset: document.getElementById("scenePresetSelect").value,
    groove_triple_ramp: number("tripleRampInput", 100),
    groove_triple_style: selectValue("tripleStyleSelect", "pockets"),
    rhythm_pulse_multiplier: Number(selectValue("rhythmPulseSelect","1")),
    rhythm_speed_mode: selectValue("rhythmSpeedSelect","auto"),
    burst_speed_ceiling: Number(document.getElementById("burstCeilingInput").value)>=120?Number(document.getElementById("burstCeilingInput").value):null,
    groove_triple_max_hits: number("tripleHitsInput"),
    groove_triple_max_bpm: number("tripleBpmInput"),
    section_phrase_variety: number("secVarietyInput", 100),
    auto_section_on_build: document.getElementById("chkAutoSection").checked,
    enable_big_notes: document.getElementById("chkBigNotes").checked,
    fold_blasts_to_rolls: false,
    ride_cymbal_mode: selectValue("rideModeSelect", "accents_and_solo"),
    hihat_mode: selectValue("hihatModeSelect", "legacy"),
    ...TaikoTomUI.read("wizardTomControls"),
    vocal_min_strength: number("vocalMinInput"),
    guitar_min_strength: number("guitarMinInput"),
    cymbal_sensitivity: number("cymbalSensInput", 100),
    default_blend_style: selectValue("blendStyleSelect", "simultaneous"),
    default_phrasing_lead: selectValue("leadSourceSelect", "auto"),
    selective_phrase_parts: document.getElementById("chkSelectivePhrase").checked,
    difficulty_overrides: difficultyOverrides,
    midi_routing:readMidiRouting(),
    studio_source_options:structuredClone(studioSourceOptions),
    hori_overrides: TaikoHoriUI.read(),
  };
}

function setupEventListeners() {
  setupMidiRouting();
  // Tab Switching
  document.querySelectorAll(".studio-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".studio-tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".studio-tab-content").forEach((c) => c.classList.remove("active"));
      btn.classList.add("active");
      const target = document.getElementById(btn.dataset.tab);
      if (target) target.classList.add("active");
    });
  });

  // Slider readouts sync
  const bindSlider = (id, lblId, fmt) => {
    const el = document.getElementById(id);
    const lbl = document.getElementById(lblId);
    if (!el || !lbl) return;
    el.addEventListener("input", () => { lbl.textContent = fmt(el.value); });
  };
  bindSlider("secVarietyInput", "lblSecVariety", (v) => `${v}%`);
  bindSlider("highwaySpeedInput", "lblSpeed", (v) => Number(v).toFixed(0));
  for(const cap of Object.keys(COURSE_SPEED_FACTORS))bindSlider("speed"+cap+"Input","lblSpeed"+cap,v=>Number(v).toFixed(0));
  document.getElementById("highwaySpeedInput").addEventListener("input",e=>{
    // Genuine user master changes set all; applying a saved profile/workspace
    // updates individual values separately and must not overwrite them.
    if(e.isTrusted)for(const cap of Object.keys(COURSE_SPEED_FACTORS))setControlValue("speed"+cap+"Input",Number(e.target.value));
  });
  bindSlider("bigNoteInput", "lblBig", (v) => TaikoControlUI.format("bigNoteInput", v));
  bindSlider("densityEasyInput", "lblDensityEasy", (v) => `${v}%`);
  bindSlider("densityNormalInput", "lblDensityNormal", (v) => `${v}%`);
  bindSlider("densityHardInput", "lblDensityHard", (v) => `${v}%`);
  bindSlider("densityOniInput", "lblDensityOni", (v) => `${v}%`);
  bindSlider("densityUraInput", "lblDensityUra", (v) => `${v}%`);
  bindSlider("varHardInput", "lblVarHard", (v) => `${v}%`);
  bindSlider("varOniInput", "lblVarOni", (v) => `${v}%`);
  bindSlider("varUraInput", "lblVarUra", (v) => `${v}%`);
  bindSlider("kusudamaInput", "lblKusudama", (v) => `${v}%`);
  bindSlider("rollsEasyInput", "lblRollsEasy", (v) => `${v}%`);
  bindSlider("breathEasyInput", "lblBreathEasy", (v) => `${v}%`);
  bindSlider("rollsNormalInput", "lblRollsNormal", (v) => `${v}%`);
  bindSlider("breathNormalInput", "lblBreathNormal", (v) => `${v}%`);
  bindSlider("rollsHardInput", "lblRollsHard", (v) => `${v}%`);
  bindSlider("breathHardInput", "lblBreathHard", (v) => `${v}%`);
  bindSlider("rollsOniInput", "lblRollsOni", (v) => `${v}%`);
  bindSlider("breathOniInput", "lblBreathOni", (v) => `${v}%`);
  bindSlider("rollsUraInput", "lblRollsUra", (v) => `${v}%`);
  bindSlider("breathUraInput", "lblBreathUra", (v) => `${v}%`);
  bindSlider("triplesEasyInput", "lblTriplesEasy", (v) => `${v}%`);
  bindSlider("triplesNormalInput", "lblTriplesNormal", (v) => `${v}%`);
  bindSlider("triplesHardInput", "lblTriplesHard", (v) => `${v}%`);
  bindSlider("triplesOniInput", "lblTriplesOni", (v) => `${v}%`);
  bindSlider("triplesUraInput", "lblTriplesUra", (v) => `${v}%`);
  bindSlider("doublesEasyInput", "lblDoublesEasy", (v) => `${v}%`);
  bindSlider("doublesNormalInput", "lblDoublesNormal", (v) => `${v}%`);
  bindSlider("doublesHardInput", "lblDoublesHard", (v) => `${v}%`);
  bindSlider("doublesOniInput", "lblDoublesOni", (v) => `${v}%`);
  bindSlider("doublesUraInput", "lblDoublesUra", (v) => `${v}%`);
  bindSlider("quadsEasyInput", "lblQuadsEasy", (v) => `${v}%`);
  bindSlider("quadsNormalInput", "lblQuadsNormal", (v) => `${v}%`);
  bindSlider("quadsHardInput", "lblQuadsHard", (v) => `${v}%`);
  bindSlider("quadsOniInput", "lblQuadsOni", (v) => `${v}%`);
  bindSlider("quadsUraInput", "lblQuadsUra", (v) => `${v}%`);
  bindSlider("streamsHardInput", "lblStreamsHard", (v) => `${v}%`);
  bindSlider("streamsOniInput", "lblStreamsOni", (v) => `${v}%`);
  bindSlider("streamsUraInput", "lblStreamsUra", (v) => `${v}%`);
  bindSlider("snareUpbeatInput", "lblSnareUpbeat", (v) => `${v}%`);
  bindSlider("syncopationInput", "lblSyncopation", (v) => `${v}%`);
  bindSlider("donKatBalanceInput", "lblDonKatBalance", (v) => `${v}%`);
  bindSlider("CymbalKaInput","lblCymbalKa",v=>Number(v)<0?"Auto":v+"%");
  bindSlider("UnknownDrumKaInput","lblUnknownDrumKa",v=>Number(v)<0?"Auto":v+"%");
  bindSlider("SourceBalloonShareInput","lblSourceBalloonShare",v=>v+"%");
  bindSlider("AudioFoundKaInput","lblAudioFoundKa",v=>Number(v)<0?"Auto":v+"%");

  bindSlider("compNormalInput", "lblCompNormal", (v) => `${v}%`);
  bindSlider("compHardInput", "lblCompHard", (v) => `${v}%`);
  bindSlider("compOniInput", "lblCompOni", (v) => `${v}%`);
  bindSlider("compUraInput", "lblCompUra", (v) => `${v}%`);
  bindSlider("tripleBpmInput", "lblTripleBpm", (v) => v);
  bindSlider("burstCeilingInput","lblBurstCeiling",v=>Number(v)>=120?String(v):"Legacy");
  bindSlider("tripleRampInput", "lblTripleRamp", (v) => `${v}%`);
  bindSlider("tripleHitsInput", "lblTripleHits", (v) => v);
  bindSlider("quietThreshInput", "lblQuietThresh", (v) => Number(v).toFixed(2));
  bindSlider("vocalMinInput", "lblVocalMin", (v) => TaikoControlUI.format("vocalMinInput", v));
  bindSlider("guitarMinInput", "lblGuitarMin", (v) => TaikoControlUI.format("guitarMinInput", v));
  bindSlider("cymbalSensInput", "lblCymbalSens", (v) => `${v}%`);

  // Individual Slider Reset Buttons
  document.querySelectorAll("button[data-reset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const resetKey = btn.dataset.reset;
      const defVal = btn.dataset.default;
      if(resetKey==="highwaySpeed"){
        setControlValue("highwaySpeedInput",Number(defVal));
        setWizardCourseSpeeds({target_highway_speed:Number(defVal)});
        return;
      }
      if(resetKey.startsWith("speed")&&Object.hasOwn(COURSE_SPEED_FACTORS,resetKey.slice(5))){
        const cap=resetKey.slice(5);
        setControlValue("speed"+cap+"Input",defaultCourseSpeed(cap,document.getElementById("highwaySpeedInput").value));
        return;
      }
      const inputMap = {
        secVariety: ["secVarietyInput", "lblSecVariety", (v) => `${v}%`],
        highwaySpeed: ["highwaySpeedInput", "lblSpeed", (v) => Number(v).toFixed(0)],
        bigNote: ["bigNoteInput", "lblBig", (v) => TaikoControlUI.format("bigNoteInput", v)],
        densityEasy: ["densityEasyInput", "lblDensityEasy", (v) => `${v}%`],
        densityNormal: ["densityNormalInput", "lblDensityNormal", (v) => `${v}%`],
        densityHard: ["densityHardInput", "lblDensityHard", (v) => `${v}%`],
        densityOni: ["densityOniInput", "lblDensityOni", (v) => `${v}%`],
        densityUra: ["densityUraInput", "lblDensityUra", (v) => `${v}%`],
        varHard: ["varHardInput", "lblVarHard", (v) => `${v}%`],
        varOni: ["varOniInput", "lblVarOni", (v) => `${v}%`],
        varUra: ["varUraInput", "lblVarUra", (v) => `${v}%`],
        kusudama: ["kusudamaInput", "lblKusudama", (v) => `${v}%`],
        rollsEasy: ["rollsEasyInput", "lblRollsEasy", (v) => `${v}%`],
        breathEasy: ["breathEasyInput", "lblBreathEasy", (v) => `${v}%`],
        rollsNormal: ["rollsNormalInput", "lblRollsNormal", (v) => `${v}%`],
        breathNormal: ["breathNormalInput", "lblBreathNormal", (v) => `${v}%`],
        rollsHard: ["rollsHardInput", "lblRollsHard", (v) => `${v}%`],
        breathHard: ["breathHardInput", "lblBreathHard", (v) => `${v}%`],
        rollsOni: ["rollsOniInput", "lblRollsOni", (v) => `${v}%`],
        breathOni: ["breathOniInput", "lblBreathOni", (v) => `${v}%`],
        rollsUra: ["rollsUraInput", "lblRollsUra", (v) => `${v}%`],
        breathUra: ["breathUraInput", "lblBreathUra", (v) => `${v}%`],
        triplesEasy: ["triplesEasyInput", "lblTriplesEasy", (v) => `${v}%`],
        triplesNormal: ["triplesNormalInput", "lblTriplesNormal", (v) => `${v}%`],
        triplesHard: ["triplesHardInput", "lblTriplesHard", (v) => `${v}%`],
        triplesOni: ["triplesOniInput", "lblTriplesOni", (v) => `${v}%`],
        triplesUra: ["triplesUraInput", "lblTriplesUra", (v) => `${v}%`],
        doublesEasy: ["doublesEasyInput", "lblDoublesEasy", (v) => `${v}%`],
        doublesNormal: ["doublesNormalInput", "lblDoublesNormal", (v) => `${v}%`],
        doublesHard: ["doublesHardInput", "lblDoublesHard", (v) => `${v}%`],
        doublesOni: ["doublesOniInput", "lblDoublesOni", (v) => `${v}%`],
        doublesUra: ["doublesUraInput", "lblDoublesUra", (v) => `${v}%`],
        quadsEasy: ["quadsEasyInput", "lblQuadsEasy", (v) => `${v}%`],
        quadsNormal: ["quadsNormalInput", "lblQuadsNormal", (v) => `${v}%`],
        quadsHard: ["quadsHardInput", "lblQuadsHard", (v) => `${v}%`],
        quadsOni: ["quadsOniInput", "lblQuadsOni", (v) => `${v}%`],
        quadsUra: ["quadsUraInput", "lblQuadsUra", (v) => `${v}%`],
        streamsHard: ["streamsHardInput", "lblStreamsHard", (v) => `${v}%`],
        streamsOni: ["streamsOniInput", "lblStreamsOni", (v) => `${v}%`],
        streamsUra: ["streamsUraInput", "lblStreamsUra", (v) => `${v}%`],
        snareUpbeat: ["snareUpbeatInput", "lblSnareUpbeat", (v) => `${v}%`],
        syncopation: ["syncopationInput", "lblSyncopation", (v) => `${v}%`],
        donKatBalance: ["donKatBalanceInput", "lblDonKatBalance", (v) => `${v}%`],
        CymbalKa: ["CymbalKaInput","lblCymbalKa",v=>Number(v)<0?"Auto":v+"%"],
        UnknownDrumKa: ["UnknownDrumKaInput","lblUnknownDrumKa",v=>Number(v)<0?"Auto":v+"%"],
        SourceBalloonShare: ["SourceBalloonShareInput","lblSourceBalloonShare",v=>v+"%"],
        AudioFoundKa: ["AudioFoundKaInput","lblAudioFoundKa",v=>Number(v)<0?"Auto":v+"%"],

        compNormal: ["compNormalInput", "lblCompNormal", (v) => `${v}%`],
        compHard: ["compHardInput", "lblCompHard", (v) => `${v}%`],
        compOni: ["compOniInput", "lblCompOni", (v) => `${v}%`],
        compUra: ["compUraInput", "lblCompUra", (v) => `${v}%`],
        tripleBpm: ["tripleBpmInput", "lblTripleBpm", (v) => v],
        tripleRamp: ["tripleRampInput", "lblTripleRamp", (v) => `${v}%`],
        tripleHits: ["tripleHitsInput", "lblTripleHits", (v) => v],
        quietThresh: ["quietThreshInput", "lblQuietThresh", (v) => Number(v).toFixed(2)],
        vocalMin: ["vocalMinInput", "lblVocalMin", (v) => TaikoControlUI.format("vocalMinInput", v)],
        guitarMin: ["guitarMinInput", "lblGuitarMin", (v) => TaikoControlUI.format("guitarMinInput", v)],
        cymbalSens: ["cymbalSensInput", "lblCymbalSens", (v) => `${v}%`],
      };
      const entry = inputMap[resetKey];
      if (entry) {
        const [inpId, lblId, fmt] = entry;
        const inp = document.getElementById(inpId);
        const lbl = document.getElementById(lblId);
        if (inp && lbl) {
          inp.value = String(TaikoControlUI.display(inpId, defVal));
          lbl.textContent = fmt(inp.value);
        }
      }
    });
  });

  // Reset All Studio Sliders
  document.getElementById("btnResetAllStudio")?.addEventListener("click", () => {
    studioSourceOptions=TaikoStudioSource.defaults();
    resetStudioControlsToDefaults();
    paintMidiRouting();
    loadedStudioProfile="";
    studioProfileByMode[document.getElementById("arrangementBuildMode").value]="";
    document.getElementById("sliderProfileSelect").value="";
    updateWizardProfileDetails();
    saveWizardSession();
    setProfileStatus("Reset all Chart Controls Studio sliders to defaults.");
  });

  document.getElementById("sliderProfileSelect")?.addEventListener("change", (event) => {
    updateWizardProfileDetails();
    const nameInput = document.getElementById("sliderProfileNameInput");
    const val = event.target.value || "";
    if (!nameInput || !val) return;
    nameInput.value = val.startsWith("__builtin__:") ? val.slice("__builtin__:".length) : val;
  });

  document.getElementById("btnSaveProfile")?.addEventListener("click", async () => {
    const nameInput = document.getElementById("sliderProfileNameInput");
    const sel = document.getElementById("sliderProfileSelect");
    let name = (nameInput?.value || "").trim();
    if (!name && sel?.value && !sel.value.startsWith("__builtin__:")) {
      name = sel.value.trim();
    }
    if (!name) {
      setProfileStatus("Enter a profile name in the 'Profile name' box first.");
      nameInput?.focus();
      return;
    }
    try {
      if(!midiRoutingGuard())return;
      const controls=collectChartControls();
      const {recipe,broadened}=TaikoProfiles.recipeForRoute(controls.midi_routing,midiInventoryResult);
      if(broadened&&!await labConfirm("Save portable routing?","Family weights and routing controls will be saved. Individual track selections and track weights remain specific to this song; loading the profile will select all matching tracks.","Save family profile"))return;
      if(wizardState.profiles[name.slice(0,60)]&&!await labConfirm("Replace profile?",name.slice(0,60),"Replace"))return;
      delete controls.midi_routing;
      const opts=studioSourceOptions;
      controls.studio_source_recipe=opts.engine==="unified"?{
        fidelity:opts.fidelity,lead:opts.lead,primary:opts.primary,vocalSustainPriority:!!opts.vocalSustainPriority,audioFillRolls:!!opts.audioFillRolls,courseFocus:{...(opts.courseFocus||{})}
      }:null;
      delete controls.studio_source_options; // Exact track assignments and fingerprints stay with the song.
      controls.midi_routing_recipe=recipe;
      const res = await fetch(`/api/slider-profiles/${encodeURIComponent(name)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(controls),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not save slider profile.");
      wizardState.profiles = data.profiles || {};
      populateProfiles();
      if (sel) sel.value = data.name;
      updateWizardProfileDetails();
      if (nameInput) nameInput.value = data.name;
      setProfileStatus(`Saved profile "${data.name}" (portable family routing).`);
    } catch (err) {
      setProfileStatus(`Save failed: ${err.message}`);
    }
  });

  document.getElementById("btnLoadProfile")?.addEventListener("click", () => {
    const val = document.getElementById("sliderProfileSelect")?.value || "";
    let profile = null;
    let displayName = val;
    if (val.startsWith("__builtin__:")) {
      displayName = val.slice("__builtin__:".length);
      profile = wizardState.builtinProfiles[displayName];
    } else if (val) {
      profile = wizardState.profiles[val];
    }
    if (!val || !profile) {
      setProfileStatus("Select a preset or saved profile to load.");
      return;
    }
    let routing,nextOptions;
    const studio=TaikoProfiles.studioRecipe(val,wizardState.builtinProfileInfo||{},profile);
    try{
      if(document.getElementById("arrangementBuildMode").value==="locked"&&studioSourceOptions.unsupported)
        throw Error("This saved arrangement has scopes this Builder cannot edit yet.");
      if(studio&&document.getElementById("arrangementBuildMode").value==="locked"&&!midiInventoryResult?.alignment_verified)
        throw Error("Scan the workspace staged MIDI with verified alignment first.");
      nextOptions=TaikoStudioSource.defaults();
      if(studio){
        nextOptions={...nextOptions,engine:"unified",fidelity:studio.fidelity,lead:studio.lead,primary:studio.primary,vocalSustainPriority:!!studio.vocalSustainPriority,audioFillRolls:!!studio.audioFillRolls,courseFocus:{...(studio.courseFocus||{})}};
        // Retain verified assignments for this song; never load them from a profile.
        if(studioSourceOptions.roleOverrideSha===midiInventoryResult?.sha256){
          nextOptions.roleOverrides={...(studioSourceOptions.roleOverrides||{})};
          nextOptions.roleOverrideSha=studioSourceOptions.roleOverrideSha;
        }
      }
      const inventory=TaikoStudioSource.effectiveInventory(midiInventoryResult,nextOptions,{strict:true});
      routing=TaikoProfiles.midiRouting(val,wizardState.builtinProfileInfo||{},inventory,profile,true);
      if(studio)TaikoStudioSource.compile(routing,inventory,nextOptions);
      else if(routing===undefined&&studioSourceOptions.engine==="unified")routing=null;
    }catch(error){setProfileStatus(error.message);return;}
    const starter = TaikoProfiles.isBuiltin(val) && wizardState.builtinProfileInfo?.[displayName];
    profile = {...profile, enable_big_notes: profile.enable_big_notes??false, hori_overrides: profile.hori_overrides ?? TaikoHoriUI.read()};
    delete profile.midi_routing; // song-specific, never a profile
    delete profile.studio_source_options;delete profile.source_arrangement;
    studioSourceOptions=nextOptions;
    if (starter) {
      // New starter profiles are complete arrangement settings only.
      // Preserve project options, including optional Ura and visual highway speed.
      applyChartControls({...profile, include_ura: document.getElementById("chkIncludeUra").checked});
    } else {
      resetStudioControlsToDefaults();
      applyChartControls(profile,!TaikoProfiles.isBuiltin(val));
    }
    if(routing!==undefined){
      delete studioSourceOptions.savedRoles;
      if(!routing)studioSourceOptions=TaikoStudioSource.defaults();
      applyMidiRouting(routing);
    }
    updateWizardProfileDetails();
    loadedStudioProfile=val;
    studioProfileByMode[document.getElementById("arrangementBuildMode").value]=val;
    const nameInput = document.getElementById("sliderProfileNameInput");
    if (nameInput) nameInput.value = displayName;
    saveWizardSession();
    setProfileStatus(`Loaded profile "${displayName}".`);
  });

  document.getElementById("btnDeleteProfile")?.addEventListener("click", async () => {
    const val = document.getElementById("sliderProfileSelect")?.value || "";
    if (!val) {
      setProfileStatus("Select a saved slider profile to delete.");
      return;
    }
    if (val.startsWith("__builtin__:")) {
      setProfileStatus("Built-in presets cannot be deleted (save a copy with a custom name instead).");
      return;
    }
    try {
      const res = await fetch(`/api/slider-profiles/${encodeURIComponent(val)}`, { method: "DELETE" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not delete slider profile.");
      wizardState.profiles = data.profiles || {};
      populateProfiles();
      document.getElementById("sliderProfileNameInput").value = "";
      setProfileStatus(`Deleted profile "${val}".`);
    } catch (err) {
      setProfileStatus(`Delete failed: ${err.message}`);
    }
  });

  document.getElementById("arrangementBuildMode").addEventListener("change",()=>{
    if(wizardState.building)return;
    updateArrangementMode();
  });
  // Navigation Button
  document.getElementById("btnOpenConsole").addEventListener("click", () => {
    if(wizardState.building||workspaceLoading)return labNotice("Wait for the current workspace/build operation.");
    saveWizardSession();
    const target = activeDraft ? `project:${activeDraft}` : activeWorkspace;
    window.location.href = target ? `/console?song=${encodeURIComponent(target)}` : "/console?empty=1";
  });
  document.getElementById("workspaceSelect").addEventListener("change",e=>selectWorkspace(e.target.value));
  document.getElementById("btnNewWorkspace").addEventListener("click",()=>selectWorkspace(""));
  document.getElementById("btnRefreshWorkspaces").addEventListener("click",()=>{if(!workspaceLoading&&!wizardState.building)refreshWorkspaceChoices();});
  document.getElementById("btnRecoveryManager").addEventListener("click",()=>{
    if(workspaceLoading||wizardState.building)return labNotice("Finish the current Builder operation first.");
    window.TaikoRecovery.open(refreshWorkspaceChoices);
  });
  window.addEventListener("pagehide", saveWizardSession);

  // Keep the last append-tag choice independent of per-song draft state.
  const tagKey="taikolab-studio-append-tag";
  const saveAppendTag=()=>{try{localStorage.setItem(tagKey,JSON.stringify({
    enabled:document.getElementById("chkAppendVersion").checked,
    tag:document.getElementById("titleAppendInput").value
  }));}catch(_e){}};

  for(const id of ["chkAppendVersion","titleAppendInput"])
    document.getElementById(id).addEventListener("input",saveAppendTag);
  window.addEventListener("pagehide",saveAppendTag);
  restoreLastAppendTag();
  // Version Tag Buttons
  document.getElementById("btnClearTag").addEventListener("click", () => {
    document.getElementById("chkAppendVersion").checked = false;
    document.getElementById("titleAppendInput").value = "";
    saveAppendTag();updatePreview();
  });

  ["titleInput", "artistInput", "chkAppendVersion", "titleAppendInput"].forEach((id) => {
    document.getElementById(id)?.addEventListener("input", updatePreview);
  });

  // Audiometa key save: the saved credential is represented by a placeholder only.
  document.getElementById("btnSaveKey")?.addEventListener("click", async () => {
    const input = document.getElementById("apiKeyInput");
    const key = input?.value.trim() || "";
    if (!key) {
      labNotice(input?.dataset.savedKey === "true"
        ? "An Audiometa key is already saved. Enter a new key to replace it."
        : "Enter an Audiometa API key first.");
      return;
    }
    try {
      const res = await fetch("/api/wizard/save-api-key", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      input.value = "";
      input.dataset.savedKey = "true";
      input.placeholder = "\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022 (saved; enter a new key to replace)";
      labNotice("Audiometa API key saved securely. Any previously saved key was replaced.");
    } catch (error) {
      labNotice(`Could not save Audiometa API key: ${error.message || error}`);
    }
  });

  // Audiometa Track Lookup
  document.getElementById("btnLookupMeta")?.addEventListener("click", async () => {
    const artist = document.getElementById("artistInput").value.trim();
    const title = document.getElementById("titleInput").value.trim();
    const key = document.getElementById("apiKeyInput").value.trim();
    const status = document.getElementById("lblMetaStatus");
    if (!artist && !title) { labNotice("Enter title or artist first."); return; }
    if (status) status.textContent = "Searching Audiometa over HTTPS...";
    try {
      const res = await fetch("/api/wizard/search-metadata", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ artist, title, key }),
      });
      const data = await res.json();
      if (data.results && data.results.length > 0) {
        const wrap = document.getElementById("metaSuggestionsWrap");
        const sel = document.getElementById("metaSuggestionsSelect");
        wrap.classList.remove("hidden");
        sel.innerHTML = "";
        data.results.forEach((item) => {
          const opt = document.createElement("option");
          opt.value = JSON.stringify(item);
          opt.textContent = `${item.artist} - ${item.title} (${item.display_text || ""})`;
          sel.appendChild(opt);
        });
        sel.onchange = () => {
          const chosen = JSON.parse(sel.value);
          document.getElementById("titleInput").value = chosen.title;
          document.getElementById("artistInput").value = chosen.artist;
          updatePreview();
        };
        if (status) status.textContent = `Found ${data.results.length} Audiometa tracks!`;
      } else {
        if (status) status.textContent = "No Audiometa tracks found.";
      }
    } catch (_e) {
      if (status) status.textContent = "Could not reach Audiometa.";
    }
  });

  // Windows File Browse dialogs
  const wireBrowse = (btnId, inputId, endpoint) => {
    document.getElementById(btnId)?.addEventListener("click", async () => {
      const browseWorkspace=activeWorkspace;
      const initialdir = inputId === "songsDirInput" ? document.getElementById(inputId).value.trim() : wizardState.directories[endpoint] || "";
      const res = await fetch(`/api/wizard/browse?kind=${endpoint}&initialdir=${encodeURIComponent(initialdir)}`);
      if (res.ok) {
        const json = await res.json();
        if (json.path) {
          if (json.remembered_directory) {
            wizardState.directories[endpoint]=json.remembered_directory;
            renderSourceNotes();
          }
          if (activeWorkspace!==browseWorkspace||wizardState.building)return;
          if (activeWorkspace&&endpoint in sourceFields) {
            await chooseReplacement(endpoint,json.path);
            return;
          }
          document.getElementById(inputId).value = json.path;
          if (inputId === "songsDirInput") {
            await persistSongsDirectory();
          }
          // Never remember automatic workspace fallback directories.
          if (endpoint === "audio" && json.title) {
            document.getElementById("titleInput").value = json.title;
            if (json.artist) document.getElementById("artistInput").value = json.artist;
          }
          saveWizardSession();
          updatePreview();
        }
      }
    });
  };
  for(const [kind,name] of Object.entries(sourceFields)){
    document.getElementById("btnFind"+name).addEventListener("click",()=>searchSourceCandidates(kind));
    sourceInput(kind).addEventListener("input",renderSourceNotes);
  }
  document.getElementById("btnCloseSourceRecovery").addEventListener("click",()=>{
    sourceFindLog("editor","Source finder closed; staged files unchanged.");closeSourceRecovery();
  });
  document.getElementById("sourceCandidateSelect").addEventListener("change",e=>{
    document.getElementById("btnUseSource").disabled=!e.target.value;
  });
  document.getElementById("btnUseSource").addEventListener("click",async()=>{
    const path=document.getElementById("sourceCandidateSelect").value;
    if(!path||!sourceSearchKind)return;
    try{
      if(await chooseReplacement(sourceSearchKind,path)){
        sourceFindLog("editor","Source replacement selected for next full build: "+path);
        closeSourceRecovery();
      }else sourceFindLog("editor","Source replacement cancelled.");
    }catch(e){sourceFindLog("error","Source replacement failed: "+e.message);}
  });
  document.getElementById("btnScanSourcePath").addEventListener("click",()=>{
    const path=document.getElementById("sourceFolderPath").value.trim().replace(/^"|"$/g,"");
    if(!sourceSearchKind||!path){document.getElementById("sourceRecoveryStatus").textContent="Enter a folder first.";return;}
    searchSourceCandidates(sourceSearchKind,path);
  });
  document.getElementById("btnSearchSourceFolder").addEventListener("click",async()=>{
    const kind=sourceSearchKind,song=activeWorkspace,token=sourceSearchToken;
    const btn=document.getElementById("btnSearchSourceFolder");
    const status=document.getElementById("sourceRecoveryStatus");
    if(!kind){status.textContent="Click Find next to a source first.";sourceFindLog("error",status.textContent);return;}
    btn.disabled=true;status.textContent="Waiting for folder picker…";
    sourceFindLog("editor","Opening source folder picker for "+kind);
    try{
      const res=await fetch("/api/wizard/browse?kind=source_folder&initialdir="+encodeURIComponent(wizardState.directories[kind]||""));
      const data=await sourceFindJson(res);
      if(song!==activeWorkspace||token!==sourceSearchToken)return;
      if(data.path)await searchSourceCandidates(kind,data.path);
      else{status.textContent="Folder selection cancelled.";sourceFindLog("editor",status.textContent);}
    }catch(e){if(token===sourceSearchToken){status.textContent="Folder picker failed: "+e.message+". Paste a folder path above.";sourceFindLog("error",status.textContent);}}
    finally{btn.disabled=false;}
  });
  renderSourceNotes();
  document.getElementById("btnSaveSourceLibraries").addEventListener("click",async()=>{
    const status=document.getElementById("sourceLibraryStatus"),button=document.getElementById("btnSaveSourceLibraries");
    button.disabled=true;status.textContent="Saving library folders…";
    try{
      const response=await fetch("/api/wizard/source-libraries",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({music:document.getElementById("musicLibraryRoot").value,scores:document.getElementById("scoreLibraryRoot").value})});
      const data=await sourceFindJson(response);
      document.getElementById("musicLibraryRoot").value=data.music||"";
      document.getElementById("scoreLibraryRoot").value=data.scores||"";
      status.textContent="Saved. Reopen the workspace to refresh source paths.";
      sourceFindLog("editor",status.textContent);
    }catch(e){status.textContent="Unable to save: "+e.message;sourceFindLog("error",status.textContent);}
    finally{button.disabled=false;}
  });
  wireBrowse("btnBrowseAudio", "audioPathInput", "audio");
  wireBrowse("btnBrowseMidi", "midiPathInput", "midi");
  document.getElementById("midiPathInput").addEventListener("input",()=>refreshMidiInventory());
  document.getElementById("btnScanMidiTracks").addEventListener("click",()=>refreshMidiInventory(true));
  wireBrowse("btnBrowseGp", "gpPathInput", "gp");
  wireBrowse("btnBrowseMusicxml", "musicxmlPathInput", "musicxml");
  document.getElementById("btnClearMusicxml")?.addEventListener("click", () => {
    document.getElementById("musicxmlPathInput").value = "";
    renderSourceNotes();saveWizardSession();
  });
  wireBrowse("btnBrowseSongsDir", "songsDirInput", "folder");
  wireBrowse("btnBrowseGameExe", "songsDirInput", "exe");
  document.getElementById("songsDirInput")?.addEventListener("input", () => {
    document.getElementById("exportBoxDetails").hidden = true;
    document.getElementById("exportDestinationStatus").textContent = "Unsaved destination — save before exporting.";
  });
  document.getElementById("btnSaveExportDestination")?.addEventListener("click", () => persistSongsDirectory());
  document.getElementById("btnSaveExportBox")?.addEventListener("click", () => persistSongsDirectory(true));
  document.getElementById("exportSettingsDrawer")?.addEventListener("toggle", event => {
    if (!exportSettingsLoaded) return;
    const drawer = event.currentTarget;
    if (!drawer.open && (!savedExportPath || document.getElementById("songsDirInput").value.trim() !== savedExportPath)) {
      drawer.open = true;
      return;
    }
    if (savedExportPath) fetch("/api/wizard/settings",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({export_settings_open:drawer.open})}).catch(console.error);
  });
  document.addEventListener("input", handleWizardSessionInput);
  document.addEventListener("change", handleWizardSessionInput);
  document.addEventListener("taiko-hori-change", saveWizardSession);

  document.getElementById("btnBuildAndLaunch")?.addEventListener("click", startBuild);
}

function handleWizardSessionInput(event) {
  const control = event.target;
  if (
    control instanceof HTMLInputElement ||
    control instanceof HTMLSelectElement
  ) {
    if (control.id === "metaSuggestionsSelect") return;
    clearTimeout(wizardSessionSaveTimer);
    wizardSessionSaveTimer = setTimeout(saveWizardSession, 150);
  }
}

function saveWizardSession() {
  if (!wizardReady || workspaceLoading) return;
  saveStudioDraft();
  const sliders = Object.fromEntries(
    [...document.querySelectorAll('input[type="range"][id]')].map((control) => [
      control.id,
      String(TaikoControlUI.raw(control.id, control.value)),
    ]),
  );
  const selects = Object.fromEntries(
    [...document.querySelectorAll("select[id]")]
      .filter((el) => !["sliderProfileSelect", "metaSuggestionsSelect","arrangementBuildMode"].includes(el.id))
      .map((control) => [control.id, control.value]),
  );
  const checkboxes = Object.fromEntries(
    [...document.querySelectorAll('input[type="checkbox"][id]')].map((control) => [
      control.id,
      control.checked,
    ]),
  );
  const session = {
    workspaceId: activeWorkspace,
    draftId: activeDraft,
    alignmentDefaultVersion: 1,
    midi_routing:readMidiRouting(),
    studio_source_options:structuredClone(studioSourceOptions),
    hori_overrides: TaikoHoriUI.read(),
    metadataKey: projectMetadataKey,
    sliders,
    selects,
    checkboxes,
    audio_path: document.getElementById("audioPathInput")?.value || "",
    midi_path: document.getElementById("midiPathInput")?.value || "",
    gp_path: document.getElementById("gpPathInput")?.value || "",
    musicxml_path: document.getElementById("musicxmlPathInput")?.value || "",
    title: document.getElementById("titleInput")?.value || "",
    artist: document.getElementById("artistInput")?.value || "",
    title_append: document.getElementById("titleAppendInput")?.value ?? "",
  };
  try {
    localStorage.setItem(WIZARD_SESSION_KEY, JSON.stringify(session));
  } catch (error) {
    console.error("Could not save builder session state:", error);
  }
}

function restoreWizardSession() {
  let session;
  try {
    session = JSON.parse(localStorage.getItem(WIZARD_SESSION_KEY) || "null");
  } catch (error) {
    console.error("Could not read builder session state:", error);
    return;
  }
  if (!session || typeof session !== "object") return;
  const params=new URLSearchParams(location.search);
  if((session.workspaceId||"")!==(params.get("song")||"")||(session.draftId||"")!==(params.get("draft")||""))return;
  if (session.hori_overrides) TaikoHoriUI.write(session.hori_overrides);
  if(!session.workspaceId&&Object.hasOwn(session,"midi_routing")){
    studioSourceOptions={...TaikoStudioSource.defaults(),...(session.studio_source_options||{})};
    applyMidiRouting(session.midi_routing);
  }
  for (const [id, value] of Object.entries(session.sliders || {})) {
    const control = document.getElementById(id);
    const numericValue = Number(value);
    if (!control || control.type !== "range" || !Number.isFinite(numericValue)) continue;
    control.value = String(Math.max(Number(control.min), Math.min(Number(control.max), TaikoControlUI.display(id, numericValue))));
    control.dispatchEvent(new Event("input", { bubbles: true }));
  }
  if(!Object.keys(session.sliders||{}).some(id=>/^speed(Easy|Normal|Hard|Oni|Ura)Input$/.test(id)))
    setWizardCourseSpeeds({target_highway_speed:Number(document.getElementById("highwaySpeedInput").value)},Boolean(session.workspaceId));
  for (const [id, value] of Object.entries(session.selects || {})) {
    // Migrate the pre-13H experimental selection once, then retain user's choices.
    if (id.startsWith("studioSource") || id.startsWith("studioTrack") || id === "workspaceSelect" || (id === "alignmentEngineSelect" && !session.alignmentDefaultVersion)) continue;
    const control = document.getElementById(id);
    if (control instanceof HTMLSelectElement && typeof value === "string" && [...control.options].some((o) => o.value === value)) {
      control.value = value;
    }
  }
  for (const [id, checked] of Object.entries(session.checkboxes || {})) {
    if(id==="chkFoldBlasts"||id==="chkMidiTrackRouting")continue;
    const control = document.getElementById(id);
    if (control instanceof HTMLInputElement && control.type === "checkbox" && typeof checked === "boolean") {
      control.checked = checked;
    }
  }
  for (const [id, value] of [
    ["audioPathInput", session.audio_path],
    ["midiPathInput", session.midi_path],
    ["gpPathInput", session.gp_path],
    ["musicxmlPathInput", session.musicxml_path],
    ["titleInput", session.title],
    ["artistInput", session.artist],
  ]) {
    if (typeof value === "string" && value) {
      const el = document.getElementById(id);
      if (el) el.value = value;
    }
  }
  TaikoTomUI.refresh("wizardTomControls");
  TaikoControlUI.syncBig("chkBigNotes","bigNoteInput");
  for (const course of ["Easy", "Normal", "Hard", "Oni", "Ura"]) syncRhythmSourceChecks(`follow${course}Select`);
  if (typeof session.title_append === "string") {
    const tagEl = document.getElementById("titleAppendInput");
    if (tagEl) tagEl.value = session.title_append;
  }
  restoreLastAppendTag();
}

// Sprint 15A: source inventory, intentionally read-only until routing is connected.
let midiInventoryPath = null, midiInventoryToken = 0, midiInventoryTimer = null;
// Sprint 15C: the track routing object is song-specific, never a generic profile.
let midiRoutingDraft=null, midiRoutingEnabled=false, midiInventoryResult=null, midiRoutingNeedsReview=false;
let studioSourceOptions=TaikoStudioSource.defaults();
function readStudioSource(){
  if(studioSourceOptions.engine==="unified"&&document.getElementById("arrangementBuildMode").value==="locked"&&!midiInventoryResult?.alignment_verified)
    throw Error("Scan the staged MIDI with verified captured alignment first.");
  return TaikoStudioSource.compile(readMidiRouting(),midiInventoryResult,studioSourceOptions);
}
function paintStudioSource(){
  const engine=document.getElementById("studioSourceEngine");
  if(!engine)return;
  const opts=studioSourceOptions, unified=opts.engine==="unified";
  const locked=document.getElementById("arrangementBuildMode")?.value==="locked";
  engine.value=opts.engine;
  engine.disabled=false;
  const fidelity=document.getElementById("studioSourceFidelity");
  const lead=document.getElementById("studioSourceLead");
  const primary=document.getElementById("studioSourcePrimary");
  fidelity.value=opts.fidelity;
  primary.value=opts.primary;
  const active=TaikoStudioSource.activeRoles(readMidiRouting(),midiInventoryResult);
  lead.replaceChildren();
  for(const r of ["auto",...active,...(opts.lead!=="auto"&&!active.includes(opts.lead)?[opts.lead]:[])]){
    const option=document.createElement("option");option.value=r;
    option.textContent=r==="auto"?"Auto":midiRoleNames[r]+(active.includes(r)?"":" (unavailable)");
    lead.append(option);
  }
  lead.value=opts.lead;
  fidelity.disabled=lead.disabled=primary.disabled=!unified;
  const vocalPriority=document.getElementById("studioVocalPriority");
  vocalPriority.value=opts.vocalSustainPriority?"on":"off";
  vocalPriority.disabled=!unified;
  const audioFill=document.getElementById("studioAudioFillRolls");audioFill.value=opts.audioFillRolls?"on":"off";audioFill.disabled=!unified;
  paintStudioCourseFocus(active,unified,locked);
  const busy=!midiInventoryResult||!midiRoutingEnabled;
  const pockets=document.getElementById("patternPocketsSelect");
  if(pockets)pockets.disabled=!unified||busy||opts.fidelity!=="develop";
  const streamRate=document.getElementById("streamRateSelect");
  if(streamRate)streamRate.disabled=!unified||busy||opts.fidelity!=="develop";
  if(unified)for(const suffix of ["Development","Phrasing","Sustain"])
    document.getElementById("midiRouting"+suffix).disabled=busy||opts.fidelity!=="develop";
  else for(const suffix of ["Development","Phrasing","Sustain"])
    document.getElementById("midiRouting"+suffix).disabled=!midiInventoryResult;
  const label=document.getElementById("studioDevelopmentLabel");
  label.textContent=unified?"Pattern development":"Instrument bursts";
  label.parentElement.title=unified?"Source-anchored doubles, triples, quads and streams on every authorized family. Development budget and per-course pattern sliders work together.":"Hard, Oni and Ura: source-anchored instrument bursts.";
  const status=document.getElementById("studioSourceEffective");
  let message="Current chart generation and profile behavior are retained.",warning=false;
  if(unified){
    try{
      const {song}=readStudioSource();
      const activeText=active.map(r=>midiRoleNames[r]).join(", ");
      message=activeText+" • "+opts.fidelity+" • "+song.development_strength+"% pattern development";
      if(song.primary_roles.length)message+=" • "+midiRoleNames[song.primary_roles[0]]+(opts.primary==="fallback"?" first; fallback on silence":" only");
      else if(song.lead_roles.length)message+=" • "+midiRoleNames[song.lead_roles[0]]+" preferred";
      if(opts.fidelity!=="develop")message+=" • added patterns and sustain rolls off";
      else if(!song.development_strength)message+=" • pattern additions off until development is above 0%";
      if(song.sustain_rolls)message+=" • sustain rolls (all courses)";
      if(song.audio_fill_rolls)message+=" • audio fill rolls requested (saved CPU evidence required)";
      if(song.vocal_sustain_priority)message+=song.sustain_rolls&&opts.fidelity==="develop"&&opts.primary==="blend"&&song.blend==="simultaneous"&&active.includes("vocals")?" • vocal hold priority enabled":" • vocal hold priority inactive (requires developed simultaneous blend and active vocals + sustains)";
    }catch(e){message=e.message;warning=true;}
  }
  status.textContent=message;status.dataset.warning=String(warning);
  const patternStatus=document.getElementById("studioPatternEffective");
  patternStatus.hidden=!unified;
  patternStatus.textContent=opts.fidelity==="develop"
    ?"Pattern family sliders guide source-anchored additions; development controls the total budget. Fill rolls and roll clearance are available. Phrase and recovery cadence are not active in this mode."
    :opts.fidelity==="revoice"?"Pattern family sliders guide recoloring of existing rhythms only. No added hits or sustain rolls."
    :"Preserve: no optional pattern development or recoloring. Density and physical playability still apply.";
  const setInactive=(el,inactive)=>{
    if(!el)return;
    if(inactive){
      if(!el.disabled){el.dataset.studioInactive="1";el.disabled=true;}
    }else if(el.dataset.studioInactive){
      delete el.dataset.studioInactive;
      el.disabled=locked&&el.id.includes("Ura")&&!lockedTarget?.overrides?.include_ura;
    }
  };
  for(const cap of ["Easy","Normal","Hard","Oni","Ura"]){
    for(const prefix of ["doubles","triples","quads","streams"])
      setInactive(document.getElementById(prefix+cap+"Input"),unified&&opts.fidelity==="preserve");
    for(const id of ["rolls"+cap+"Input","breath"+cap+"Input"])
      setInactive(document.getElementById(id),unified&&opts.fidelity!=="develop");
    setInactive(document.getElementById("recovery"+cap+"Select"),unified);
  }
  setInactive(document.getElementById("SourceBalloonShareInput"),!unified||opts.fidelity!=="develop");
  for(const id of ["tripleStyleSelect","phraseCadenceSelect","tripleRampInput","syncopationInput","snareUpbeatInput","kusudamaInput","chkSelectivePhrase"])
    setInactive(document.getElementById(id),unified);
}
function paintStudioCourseFocus(active,unified,locked){
  const panel=document.getElementById("studioSourceCourses");
  if(!panel)return;
  panel.hidden=!unified;
  const rows=document.getElementById("studioSourceCourseRows");
  rows.replaceChildren();
  if(!unified)return;
  for(const course of TaikoStudioSource.courses){
    const label=document.createElement("label");
    label.className="studio-focus-"+course;
    label.textContent=course.toUpperCase();
    const select=document.createElement("select");
    select.title="Override only the source focus for "+course+". Uses the song's selected MIDI tracks and weights.";
    select.setAttribute("aria-label",course.toUpperCase()+" source focus");
    const chosen=studioSourceOptions.courseFocus?.[course]||"inherit";
    const add=(parent,value,name)=>{
      const opt=document.createElement("option");opt.value=value;opt.textContent=name;parent.append(opt);
    };
    add(select,"inherit","Song default");
    add(select,"all","All selected");
    for(const role of active){
      const group=document.createElement("optgroup");group.label=midiRoleNames[role];
      add(group,role+":only",midiRoleNames[role]+" only");
      add(group,role+":prefer",midiRoleNames[role]+" preferred");
      if(active.length>1)add(group,role+":fallback",midiRoleNames[role]+" first (fallback)");
      select.append(group);
    }
    if(!Array.from(select.options).some(o=>o.value===chosen))add(select,chosen,chosen+" (review)");
    select.value=chosen;
    select.disabled=!active.length||!!studioSourceOptions.unsupported;
    select.addEventListener("change",()=>{
      const focus={...(studioSourceOptions.courseFocus||{})};
      if(select.value==="inherit")delete focus[course];else focus[course]=select.value;
      studioSourceOptions.courseFocus=focus;
      paintStudioSource();saveWizardSession();
    });
    label.append(select);rows.append(label);
  }
}
function setupStudioSource(){
  document.getElementById("studioAudioFillRolls").addEventListener("change",e=>{
    studioSourceOptions.audioFillRolls=e.target.value==="on";paintStudioSource();saveWizardSession();
  });
  document.getElementById("studioVocalPriority").addEventListener("change",e=>{
    studioSourceOptions.vocalSustainPriority=e.target.value==="on";paintStudioSource();saveWizardSession();
  });
  for(const [id,key] of [["studioSourceEngine","engine"],["studioSourceFidelity","fidelity"],["studioSourceLead","lead"],["studioSourcePrimary","primary"]]){
    document.getElementById(id).addEventListener("change",e=>{
      studioSourceOptions[key]=e.target.value;
      if(key==="engine"){
        if(e.target.value==="current"){studioSourceOptions=TaikoStudioSource.defaults();}
        else{
          midiRoutingEnabled=true;
        }
        paintMidiRouting();
      }
      paintStudioSource();saveWizardSession();
    });
  }
}
const midiRoleNames={drums:"Drums",bass:"Bass",guitar:"Guitar",keys:"Keys / synth",vocals:"Vocals",percussion:"Percussion",other:"Other"};
const defaultMidiRoleWeights=()=>Object.fromEntries(Object.keys(midiRoleNames).map(r=>[r,r==="drums"?100:0]));
const midiRoleForTrack=t=>t.role;
function readMidiRouting(){
  return midiRoutingEnabled&&midiRoutingDraft?structuredClone(midiRoutingDraft):null;
}
function applyMidiRouting(value){
  midiRoutingNeedsReview=false;
  midiRoutingEnabled=!!value;
  midiRoutingDraft=value?structuredClone(value):null;
  paintMidiRouting();
}
function midiRoutingGuard(){
  if(midiRoutingNeedsReview){labNotice("MIDI changed. Review the track list, adjust a track or turn off track routing before building.");return false;}
  if(studioSourceOptions.engine==="unified"){
    try{readStudioSource();}catch(e){labNotice(e.message);return false;}
  }
  if(!midiRoutingEnabled)return true;
  if(!midiInventoryResult||!midiRoutingDraft||midiInventoryResult.sha256!==midiRoutingDraft.sha256){
    labNotice("Scan the current MIDI before using track routing.");return false;
  }
  if(midiInventoryResult.midi_type===2){labNotice("Format 2 MIDI has independent timelines and cannot use track routing.");return false;}
  if(!midiInventoryResult.tracks.some(t=>midiRoutingDraft.selected_ids.includes(t.id)&&
     (midiRoutingDraft.role_weights[midiRoleForTrack(t)]??100)>0&&(midiRoutingDraft.track_weights[t.id]??100)>0)){
    labNotice("Select at least one MIDI track with non-zero inclusion.");return false;
  }
  return true;
}
function routingChanged(){
  midiRoutingNeedsReview=false;
  delete studioSourceOptions.savedRoles;
  midiRoutingEnabled=true;
  document.getElementById("chkMidiTrackRouting").checked=true;
  paintMidiRoutingStatus();saveWizardSession();
}
function paintMidiRoutingStatus(){
  const el=document.getElementById("midiRoutingStatus"), toggle=document.getElementById("chkMidiTrackRouting");
  if(!el||!toggle)return;
  paintStudioSource();
  toggle.checked=midiRoutingEnabled;
  const courseRules=document.getElementById("studioCourseSourceRules");
  if(courseRules)courseRules.hidden=midiRoutingEnabled;
  if(!midiInventoryResult){
    el.textContent=midiRoutingEnabled?"Scan required for saved track routing.":"Course source rules active.";return;
  }
  if(midiRoutingNeedsReview){el.textContent="MIDI changed — review tracks and adjust a selection/weight, or turn routing off.";return;}
  if(!midiRoutingEnabled){el.textContent="Course source rules active. Enable individual track routing to use MIDI track weights.";return;}
  const rows=midiInventoryResult.tracks.filter(t=>midiRoutingDraft?.selected_ids.includes(t.id)&&
    (midiRoutingDraft.role_weights[midiRoleForTrack(t)]??100)>0&&(midiRoutingDraft.track_weights[t.id]??100)>0);
  el.textContent=rows.length+" active track(s) · individual track routing active; course focus can refine eligible sources. Weights apply to unique family attacks before density limits.";
}
function paintMidiRouting(){
  const panel=document.getElementById("midiInventoryRows");
  if(!panel)return;
  panel.replaceChildren();
  const roles=document.getElementById("midiRoleWeights");
  roles.replaceChildren();
  const toggle=document.getElementById("chkMidiTrackRouting");
  const blend=document.getElementById("midiRoutingBlend");
  blend.disabled=!midiInventoryResult;blend.value=midiRoutingDraft?.blend_mode||"simultaneous";
  midiDevelopmentControls("midiRouting",midiRoutingDraft,!midiInventoryResult);
  if(!midiInventoryResult){
    document.getElementById("studioTrackCount").textContent="";
    document.getElementById("studioTrackResetRoles").disabled=true;
    toggle.disabled=!midiRoutingEnabled;paintMidiRoutingStatus();return;
  }
  midiInventoryResult=TaikoStudioSource.effectiveInventory(midiInventoryResult,studioSourceOptions);
  const result=midiInventoryResult;
  const assignmentCount=Object.keys(studioSourceOptions.roleOverrides||{}).length;
  document.getElementById("studioTrackResetRoles").disabled=!assignmentCount||
    studioSourceOptions.engine!=="unified";
  toggle.disabled=false;
  if(!midiRoutingDraft||midiRoutingDraft.sha256!==result.sha256){
    if(midiRoutingEnabled&&midiRoutingDraft){
      window.TaikoDiagnostics?.log("editor","MIDI changed; old track selection was cleared. Verify the new track list.",activeWorkspace);
      midiRoutingNeedsReview=true;
    }
    midiRoutingDraft={sha256:result.sha256,selected_ids:result.tracks.map(t=>t.id),role_weights:defaultMidiRoleWeights(),track_weights:{}};
  }
  blend.value=midiRoutingDraft.blend_mode||"simultaneous";
  midiDevelopmentControls("midiRouting",midiRoutingDraft,false);
  const weightControl=(value,title,change)=>{
    const wrap=document.createElement("span");
    wrap.className="studio-midi-weight";
    const input=document.createElement("input");input.type="range";input.min="0";input.max="100";input.step="5";input.value=String(value);input.title=title;
    const label=document.createElement("span");label.className="mono";label.textContent=value+"%";
    input.addEventListener("input",()=>{label.textContent=input.value+"%";change(Number(input.value));routingChanged();});
    input.addEventListener("change",paintMidiRouting);
    wrap.append(input,label);return wrap;
  };
  for(const role of Object.keys(midiRoleNames)){
    if(!result.tracks.some(t=>midiRoleForTrack(t)===role))continue;
    const row=document.createElement("div");row.style.cssText="display:flex;align-items:center;justify-content:space-between;gap:4px";
    const label=document.createElement("label");
    const members=result.tracks.filter(t=>midiRoleForTrack(t)===role);
    const cb=document.createElement("input");cb.type="checkbox";cb.title="Include or exclude every track in this instrument family.";cb.checked=members.every(t=>midiRoutingDraft.selected_ids.includes(t.id));
    cb.indeterminate=!cb.checked&&members.some(t=>midiRoutingDraft.selected_ids.includes(t.id));
    cb.addEventListener("change",()=>{const ids=new Set(midiRoutingDraft.selected_ids);for(const t of members)cb.checked?ids.add(t.id):ids.delete(t.id);midiRoutingDraft.selected_ids=[...ids];routingChanged();paintMidiRouting();});
    label.append(cb,document.createTextNode(" "+midiRoleNames[role]+" ("+members.length+")"));
    row.append(label,weightControl(midiRoutingDraft.role_weights[role]??100,"Family inclusion after duplicate attacks are combined. 0 excludes this family.",v=>midiRoutingDraft.role_weights[role]=v));
    roles.append(row);
  }
  const filters={query:document.getElementById("studioTrackSearch").value,
    family:document.getElementById("studioTrackFamily").value,visibility:document.getElementById("studioTrackVisibility").value};
  const filtered=TaikoStudioSource.inspectTracks(result,midiRoutingDraft,filters);
  const total=TaikoStudioSource.inspectTracks(result,midiRoutingDraft);
  document.getElementById("studioTrackCount").textContent=filtered.length+" of "+total.length+" tracks shown · "+total.filter(t=>t.weight>0).length+" weighted selections"+(midiRoutingEnabled?"":" · routing off")+(assignmentCount?" · "+assignmentCount+" assigned":"");
  for(const {track:t,weight} of filtered){
    const row=document.createElement("div");row.className="studio-track-row";
    const label=document.createElement("label");label.className="studio-track-select";
    const cb=document.createElement("input");cb.type="checkbox";cb.title="Include or exclude this exact MIDI track and channel.";cb.checked=midiRoutingDraft.selected_ids.includes(t.id);
    cb.addEventListener("change",()=>{
      const ids=new Set(midiRoutingDraft.selected_ids);if(cb.checked)ids.add(t.id);else ids.delete(t.id);
      midiRoutingDraft.selected_ids=[...ids];routingChanged();paintMidiRouting();
    });
    const name=document.createElement("span");name.textContent=t.name;
    const detail=document.createElement("small");detail.className="studio-track-detail";
    detail.textContent=midiRoleNames[midiRoleForTrack(t)]+" · Ch "+t.channel+" · "+t.note_count+" attacks"+(t.role!==t.detected_role?" · detected "+midiRoleNames[t.detected_role]:"");
    detail.classList.toggle("studio-role-corrected",t.role!==t.detected_role);
    const text=document.createElement("span");text.className="studio-track-name";text.append(name,detail);
    name.title=t.name+" · Track "+(t.track_index+1)+", channel "+t.channel+" · "+t.note_count+" attacks";
    label.append(cb,text);
    const effective=document.createElement("span");effective.className="studio-track-effective";effective.textContent=weight.toFixed(0)+"%";
    effective.title="Nominal combined track and family inclusion before duplicate merging, thresholds and density.";
    const weightWidget=weightControl(midiRoutingDraft.track_weights[t.id]??100,"Track inclusion is applied before combined family inclusion.",v=>{
      midiRoutingDraft.track_weights[t.id]=v;
      effective.textContent=((midiRoutingDraft.selected_ids.includes(t.id)?v*(midiRoutingDraft.role_weights[t.role]??100)/100:0)).toFixed(0)+"%";
    });
    const assign=document.createElement("select");assign.className="studio-track-role";
    assign.title="Correct this track/channel family for source-guided arrangements only. Auto restores the detected family. Timing and MIDI file stay unchanged.";
    assign.setAttribute("aria-label","Assign instrument family for "+t.name+" channel "+t.channel);
    const auto=document.createElement("option");auto.value="auto";auto.textContent="Auto: "+midiRoleNames[t.detected_role];assign.append(auto);
    for(const role of TaikoStudioSource.roles){const opt=document.createElement("option");opt.value=role;opt.textContent=midiRoleNames[role];assign.append(opt);}
    assign.value=studioSourceOptions.roleOverrides?.[t.id]||"auto";
    assign.disabled=studioSourceOptions.engine!=="unified"||
      (!!assignmentCount&&studioSourceOptions.roleOverrideSha!==result.sha256);
    assign.addEventListener("change",()=>{
      const map={...(studioSourceOptions.roleOverrides||{})};
      if(assign.value==="auto"||assign.value===t.detected_role)delete map[t.id];
      else map[t.id]=assign.value;
      studioSourceOptions.roleOverrides=map;studioSourceOptions.roleOverrideSha=result.sha256;
      delete studioSourceOptions.savedRoles;
      midiInventoryResult=TaikoStudioSource.effectiveInventory(result,studioSourceOptions);
      routingChanged();paintMidiRouting();
    });
    row.append(label,assign,weightWidget,effective);
    panel.append(row);
  }
  paintMidiRoutingStatus();
}
function midiDevelopmentControls(prefix,spec,disabled){TaikoProfiles.midiDevelopmentControls(prefix,spec,disabled);}
function bindMidiDevelopment(prefix,handler){TaikoProfiles.bindMidiDevelopment(prefix,handler);}

function setupMidiRouting(){
  setupStudioSource();
  document.getElementById("studioTrackResetRoles").addEventListener("click",()=>{
    studioSourceOptions.roleOverrides={};studioSourceOptions.roleOverrideSha=null;
    delete studioSourceOptions.savedRoles;
    paintMidiRouting();saveWizardSession();
  });
  document.getElementById("studioTrackSearch").addEventListener("input",paintMidiRouting);
  for(const id of ["studioTrackFamily","studioTrackVisibility"])document.getElementById(id).addEventListener("change",paintMidiRouting);
  document.getElementById("studioTrackClear").addEventListener("click",()=>{
    document.getElementById("studioTrackSearch").value="";
    document.getElementById("studioTrackFamily").value="all";
    document.getElementById("studioTrackVisibility").value="all";
    paintMidiRouting();
  });
  bindMidiDevelopment("midiRouting",(field,value)=>{if(!midiRoutingDraft)return;midiRoutingDraft[field]=value;routingChanged();});
  document.getElementById("midiRoutingBlend").addEventListener("change",e=>{if(!midiRoutingDraft)return;midiRoutingDraft.blend_mode=e.target.value;routingChanged();paintMidiRouting();});
  document.getElementById("midiRoutingPreset").addEventListener("change",e=>{
    const value=e.target.value;e.target.value="";
    if(!value)return;
    let spec;
    try{spec=TaikoProfiles.midiPreset(value,midiInventoryResult);}
    catch(error){labNotice(error.message);return;}
    delete studioSourceOptions.savedRoles;
    if(!spec)studioSourceOptions=TaikoStudioSource.defaults();
    applyMidiRouting(spec);saveWizardSession();
  });
  document.getElementById("chkMidiTrackRouting").addEventListener("change",e=>{
    midiRoutingNeedsReview=false;
    midiRoutingEnabled=e.target.checked;
    if(!midiRoutingEnabled)studioSourceOptions=TaikoStudioSource.defaults();
    paintMidiRouting();saveWizardSession();
  });
  document.getElementById("btnMidiAll").addEventListener("click",()=>{
    if(!midiInventoryResult)return;
    midiRoutingDraft.selected_ids=midiInventoryResult.tracks.map(t=>t.id);routingChanged();paintMidiRouting();
  });
  document.getElementById("btnMidiNone").addEventListener("click",()=>{
    if(!midiInventoryResult)return;
    midiRoutingDraft.selected_ids=[];routingChanged();paintMidiRouting();
  });
  document.getElementById("btnMidiResetWeights").addEventListener("click",()=>{
    if(!midiInventoryResult)return;
    midiRoutingDraft.role_weights=defaultMidiRoleWeights();midiRoutingDraft.track_weights={};midiRoutingDraft.blend_mode="simultaneous";midiRoutingDraft.instrument_development=0;midiRoutingDraft.instrument_phrasing=0;midiRoutingDraft.handoff_support=0;midiRoutingDraft.sustain_rolls=0;routingChanged();paintMidiRouting();
  });
}

function refreshMidiInventory(force=false) {
  const locked=document.getElementById("arrangementBuildMode").value==="locked"&&!!lockedTarget;
  const path = document.getElementById("midiPathInput").value.trim();
  const key=locked?"staged:"+lockedTarget.song:"external:"+path;
  if (!force && midiInventoryPath === key) return;
  midiInventoryPath = key;
  const token = ++midiInventoryToken;
  clearTimeout(midiInventoryTimer);
  const status = document.getElementById("midiInventoryStatus");
  const rows = document.getElementById("midiInventoryRows");
  const button = document.getElementById("btnScanMidiTracks");
  midiInventoryResult=null;paintMidiRouting();
  rows.replaceChildren();
  button.disabled = !locked&&!path;
  if (!locked&&!path) {
    status.textContent = "Select a MIDI to inspect instrument tracks.";
    return;
  }
  status.textContent = "Scanning MIDI…";
  midiInventoryTimer = setTimeout(async () => {
    try {
      const response = locked?await fetch("/api/songs/"+encodeURIComponent(lockedTarget.song)+"/staged-midi-inventory"):await fetch("/api/wizard/midi-tracks", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({path})
      });
      const result = await sourceFindJson(response);
      if (token !== midiInventoryToken || midiInventoryPath !== key) return;
      midiInventoryResult=result;
      status.textContent=(locked?"Staged workspace MIDI · ":"")+result.tracks.length+" playable track/channel entries · "+result.note_count+" attacks."+
        (result.warnings.length?" "+result.warnings.join(" "):"");
      paintMidiRouting();
      window.TaikoDiagnostics?.log("pipeline","[MIDI Scan] " + result.tracks.map(t =>
        t.id + " " + t.name + " [" + t.role + "]=" + t.note_count).join("; "),activeWorkspace);
    } catch (error) {
      if (token !== midiInventoryToken || midiInventoryPath !== key) return;
      status.textContent = "MIDI scan failed: " + error.message;
      window.TaikoDiagnostics?.log("error",status.textContent,activeWorkspace);
    }
  }, force ? 0 : 300);
}

function restoreLastAppendTag(){
  try{
    const saved=JSON.parse(localStorage.getItem("taikolab-studio-append-tag")||"null");
    if(saved){
      document.getElementById("chkAppendVersion").checked=!!saved.enabled;
      document.getElementById("titleAppendInput").value=saved.tag||"";
    }
  }catch(_e){}
}

function updatePreview() {
  refreshMidiInventory();
  const title = document.getElementById("titleInput")?.value.trim() || "";
  const artist = document.getElementById("artistInput")?.value.trim() || "";
  const appendOn = document.getElementById("chkAppendVersion")?.checked;
  const tag = document.getElementById("titleAppendInput")?.value.trim() || "";
  const preview = document.getElementById("outputPreview");
  if (!preview) return;

  if (!title || !artist) {
    preview.textContent = "Folder & TJA will use artist-title-auto; In-game title will match song title.";
    return;
  }
  const suffix = (appendOn && tag) ? ` ${tag}` : "";
  preview.textContent = `TJA ID: ${artist.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${title.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-auto  |  Title: ${title}${suffix}`;
}

function chooseExistingChartAction(conflict) {
  const modal = document.getElementById("existingChartModal");
  if (!modal) return Promise.resolve(null);
  document.getElementById("existingChartMessage").textContent =
    `An output for "${conflict.song_id}" already exists. New version keeps the existing chart and grid. Archive & Replace archives the old chart and overwrites the live grid with newly aligned timing.`;
  document.getElementById("existingChartVersion").textContent = conflict.next_version_id;
  modal.classList.remove("hidden");

  return new Promise((resolve) => {
    const buttons = [
      [document.getElementById("btnKeepExistingVersion"), "new_version"],
      [document.getElementById("btnArchiveAndReplace"), "replace"],
      [document.getElementById("btnCancelExistingBuild"), null],
    ];
    const finish = (action) => {
      modal.classList.add("hidden");
      buttons.forEach(([button]) => button.removeEventListener("click", buttonHandlers.get(button)));
      modal.removeEventListener("click", onBackdropClick);
      document.removeEventListener("keydown", onEscape);
      resolve(action);
    };
    const buttonHandlers = new Map(
      buttons.map(([button, action]) => [button, () => finish(action)]),
    );
    const onBackdropClick = (event) => {
      if (event.target === modal) finish(null);
    };
    const onEscape = (event) => {
      if (event.key === "Escape") finish(null);
    };
    buttonHandlers.forEach((handler, button) => button.addEventListener("click", handler));
    modal.addEventListener("click", onBackdropClick);
    document.addEventListener("keydown", onEscape);
  });
}

async function startBuild() {
  if (wizardState.building||workspaceLoading) return;
  if(!midiRoutingGuard())return;
  if (document.getElementById("songsDirInput").value.trim() !== savedExportPath || !savedExportPath) {
    if (!(await persistSongsDirectory())) return;
  }
  if(document.getElementById("arrangementBuildMode").value==="locked")return stageLockedArrangement();
  const audio = document.getElementById("audioPathInput").value.trim();
  const title = document.getElementById("titleInput").value.trim();
  const artist = document.getElementById("artistInput").value.trim();
  const songsDir = document.getElementById("songsDirInput").value.trim();

  if (!audio) { labNotice("Please select an audio file first."); return; }
  if (document.getElementById("musicxmlPathInput").value.trim() && !document.getElementById("midiPathInput").value.trim()) {
    labNotice("MusicXML requires a matching MIDI file. Select MIDI or clear MusicXML."); return;
  }
  if (!title || !artist) { labNotice("Please enter both title and artist."); return; }
  if (!songsDir) {
    const exportSettings = document.getElementById("exportSettingsDrawer");
    if (exportSettings) exportSettings.open = true;
    labNotice("Please choose your OpenTaiko / YataiDON Songs folder.");
    return;
  }

  if(activeWorkspace&&!(await labConfirm("Full realignment — new grid","This build calculates new barlines instead of retaining your edited grid. "+(lockedTarget?.overrides?.alignment_anchors?.length?"Saved alignment anchors will NOT be used by this full build. Use Keep Grid to preserve them. ":"")+"Choose a separate version to keep the original. Continue?","Continue to full build")))return;
  const omitted=Object.keys(sourceFields).filter(kind=>kind!=="audio"&&workspaceSources[kind]?.expected&&!sourceInput(kind).value.trim());
  if(omitted.length&&!(await labConfirm("Previously used sources omitted",omitted.join(", ")+" will be omitted from this full build. This may change alignment or source recognition.","Build without them")))return;
  if(lockedTarget?.overrides?.source_arrangement&&studioSourceOptions.engine==="current"&&
     !(await labConfirm("Use current engine?","This new build will not use the saved source-guided arrangement or its source scopes. Keep the existing chart as a separate revision to preserve them.","Continue with current engine")))return;
  if(!midiRoutingGuard())return;
  let sourceArrangement;
  try{sourceArrangement=readStudioSource();}catch(e){return labNotice(e.message);}
  const chartControls=collectChartControls();
  delete chartControls.studio_source_options;
  const drawer = document.getElementById("monitorDrawer");
  if (drawer && !globalThis.TaikoDiagnosticsDrawer?.hasPreference()) drawer.open = true;
  wizardState.building = true;
  const buildBtn = document.getElementById("btnBuildAndLaunch");
  buildBtn.disabled = true;
  document.getElementById("arrangementBuildMode").disabled=true;
  buildBtn.innerHTML = "<span>BUILDING CHART...</span>";

  const spinner = document.getElementById("buildSpinner");
  spinner.textContent = "Building...";
  spinner.style.borderColor = "var(--don)";
  setBuildLog(`[TaikoLab] Starting pipeline build for: ${artist} - ${title}...\n`);

  const payload = {
    source_workspace_id: activeWorkspace || null,
    audio_path: audio,
    midi_path: document.getElementById("midiPathInput").value.trim() || null,
    gp_path: document.getElementById("gpPathInput").value.trim() || null,
    musicxml_path: document.getElementById("musicxmlPathInput").value.trim() || null,
    title,
    artist,
    songs_dir: songsDir,
    alignment_engine: document.getElementById("alignmentEngineSelect")?.value || "automatic",
    reuse_alignment_cache: document.getElementById("chkReuseAlignmentCache")?.checked ?? true,
    append_version: document.getElementById("chkAppendVersion").checked,
    version_tag: document.getElementById("titleAppendInput").value.trim(),
    chart_controls: chartControls,
    source_arrangement: sourceArrangement,
    background: true,
  };

  try {
    const submitBuild = () => fetch("/api/wizard/build", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    let res = await submitBuild();
    if (res.status === 409) {
      const conflictResponse = await res.json();
      const conflict = conflictResponse.detail;
      if (conflict?.type === "existing_chart") {
        spinner.textContent = "Choose Existing Chart Action";
        const action = await chooseExistingChartAction(conflict);
        if (!action) {
          appendBuildLog("[BUILD CANCELLED] Existing workspace and TJA were left unchanged.");
          buildBtn.disabled = false;
    document.getElementById("arrangementBuildMode").disabled=false;
          buildBtn.innerHTML = "<span>&gt;&gt;&gt; BUILD &amp; EXPORT CHART &lt;&lt;&lt;</span>";
          spinner.textContent = "Cancelled";
          spinner.style.borderColor = "var(--muted)";
          wizardState.building = false;
          return;
        }
        payload.existing_action = action;
        if (action === "new_version") {
          appendBuildLog(`[TaikoLab] Keeping the existing chart and building ${conflict.next_version_id}...`);
        } else {
          appendBuildLog("[TaikoLab] Archiving existing workspace and simulator output before replacement...");
        }
        spinner.textContent = "Building...";
        res = await submitBuild();
      } else {
        appendBuildLog(`[BUILD FAILED] ${conflict?.message || conflict || "Build error"}`);
        buildBtn.disabled = false;
    document.getElementById("arrangementBuildMode").disabled=false;
        buildBtn.innerHTML = "<span>&gt;&gt;&gt; BUILD &amp; EXPORT CHART &lt;&lt;&lt;</span>";
        spinner.textContent = "Failed";
        spinner.style.borderColor = "#ff8e96";
        wizardState.building = false;
        return;
      }
    }
    if (!res.ok) {
      const err = await res.json();
      const detail = typeof err.detail === "string" ? err.detail : err.detail?.message || JSON.stringify(err.detail);
      appendBuildLog(`[BUILD FAILED] ${detail || "Build error"}`);
      buildBtn.disabled = false;
    document.getElementById("arrangementBuildMode").disabled=false;
      buildBtn.innerHTML = "<span>&gt;&gt;&gt; BUILD &amp; EXPORT CHART &lt;&lt;&lt;</span>";
      spinner.textContent = "Failed";
      spinner.style.borderColor = "#ff8e96";
      wizardState.building = false;
      return;
    }
    let data;
    if (res.status === 202) {
      const accepted = await res.json();
      if (!accepted.job_id) throw new Error("The build service did not return a job ID.");
      const job = await monitorBackgroundBuild(accepted.job_id, spinner);
      if (job.status === "failed" || job.status === "cancelled") {
        buildBtn.disabled = false;
    document.getElementById("arrangementBuildMode").disabled=false;
        buildBtn.innerHTML = "<span>&gt;&gt;&gt; BUILD &amp; EXPORT CHART &lt;&lt;&lt;</span>";
        spinner.textContent = job.status === "cancelled" ? (job.error ? "Cancelled — review cleanup warnings" : "Cancelled") : "Failed";
        spinner.style.borderColor = "#ff8e96";
        wizardState.building = false;
        return;
      }
      data = job.result;
    } else {
      data = await res.json();
    }
    activeDraft = "";
    rememberWorkspace(data.song_id);
    acceptedStudioControls=null;
    fullStudioValues=null;lockedStudioValues=null;
    projectMetadataKey = JSON.stringify([
      payload.append_version && payload.version_tag ? `${payload.title} ${payload.version_tag}`.trim() : payload.title,
      payload.artist, payload.append_version ? payload.version_tag : "",
    ]);
    // A replacement can move staged sources to an archive. Reload source paths on return.
    if (payload.existing_action === "replace") projectMetadataKey = "";
    saveWizardSession();
    appendBuildLog(`[BUILD SUCCESS] Chart ${data.song_id} created!`);
    appendBuildLog("Opening Customization Console...");
    spinner.textContent = "Complete!";
    spinner.style.borderColor = "var(--accent)";
    setTimeout(() => {
      window.location.href = `/console?song=${encodeURIComponent(data.song_id)}`;
    }, 900);
  } catch (err) {
    appendBuildLog(`[BUILD MONITOR ERROR] ${err.message}`);
    buildBtn.disabled = false;
    document.getElementById("arrangementBuildMode").disabled=false;
    buildBtn.innerHTML = "<span>&gt;&gt;&gt; BUILD &amp; EXPORT CHART &lt;&lt;&lt;</span>";
    spinner.textContent = "Error";
    wizardState.building = false;
  }
}

function setBuildLog(value){appendBuildLog(value);}
function restoreBuildLog(){window.TaikoDiagnostics?.render();}
function appendBuildLog(message){
  const d=window.TaikoDiagnostics;
  d?.log(d.classify(message,"pipeline"),message,activeWorkspace);
}

async function monitorBackgroundBuild(jobId, spinner) {
  const started = Date.now();
  const cancel = document.getElementById("btnCancelRunningBuild");
  let offset = 0, active = true, pending = false, status = "running";
  const paint = () => {
    cancel.classList.toggle("hidden", !active || status === "finalizing");
    cancel.disabled = pending || status !== "running";
    cancel.textContent = status === "cancelling" ? "CANCELLING…" : "CANCEL BUILD";
  };
  const requestCancel = async () => {
    if (!active || pending || status !== "running") return;
    pending = true; paint();
    try {
      if (!(await labConfirm("Cancel current build?", "This stops the pipeline and removes the unfinished workspace and simulator output. If replacing an existing chart, its archived version will be restored. Original source files are not deleted.", "Cancel build"))) return;
      if (!active || status !== "running") return;
      const response = await fetch(`/api/wizard/build-cancel/${encodeURIComponent(jobId)}`, {method:"POST"});
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not cancel build");
      status = data.status;
    } catch (err) {appendBuildLog(`[BUILD CANCEL] ${err.message}`);}
    finally {pending=false; paint();}
  };
  cancel.addEventListener("click",requestCancel); paint();
  try {
    while (true) {
      const response = await fetch(`/api/wizard/build-status/${encodeURIComponent(jobId)}?offset=${offset}`);
      if (!response.ok) throw new Error(`Could not read build progress (HTTP ${response.status}).`);
      const job = await response.json();
      for (const line of job.logs || []) appendBuildLog(line);
      offset = job.next_offset; status = job.status; paint();
      spinner.textContent = status === "running" ? `Building... (${Math.floor((Date.now()-started)/1000)}s, ${offset} log lines)` : status;
      if (["complete","failed","cancelled"].includes(status)) return job;
      await new Promise(resolve => setTimeout(resolve,350));
    }
  } finally {active=false;paint();cancel.removeEventListener("click",requestCancel);}
}

initWizard();
bindRhythmSourceChecks();
