// Saved workspace snapshot, not a mutation or rebuild.
(() => {
  const button=document.getElementById("btnViewWorkingTja");
  if(!button)return;
  button.addEventListener("click",async()=>{
    if(!state.data||!state.songId||state.importId)return labNotice("Open a generated workspace first.");
    button.disabled=true;
    try {
      const r=await fetch("/api/studio/view-working-tja",{method:"POST",
        headers:{"Content-Type":"application/json"},body:JSON.stringify({song_id:state.songId})});
      const value=await r.json();
      if(!r.ok)throw Error(value.detail||"Could not open text viewer.");
    }catch(error){labNotice(error.message);}
    finally{button.disabled=false;}
  });
})();
