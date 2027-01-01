// Pure Builder adapter. One exact MIDI route becomes one SourceIntent; no
// timing, source discovery, file access, profile rewrite or editor mutation.
(function (root) {
  const roles=["drums","bass","guitar","keys","vocals","percussion","other"];
  const defaults=()=>({engine:"current",fidelity:"develop",lead:"auto",primary:"blend",unsupported:""});
  function activeRoles(route,inventory) {
    if(!route||!inventory||route.sha256!==inventory.sha256)return [];
    return roles.filter(role=>inventory.tracks.some(t=>t.role===role&&route.selected_ids.includes(t.id)&&
      (route.role_weights?.[role]??100)>0&&(route.track_weights?.[t.id]??100)>0));
  }
  function compile(route,inventory,options) {
    if(options.engine!=="unified")return null;
    if(options.unsupported)throw Error(options.unsupported);
    if(!route||!inventory||route.sha256!==inventory.sha256)throw Error("Scan the current MIDI before building.");
    if(inventory.midi_type===2)throw Error("Format 2 MIDI has independent timelines.");
    const ids=[...route.selected_ids];
    const tracks=inventory.tracks.filter(t=>ids.includes(t.id));
    if(!ids.length||new Set(ids).size!==ids.length||tracks.length!==ids.length)throw Error("Review the MIDI track selection.");
    const authorized=roles.filter(r=>tracks.some(t=>t.role===r));
    if(options.savedRoles&&JSON.stringify([...options.savedRoles].sort())!==JSON.stringify([...authorized].sort()))
      throw Error("Saved source roles do not match this MIDI classification. Review the track selection before building.");
    const active=activeRoles(route,inventory);
    if(!active.length)throw Error("Choose a track with non-zero inclusion.");
    const lead=options.lead==="auto"?[]:[options.lead];
    if(lead.length&&!active.includes(lead[0]))throw Error("The chosen lead family has no active MIDI tracks. Choose another lead or Auto.");
    const primary=options.primary==="blend"?[]:lead;
    if(options.primary!=="blend"&&!primary.length)throw Error("Choose a specific lead family for primary-only or fallback routing.");
    if(options.primary==="fallback"&&!active.some(r=>!primary.includes(r)))throw Error("Fallback needs an additional authorized family with non-zero inclusion.");
    const blend=route.blend_mode||"simultaneous";
    if(!["simultaneous","phrase_focus","adaptive_handoff"].includes(blend))throw Error("Choose a supported blend.");
    const fidelity=options.fidelity;
    if(!["preserve","revoice","develop"].includes(fidelity))throw Error("Choose rhythmic fidelity.");
    const develop=fidelity==="develop";
    const percent=v=>{
      const n=v??0;
      if(!Number.isInteger(n)||n<0||n>100)throw Error("Invalid MIDI inclusion or expression percentage.");
      return n;
    };
    return {song:{authorization:{roles:authorized,midi:{sha256:route.sha256,track_ids:ids}},
      primary_roles:primary,fallback:options.primary==="fallback"?"when_primary_absent":"never",
      blend,lead_roles:lead,handoff_support:blend==="adaptive_handoff"?percent(route.handoff_support):0,
      role_weights:authorized.map(role=>({role,percent:percent(route.role_weights?.[role]??100)})),
      track_weights:ids.map(track_id=>({track_id,percent:percent(route.track_weights?.[track_id]??100)})),
      fidelity,development_strength:develop?percent(route.instrument_development):0,
      phrase_awareness:develop?percent(route.instrument_phrasing):0,
      sustain_rolls:develop?percent(route.sustain_rolls):0}};
  }
  function restore(settings,route) {
    if(!settings)return {options:defaults(),route};
    const song=settings.song;
    const fail=()=>({options:{...defaults(),engine:"unified",unsupported:"This saved arrangement has source scopes or settings this Builder cannot represent yet. Use the existing Customizer or explicitly select Current engine for a new build."},route});
    if(!song?.authorization?.midi||Object.keys(settings.course_rules||{}).length||
       (settings.sections||[]).length||settings.supersede_legacy_sections||
       Object.keys(settings.strength_by_course||{}).length||Object.keys(settings.honor_section_sources||{}).length||
       (song.lead_roles||[]).length>1||(song.primary_roles||[]).length>1)return fail();
    const lead=song.lead_roles?.[0]||song.primary_roles?.[0]||"auto";
    if(song.primary_roles?.length&&song.primary_roles[0]!==lead)return fail();
    if(song.primary_roles?.length&&!song.lead_roles?.length)return fail();
    const reconstructed={sha256:song.authorization.midi.sha256,selected_ids:[...song.authorization.midi.track_ids],
      role_weights:Object.fromEntries((song.role_weights||[]).map(x=>[x.role,x.percent])),
      track_weights:Object.fromEntries((song.track_weights||[]).map(x=>[x.track_id,x.percent])),
      blend_mode:song.blend,instrument_development:song.development_strength??settings.development_strength??0,
      instrument_phrasing:song.phrase_awareness??0,sustain_rolls:song.sustain_rolls??0,handoff_support:song.handoff_support??0};
    return {route:reconstructed,options:{engine:"unified",fidelity:song.fidelity,lead,
      primary:song.primary_roles?.length?(song.fallback==="when_primary_absent"?"fallback":"only"):"blend",
      unsupported:"",savedRoles:[...song.authorization.roles]}};
  }
  function inspectTracks(inventory,route,{query="",family="all",visibility="all"}={}){
    const search=query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return (inventory?.tracks||[]).map(track=>{
      const selected=!!route?.selected_ids?.includes(track.id);
      const weight=selected?(route.role_weights?.[track.role]??100)*(route.track_weights?.[track.id]??100)/100:0;
      return {track,selected,weight};
    }).filter(({track,selected,weight})=>
      (family==="all"||track.role===family)&&
      (visibility==="all"||(visibility==="selected"&&selected)||(visibility==="active"&&weight>0)||(visibility==="excluded"&&!weight))&&
      search.every(token=>[track.name,track.role,track.id,"channel "+track.channel].join(" ").toLowerCase().includes(token)));
  }
  const api={roles,defaults,activeRoles,compile,restore,inspectTracks};
  root.TaikoStudioSource=api;
  if(typeof module!=="undefined")module.exports=api;
})(typeof window!=="undefined"?window:globalThis);
