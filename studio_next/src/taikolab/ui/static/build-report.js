/* Reports read the accepted chart; never call a build or rebuild endpoint. */
(() => {
  const trigger = document.getElementById("btnBuildReport");
  if (!trigger) return;
  const dialog = document.createElement("dialog");
  dialog.style.cssText = "width:min(1100px,94vw);max-height:88vh;overflow:auto;background:var(--panel,#101010);color:inherit;border:1px solid currentColor;padding:16px;border-radius:0";
  const heading = document.createElement("div");
  heading.style.cssText = "display:flex;align-items:center;gap:12px;position:sticky;top:0;background:var(--panel,#101010);padding:6px 0";
  const title = document.createElement("strong");
  title.textContent = "Build Report";
  const close = document.createElement("button");
  close.textContent = "Close report";
  close.style.marginLeft = "auto";
  close.onclick = () => dialog.close();
  heading.append(title, close);
  const song = document.createElement("select");
  song.setAttribute("aria-label", "Workspace chart");
  const course = document.createElement("select");
  course.setAttribute("aria-label", "Difficulty");
  const filter = document.createElement("select");
  filter.setAttribute("aria-label", "Filter bars");
  for (const [value,label] of [["all","All bars"],["native_burst","Native bursts"],["classic_fallback","Classic fallback"],["native_plain","Native plain"],["recovery","Recovery"],["unchanged","Unchanged"]]) filter.add(new Option(label,value));
  const body = document.createElement("div");
  const toolbar = document.createElement("div");
  toolbar.style.cssText = "display:flex;gap:8px;flex-wrap:wrap;margin:8px 0";
  toolbar.append(song,course,filter);
  dialog.append(heading,toolbar,body);
  document.body.append(dialog);
  let chart = null, request = 0;
  const line = (str) => { const p=document.createElement("p"); p.textContent=str; body.append(p); };
  function render() {
    body.replaceChildren();
    const c=chart?.courses?.find(c=>c.difficulty===course.value);
    const report=c?.build_report;
    if (!report) { line("No saved arrangement report for this course. Explicitly rebuild it to generate one."); return; }
    line("Last arrangement: "+new Date(report.built_at).toLocaleString()+" · "+report.version+". Pattern-stage decisions; later manual editing can change the chart.");
    line(Object.entries(report.engines||{}).map(([k,v])=>k.replaceAll("_"," ")+": "+v).join(" · "));
    const audio=report.midi_routing?.audio_fill_rolls;
    if(audio?.status==="no_saved_audio_evidence")line("Audio fill rolls requested: no saved CPU evidence. Run a fresh alignment once; cached charts remain MIDI-only.");
    else if(audio?.status==="active")line("Audio-detected fill rolls: "+audio.created+" / "+audio.eligible+" eligible; "+audio.evidence_hits+" detected hits.");
    const g=report.groove||{};
    if(g.status) line("Groove recognition: "+g.status+" · recognized "+(g.recognized_bars||0)+" · eligible "+(g.eligible_bars||0)+" · native changed "+(g.changed||0)+" · Classic fallback changed "+(g.fallback_changed||0));
    if(g.doublepace_blocks?.recognized_logical_bars) line("Double-time feel: "+g.doublepace_blocks.recognized_logical_bars+" logical bars · "+g.doublepace_blocks.committed_calls+" calls · "+g.doublepace_blocks.changed_source_bars+" source bars changed · "+Object.entries(g.doublepace_blocks.patterns||{}).map(([k,v])=>k+": "+v).join(" · "));
    if(g.groove_blocks) line("Multi-measure calls: "+g.groove_blocks.committed_calls+" / "+g.groove_blocks.scheduled_calls+" · call bars "+g.groove_blocks.call_bars.length+" · original response bars "+g.groove_blocks.response_bars.length+" · rejected "+g.groove_blocks.rejected_bars.length+" · "+Object.entries(g.groove_blocks.patterns||{}).map(([k,v])=>k+": "+v).join(" · "));
    if(g.fast_compound) line("Fast compound phrases: "+g.fast_compound.selected+" selected / "+g.fast_compound.eligible+" eligible · "+Object.entries(g.fast_compound.patterns||{}).map(([k,v])=>k+": "+v).join(" · ")+" · no safe candidate: "+g.fast_compound.no_safe_candidate);
    if(g.recognition?.feature_rejections) line("Recognition rejections: "+Object.entries(g.recognition.feature_rejections).map(([k,v])=>k+": "+v).join(" · "));
    for(const [label,motif] of [["Classic",report.section_motifs],["Classic fallback",g.section_motifs]]) {
      if(!motif?.status) continue;
      line(label+" section motifs: "+motif.status+" · "+(motif.repeated_sections||0)+" returning sections · "+(motif.compatible_phases||0)+" compatible bars · "+((motif.shifted_selections||0)+(motif.shifted_phrases||0))+" placements moved · "+(motif.reused_choices||0)+" choices reused · "+(motif.exact_motifs||0)+" exact / "+(motif.rhythm_motifs||0)+" rhythmic matches");
      if(motif.phase_rejections && Object.keys(motif.phase_rejections).length) line("Section phase rejections: "+Object.entries(motif.phase_rejections).map(([k,v])=>k+": "+v).join(" · "));
      if(motif.rolling_triples) line("Rolling middle triples: "+motif.rolling_triples.changed+" · "+Object.entries(motif.rolling_triples.rejections||{}).map(([k,v])=>k+": "+v).join(" · "));
      if(motif.labels && Object.keys(motif.labels).length) line("GP labels: "+Object.entries(motif.labels).map(([k,v])=>k+" → "+(v||"unclassified")).join(" · "));
    }
    if(report.pace?.pairs) line("Logical half-pace pairs: "+report.pace.pairs+" · changed "+report.pace.changed);
    const table=document.createElement("table");
    table.style.cssText="width:100%;border-collapse:collapse;font-size:.9em";
    function row(values, head=false) {
      const tr=document.createElement("tr");
      for(const v of values) {const td=document.createElement(head?"th":"td"); td.textContent=v??"—"; td.style.cssText="padding:5px;border-bottom:1px solid #7775;text-align:left";tr.append(td);}
      table.append(tr);
    }
    row(["Bar","Time (s)","BPM","Style / engine","Family","Native / fallback decision","Added / removed / color","Final hits","Last build anchors"],true);
    for(const b of report.bars||[]) {
      if(filter.value!=="all" && filter.value!==b.engine)continue;
      row([b.bar,b.start_sec,b.bpm,b.style+" / "+b.engine,b.family||b.section,
        [b.protected?"protected":null,b.native_result,b.fallback_result,b.pattern_target?"target "+b.pattern_target:null,b.motif_match?("motif "+b.motif_match+" from bar "+b.motif_reference_bar):b.motif_compatible_reference?("compatible bar "+b.motif_compatible_reference):null,b.rolling_triple?"rolling triple":null,b.fast_compound?"fast "+b.fast_compound:null,b.block_role?"block "+b.block_role:null,b.final_changed?"later edit":null].filter(Boolean).join(" · "),
        "+"+b.added+" / −"+b.removed+" / "+b.recolored,b.final_hits,(c.source_bar_trace?.[b.bar-1]||[]).join(" + ")]);
    }
    body.append(table);
  }
  function setChart(value) {
    chart=value; course.replaceChildren();
    for(const c of chart?.courses||[]) course.add(new Option(c.difficulty.toUpperCase(),c.difficulty));
    if([...course.options].some(o=>o.value==="oni"))course.value="oni";
    render();
  }
  async function loadSong(id) {
    const token=++request;
    try {
      const res=await fetch("/api/songs/"+encodeURIComponent(id));
      if(!res.ok)throw Error("Published chart unavailable ("+res.status+")");
      const data=await res.json(); if(token===request)setChart(data.chart);
    } catch(e){if(token===request){body.replaceChildren();line(e.message);}}
  }
  song.onchange=()=>{if(song.value)loadSong(song.value);else{++request;setChart(null);}};
  course.onchange=filter.onchange=render;
  trigger.onclick=async()=>{
    if (!dialog.open) dialog.showModal();
    if(typeof state!=="undefined" && state?.data?.chart) {
      song.hidden=true; setChart(state.data.chart);
      const active=document.getElementById("diffSelect")?.value;
      if(active && [...course.options].some(o=>o.value===active)) {course.value=active;render();}
      return;
    }
    song.hidden=false;
    body.replaceChildren();line("Choose a published workspace chart.");
    try {
      const res=await fetch("/api/songs?labels=true");
      if(!res.ok)throw Error("Could not list charts.");
      const data=await res.json();
      song.replaceChildren(new Option("Choose workspace…",""));
      for(const s of data.songs||[]) song.add(new Option((s.label||s.song_id)+" ["+s.song_id+"]",s.song_id));
      const id=new URLSearchParams(location.search).get("song");
      if(id&&[...song.options].some(o=>o.value===id)){song.value=id;await loadSong(id);}
    }catch(e){line(e.message);}
  };
})();
