/* Shared profile UI and section projection. No generation or persistence here. */
(function(root) {
  "use strict";
  const prefix = "__builtin__:";
  const isBuiltin = name => name.startsWith(prefix);
  const title = name => isBuiltin(name) ? name.slice(prefix.length) : name;
  const resolve = (key, builtins, saved) => isBuiltin(key) ? builtins[title(key)] : saved[key];
  function populate(select, builtins, saved, info, placeholder = "-- Choose Profile --", includeStudio = false) {
    const prev = select.value;
    select.replaceChildren(new Option(placeholder, ""));
    for (const [label, names, builtin] of [
      ["MIDI-informed arrangements", includeStudio?Object.keys(builtins).filter(n=>info[n]?.studio_source_recipe):[], true],
      ["Production profiles", Object.keys(builtins).filter(n => info[n] && !info[n].studio_source_recipe && !n.startsWith("Rhythm Test - ") && !n.startsWith("MIDI Test - ")), true],
      ["MIDI test profiles", Object.keys(builtins).filter(n => n.startsWith("MIDI Test - ")), true],
      ["Rhythm test profiles", Object.keys(builtins).filter(n => n.startsWith("Rhythm Test - ")), true],
      ["My saved profiles", Object.keys(saved).filter(n=>includeStudio||!saved[n]?.studio_source_recipe).sort(), false],
    ]) {
      const visible=names.filter(n=>!builtin||!info[n]?.archived);
      if (!visible.length) continue;
      const group = document.createElement("optgroup");
      group.label = label;
      for (const name of visible) {
        const option = new Option(name, builtin ? prefix + name : name);
        option.title = info[name]?.description || "";
        group.append(option);
      }
      select.append(group);
    }
    if ([...select.options].some(o => o.value === prev)) select.value = prev;
  }
  function detail(host, key, info, profile, diff = "oni") {
    host.replaceChildren();
    if (!profile) return;
    const meta = isBuiltin(key) ? info[title(key)] : null;
    const desc = document.createElement("div");
    desc.textContent = meta?.description || "Saved slider settings. Load or stage to inspect the values.";
    host.append(desc);
    const studio=studioRecipe(key,info,profile);
    if(studio){
      const row=document.createElement("div");row.className="profile-stats";
      row.textContent="MIDI-informed · "+studio.fidelity+" · "+studio.lead+" / "+studio.primary+(studio.vocalSustainPriority?" · vocal hold priority":"")+Object.entries(studio.courseFocus||{}).map(([c,v])=>" · "+c.toUpperCase()+": "+v).join("");
      host.append(row);
    }
    const recipe=profileRecipe(key,info,profile);
    if(recipe!==undefined){
      const route=document.createElement("div");
      route.className="profile-stats";
      route.textContent=recipe?Object.entries(recipe.role_weights).filter(([r,v])=>v>0).map(([r,v])=>r+" "+v+"%").join(" · ")+" · "+(recipe.blend_mode||"simultaneous").replaceAll("_"," ")+" · Bursts "+(recipe.instrument_development||0)+"% · Phrase "+(recipe.instrument_phrasing||0)+"% · Support "+(recipe.handoff_support||0)+"% · Sustain "+(recipe.sustain_rolls||0)+"%":"Legacy MIDI routing (off)";
      host.append(route);
    }
    const by = k => courseValue(profile[k], diff);
    const pct = v => v == null ? "inherit" : Math.round(v * 100) + "%";
    const rule = by("difficulty_overrides") || {};
    const stats = document.createElement("div");
    stats.className = "profile-stats";
    stats.textContent = diff.toUpperCase() + " · " + (studio?(studio.courseFocus?.[diff]||"song default"):(rule.follow_mode || "course").replaceAll("_", " ")) +
      " · " + (studio?"source-guided":(rule.source_policy || "legacy")) + " · Density " + pct(rule.density_scale) +
      " · Dbl " + pct(by("groove_double_density_by_course")) + " / Trp " + pct(by("groove_triple_density_by_course")) +
      " / Quad " + pct(by("groove_quad_density_by_course")) +
      " · " + (profile.groove_phrase_cadence || "inherit").replaceAll("_", " ") +
      " · Rolls "+pct(by("fill_roll_density_by_course"))+" · Recovery "+pct(by("breathing_room_by_course"))+" ("+(by("recovery_cadence_by_course")||"adaptive")+")";
    if(studio)stats.textContent=diff.toUpperCase()+" · "+(studio.courseFocus?.[diff]||"song default")+
      " · Density "+pct(rule.density_scale)+" · Dbl "+pct(by("groove_double_density_by_course"))+
      " / Trp "+pct(by("groove_triple_density_by_course"))+" / Quad "+pct(by("groove_quad_density_by_course"))+
      " / Streams "+pct(by("groove_stream_density_by_course"));
    host.append(stats);
    if (meta?.motifs?.length) {
      const strip = document.createElement("div");
      strip.className = "profile-motif-row";
      strip.title = "Illustrative pattern targets; eligibility depends on source, BPM and difficulty.";
      const caption = document.createElement("span");
      caption.textContent = "Pattern examples";
      strip.append(caption);
      for (const motif of meta.motifs) {
        const sample = document.createElement("span");
        sample.className = "profile-motif";
        sample.setAttribute("aria-label", motif);
        sample.title = motif;
        for (const char of motif) {
          const dot = document.createElement("i");
          dot.className = char === "D" ? "profile-don" : char === "K" ? "profile-ka" : "profile-rest";
          sample.append(dot);
        }
        strip.append(sample);
      }
      host.append(strip);
    }
  }
  const courseValue = (map, diff) => map?.[diff] ?? (diff === "ura" ? map?.oni : undefined);
  // Section rules do not have a hi-hat/stream/ramp/variation field. Never pretend
  // to set them or modify global values, time geometry, scroll or effect flags.
  function sectionPatch(profile, diff) {
    const result = {};
    const copy = (key, value) => { if (value != null) result[key] = value; };
    const course = courseValue(profile.difficulty_overrides, diff) || {};
    for (const k of ["follow_mode", "source_policy", "density_scale"]) copy(k, course[k]);
    if (course.source_policy === "automatic" || course.follow_mode === "auto") {
      result.follow_mode = "auto";
      result.source_policy = null; // Section policy supports inherit/strict/preferred only.
    } else if (course.follow_mode && !course.source_policy) {
      result.source_policy = "strict";
    }
    for (const [local, global] of Object.entries({
      groove_triple_density:"groove_triple_density_by_course",
      groove_double_density:"groove_double_density_by_course",
      groove_quad_density:"groove_quad_density_by_course",
      groove_stream_density:"groove_stream_density_by_course",
      groove_triple_complexity:"groove_triple_complexity_by_course",
      fill_roll_density:"fill_roll_density_by_course",
      breathing_room:"breathing_room_by_course", recovery_cadence:"recovery_cadence_by_course",
    })) copy(local, courseValue(profile[global], diff));
    for (const k of ["rhythm_pulse_multiplier","rhythm_speed_mode","burst_speed_ceiling","source_balloon_share","pattern_pockets_per_bar","stream_rate_limit","groove_triple_style","groove_phrase_cadence","groove_triple_max_bpm",
      "groove_triple_max_hits","groove_syncopation_variety","snare_upbeat_triple_chance",
      "groove_don_kat_balance","kusudama_density","enable_big_notes","fold_blasts_to_rolls",
      "big_note_threshold","cymbal_sensitivity","ride_cymbal_mode","vocal_min_strength",
      "guitar_min_strength","quiet_guitar_behavior","quiet_guitar_rms_threshold",
      "tom_mode","tom_ka_bias","tom_alternate"]) copy(k, profile[k]);
    copy("blend_style", course.blend_style ?? profile.default_blend_style);
    copy("phrasing_lead", course.phrasing_lead ?? profile.default_phrasing_lead);
    return result;
  }
  function mergeCourseRules(existing, incoming, starter) {
    const result = structuredClone(existing || {});
    for (const [diff, rule] of Object.entries(incoming || {})) {
      const prior = result[diff] || {};
      result[diff] = {...prior};
      // Only arrangement keys; never transplant star ratings from another song.
      for (const key of ["follow_mode","source_policy","density_scale","phrase_variation","blend_style","phrasing_lead"]) {
        if (Object.hasOwn(rule, key)) result[diff][key] = rule[key];
        else if (starter && ["blend_style","phrasing_lead"].includes(key)) delete result[diff][key];
      }
    }
    return result;
  }
  // Profile recipes deliberately contain no MIDI digest or concrete track IDs.
  const roles=["drums","bass","guitar","keys","vocals","percussion","other"];
  const sliders=[["Development","instrument_development"],["Phrasing","instrument_phrasing"],["Support","handoff_support"],["Sustain","sustain_rolls"]];
  const studioRecipe=(key,info,profile)=>(isBuiltin(key)?info[title(key)]:profile)?.studio_source_recipe||null;
  const profileRecipe=(key,info,profile)=>{
    const holder=isBuiltin(key)?info[title(key)]:profile;
    return holder&&Object.hasOwn(holder,"midi_routing_recipe")?holder.midi_routing_recipe:undefined;
  };
  function activeTracks(spec,inventory){
    if(!spec||!inventory||spec.sha256!==inventory.sha256)return [];
    return inventory.tracks.filter(t=>spec.selected_ids.includes(t.id)&&
      (spec.role_weights?.[t.role]??100)>0&&(spec.track_weights?.[t.id]??100)>0);
  }
  function recipeForRoute(spec,inventory){
    if(spec==null)return {recipe:null,broadened:false};
    if(!inventory||!Array.isArray(inventory.tracks)||spec.sha256!==inventory.sha256||inventory.midi_type===2)
      throw Error("Scan and verify the current MIDI before saving a routing profile.");
    if(!spec.selected_ids.every(id=>inventory.tracks.some(t=>t.id===id)))
      throw Error("Track selection belongs to another MIDI. Review the track list.");
    const active=activeTracks(spec,inventory);
    if(!active.length)throw Error("Select at least one verified MIDI track with non-zero inclusion.");
    const enabled=new Set(active.map(t=>t.role)),available=new Set(inventory.tracks.map(t=>t.role));
    // Preserve intended positive weights for families absent in this song.
    // Present but explicitly excluded families must not become active.
    const role_weights=Object.fromEntries(roles.map(r=>[r,enabled.has(r)?
      (spec.role_weights?.[r]??100):(!available.has(r)?(spec.role_weights?.[r]??0):0)]));
    const recipe={role_weights,blend_mode:spec.blend_mode||"simultaneous",required_roles:[],min_families:1};
    for(const [,field] of sliders)recipe[field]=spec[field]??0;
    const broadened=inventory.tracks.some(t=>enabled.has(t.role)&&
      (!spec.selected_ids.includes(t.id)||(spec.track_weights?.[t.id]??100)!==100));
    return {recipe,broadened};
  }
  // Translate a portable experiment to a sparse, fingerprint-bound local rule.
  function sectionStudioAdjustment(recipe,studio,song,diff,inventory){
    if(!song?.authorization?.midi||inventory?.sha256!==song.authorization.midi.sha256)
      throw Error("Scan the current MIDI before loading a source-guided section profile.");
    const roles=song.authorization.roles,ids=song.authorization.midi.track_ids;
    const available=roles.filter(r=>inventory.tracks.some(t=>ids.includes(t.id)&&t.role===r));
    const desired=available.filter(r=>(recipe.role_weights[r]||0)>0);
    if(!desired.length||(recipe.required_roles||[]).some(r=>!desired.includes(r))||desired.length<(recipe.min_families||1))
      throw Error("Profile needs additional song-authorized MIDI families. Authorize them in Quick Rebuilder first.");
    const choice=studio.courseFocus?.[diff]??studio.courseFocus?.[diff==="ura"?"oni":diff];
    let lead=studio.lead==="auto"?null:studio.lead,policy=studio.primary==="fallback"?"fallback":studio.primary==="only"?"only":"prefer";
    if(choice==="all"){lead=null;policy="prefer";}
    else if(choice&&choice!=="inherit"){[lead,policy]=choice.split(":");}
    if(lead&&!desired.includes(lead))throw Error("The profile lead family is not available in this song's authorized tracks.");
    if(policy==="fallback"&&lead&&desired.length<2)throw Error("This profile requires another authorized fallback family.");
    const develop=studio.fidelity==="develop",blend=recipe.blend_mode||"simultaneous";
    return {expected_source_sha256:song.authorization.midi.sha256,
      primary_roles:lead&&policy!=="prefer"?[lead]:[],lead_roles:lead?[lead]:[],
      fallback:lead&&policy==="fallback"?"when_primary_absent":"never",blend,fidelity:studio.fidelity,
      development_strength:develop?(recipe.instrument_development||0):0,
      phrase_awareness:develop?(recipe.instrument_phrasing||0):0,
      sustain_rolls:develop?(recipe.sustain_rolls||0):0,vocal_sustain_priority:!!studio.vocalSustainPriority,audio_fill_rolls:!!studio.audioFillRolls,
      handoff_support:blend==="adaptive_handoff"?(recipe.handoff_support||0):0,
      role_weights:roles.map(role=>({role,percent:desired.includes(role)?recipe.role_weights[role]:0})),
    };
  }
  function midiRouting(key,info,inventory,profile,allowStudio=false){
    if(studioRecipe(key,info,profile)&&!allowStudio)throw Error("Source-guided profiles: use Full Auto Builder or its grid-locked mode.");
    const recipe=profileRecipe(key,info,profile);
    if(recipe===undefined)return undefined;
    if(recipe===null)return null;
    if(!inventory||!inventory.sha256||!Array.isArray(inventory.tracks)||inventory.midi_type===2)
      throw Error("Scan the current MIDI first (older workspaces may require a full build).");
    const active=inventory.tracks.filter(t=>(recipe.role_weights[t.role]||0)>0);
    const found=new Set(active.map(t=>t.role));
    for(const role of recipe.required_roles||[])if(!found.has(role))
      throw Error("This profile needs a detected "+role+" track. Check the MIDI inventory.");
    if(found.size<(recipe.min_families||1))throw Error("This profile needs more detected instrument families.");
    const spec={sha256:inventory.sha256,selected_ids:active.map(t=>t.id),
      role_weights:Object.fromEntries(roles.map(r=>[r,recipe.role_weights[r]??0])),track_weights:{},blend_mode:recipe.blend_mode||"simultaneous"};
    for(const [,field] of sliders)spec[field]=recipe[field]??0;
    return spec;
  }
  // Identical routing presets in Auto Builder, Quick Rebuilder and Section Builder.
  function midiPreset(value,inventory){
    if(value==="legacy")return null;
    if(!inventory||!inventory.sha256||!Array.isArray(inventory.tracks)||inventory.midi_type===2)
      throw Error("Scan the current MIDI first.");
    const map={
      blend:{drums:100,bass:35,guitar:25,keys:25,vocals:25},
      phrase_blend:{drums:100,bass:65,guitar:65,keys:65,vocals:40,percussion:20},
      guitar_lead:{guitar:100,drums:45,bass:15},bass_lead:{bass:100,drums:55,guitar:10},
      keys_lead:{keys:100,drums:45,bass:15},vocal_accents:{drums:100,vocals:40,bass:20}
    };
    if(!Object.hasOwn(map,value)&&!roles.includes(value))throw Error("Unknown MIDI routing preset.");
    const values=map[value]||{[value]:100};
    const required={guitar_lead:"guitar",bass_lead:"bass",keys_lead:"keys",vocal_accents:"vocals"}[value]||
      (roles.includes(value)?value:null);
    if(required&&!inventory.tracks.some(t=>t.role===required))throw Error("No detected "+required+" tracks for this preset.");
    if(!inventory.tracks.some(t=>(values[t.role]||0)>0))throw Error("No matching MIDI tracks for this preset.");
    return {sha256:inventory.sha256,selected_ids:inventory.tracks.map(t=>t.id),track_weights:{},
      role_weights:Object.fromEntries(roles.map(r=>[r,values[r]||0])),
      blend_mode:["phrase_blend","guitar_lead","bass_lead","keys_lead"].includes(value)?"phrase_focus":"simultaneous",
      instrument_development:0,instrument_phrasing:0,handoff_support:0,sustain_rolls:0};
  }
  function midiDevelopmentControls(prefix,spec,disabled){
    for(const [suffix,field] of sliders){
      const el=document.getElementById(prefix+suffix),label=document.getElementById(prefix+suffix+"Value");
      if(!el)continue;
      el.disabled=disabled||(field==="handoff_support"&&spec?.blend_mode!=="adaptive_handoff");
      el.value=Number(spec?.[field]??0);
      if(label)label.textContent=el.value+"%";
    }
  }
  function bindMidiDevelopment(prefix,handler){
    for(const [suffix,field] of sliders){
      const el=document.getElementById(prefix+suffix),label=document.getElementById(prefix+suffix+"Value");
      el.addEventListener("input",()=>{label.textContent=el.value+"%";});
      el.addEventListener("change",()=>handler(field,Number(el.value)));
    }
  }
  const api = {prefix,isBuiltin,title,resolve,populate,detail,courseValue,sectionPatch,mergeCourseRules,studioRecipe,profileRecipe,sectionStudioAdjustment,midiRouting,recipeForRoute,midiPreset,activeTracks,midiDevelopmentControls,bindMidiDevelopment};
  if (typeof module !== "undefined") module.exports = api;
  root.TaikoProfiles = api;
})(typeof window !== "undefined" ? window : globalThis);
