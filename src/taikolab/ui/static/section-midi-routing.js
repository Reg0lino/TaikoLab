/* Sparse section routing. Keep the song-specific digest and explicit zeroes. */
(function(root){
  "use strict";
  const clone=v=>structuredClone(v);
  const scalarFields=["selected_ids","blend_mode","instrument_development","instrument_phrasing","handoff_support","sustain_rolls"];
  function adjustment(base){return {sha256:base.sha256,role_weights:{},track_weights:{}};}
  function resolvePatch(base,patch){
    if(!base||!patch||base.sha256!==patch.sha256)throw Error("No matching inherited MIDI routing. Use Custom MIDI tracks or restore song routing.");
    const result=clone(base);
    for(const field of scalarFields)if(patch[field]!=null)result[field]=clone(patch[field]);
    for(const field of ["role_weights","track_weights"])result[field]={...base[field],...patch[field]};
    return result;
  }
  function resolve(rule,inherited){
    switch(rule?.midi_routing_mode){
      case "legacy":return null;
      case "tracks":if(!rule.midi_routing)throw Error("Missing custom MIDI routing.");return clone(rule.midi_routing);
      case "adjust":return resolvePatch(inherited,rule.midi_routing_adjustment);
      default:return inherited?clone(inherited):null;
    }
  }
  function courseRule(section,course,overrides){
    const rules=section?.difficulty_rules||{};
    const mapped=overrides?.course_sources?.[course]||course;
    return rules[course]??rules[mapped]??((mapped||course)==="ura"&&overrides?.include_ura?rules.oni:undefined);
  }
  function set(patch,field,value,key=null){
    if(key!=null){patch[field]??={};patch[field][key]=value;}
    else patch[field]=clone(value);
  }
  function clear(patch,field,key=null){
    if(key!=null)delete patch[field]?.[key];
    else delete patch[field];
  }
  const api={adjustment,resolvePatch,resolve,courseRule,set,clear};
  if(typeof module!=="undefined")module.exports=api;
  root.TaikoSectionMidi=api;
})(typeof window!=="undefined"?window:globalThis);
