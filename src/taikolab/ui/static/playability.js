/* Shared per-workspace playability editor. Empty means configured default.
   Explicit changes are staged by the host; never touch notes or YAML here. */
(function(){
  "use strict";
  const mount=document.querySelector("[data-hori-controls]");
  const fields=new Map(), values={};
  let disabled=false;
  const courseNames=["easy","normal","hard","oni","ura"];
  function create(tag,text,parent){
    const el=document.createElement(tag);
    if(text!==null)el.textContent=text;
    if(parent)parent.append(el);
    return el;
  }
  function notify(){
    document.dispatchEvent(new CustomEvent("taiko-hori-change"));
  }
  function set(key,value){
    const f=fields.get(key);
    if(!f)return;
    const n=value==null||value===""?null:Number(value);
    const valid=n===null||(Number.isFinite(n)&&n>=f.min&&n<=f.max);
    values[key]=valid?n:null;
    f.input.value=values[key]===null?"":String(values[key]);
    f.reset.disabled=disabled||values[key]===null;
  }
  function field(parent,key,min,max,step,tip){
    const wrapper=create("div",null,parent);
    wrapper.className="hori-field";
    const input=create("input",null,wrapper);
    input.type="number";input.min=String(min);input.max=String(max);
    input.step="any";input.placeholder="Default";
    input.setAttribute("aria-label",key.replaceAll("_"," "));
    input.title=tip+" Blank = inherit configured Hori default.";
    const reset=create("button","↺",wrapper);
    reset.type="button";reset.title="Reset this value to its configured default.";
    reset.setAttribute("aria-label","Reset "+key.replaceAll("_"," "));
    fields.set(key,{input,reset,min,max});set(key,null);
    input.addEventListener("change",()=>{
      const previous=values[key], next=input.value.trim()===""?null:Number(input.value);
      if(input.validity.badInput || (next!==null&&(!Number.isFinite(next)||next<min||next>max))){
        set(key,previous);
        return;
      }
      set(key,next);if(previous!==next)notify();
    });
    reset.addEventListener("click",()=>{set(key,null);notify();});
  }
  if(mount){
    const style=create("style",null,mount);
    style.textContent=".advanced-playability{margin:8px 0;padding:10px;border:1px solid #454b55;background:#101113}.advanced-playability summary{color:#9bc9ff;font-weight:700;cursor:pointer}.hori-grid{display:grid;grid-template-columns:minmax(100px,1.2fr) repeat(5,minmax(95px,1fr));gap:6px;align-items:center;min-width:650px}.hori-wrap{overflow-x:auto;padding:5px 0}.hori-field{display:flex;gap:3px;min-width:0}.hori-field input{width:100%;min-width:0;padding:5px;color:#e5e5e5;background:#17191c;border:1px solid #555;border-radius:0}.hori-field input::placeholder{color:#9cb2c9;opacity:1}.hori-field button{padding:3px 7px}.hori-shared{display:grid;grid-template-columns:minmax(150px,1fr) minmax(110px,1fr);max-width:470px;gap:6px;align-items:center}.hori-caption{color:#aeb5bd;font-size:.9em;margin:6px 0}.hori-reset{margin-top:8px}";
    const intro=create("p","Blank fields inherit hori_default.yaml. These are base arrangement targets; course density and section rules can modify them.",mount);
    intro.className="hori-caption";
    const wrap=create("div",null,mount);wrap.className="hori-wrap";
    const grid=create("div",null,wrap);grid.className="hori-grid";
    create("strong","Target",grid);
    for(const c of courseNames)create("strong",c.toUpperCase(),grid);
    create("span","NPS",grid);
    for(const c of courseNames)field(grid,"max_nps_"+c,.51,30,.1,"Base note count per second, before course density and section overrides. Not an absolute peak-rate limit.");
    create("span","Min gap (ms)",grid);
    for(const c of courseNames)field(grid,"min_gap_ms_"+c,20,2000,1,"Base minimum hit spacing in milliseconds. Lower allows closer hits when the source and generator permit.");
    const shared=create("div",null,mount);shared.className="hori-shared";
    create("span","Blast BPM threshold",shared);
    field(shared,"blast_bpm_threshold",60.01,600,1,"Tempo threshold used with drum density to detect dense blast zones; Fold Blasts controls roll treatment.");
    create("span","Min roll duration (s)",shared);
    field(shared,"min_roll_duration_sec",.051,10,.01,"Minimum roll duration in seconds used by the ergonomic roll generator.");
    const reset=create("button","Reset all to Hori defaults",mount);
    reset.type="button";reset.className="hori-reset";reset.title="Clear every workspace playability override.";
    reset.addEventListener("click",()=>{write({});notify();});
    const info=create("p","Legacy global gap and stick-alternation flags are not editable here: they are not wired into the active rules.",mount);
    info.className="hori-caption";
    fetch("/api/hori-defaults").then(r=>{if(!r.ok)throw Error("defaults");return r.json();})
      .then(defaults=>{
        for(const [key,f] of fields){
          const value=defaults[key];
          if(value!=null)f.input.placeholder=String(value);
        }
      }).catch(()=>{intro.textContent+=" Configured default values could not be loaded; blank still inherits the server settings.";});
  }
  function write(obj){for(const key of fields.keys())set(key,obj?.[key]);}
  function read(){return {...values};}
  function disable(flag){
    disabled=Boolean(flag);
    for(const [key,f] of fields){f.input.disabled=disabled;f.reset.disabled=disabled||values[key]===null;}
    const all=mount?.querySelector(".hori-reset");if(all)all.disabled=disabled;
  }
  window.TaikoHoriUI={read,write,disable};
})();
