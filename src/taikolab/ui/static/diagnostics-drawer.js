/* Independent persistent Diagnostics drawer state per UI. */
(function(){
  const el=document.querySelector("details.unified-diagnostics-bottom");
  if(!el)return;
  const name=document.body.classList.contains("wizard-page")?"builder":"editor";
  const key="taikolab-diagnostics-open-"+name;
  let saved=null;
  try{saved=localStorage.getItem(key);}catch(_){}
  let hasPreference=saved==="0"||saved==="1";
  if(hasPreference)el.open=saved==="1";
  // An initial restore can queue a toggle; ignore that event unless the
  // state actually changed again.
  let previous=el.open;
  el.addEventListener("toggle",()=>{
    if(el.open===previous)return;
    previous=el.open;hasPreference=true;
    try{localStorage.setItem(key,el.open?"1":"0");}catch(_){}
  });
  globalThis.TaikoDiagnosticsDrawer={hasPreference:()=>hasPreference};
})();
