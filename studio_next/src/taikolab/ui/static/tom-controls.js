/* Shared compact tom voicing controls across all four chart surfaces. */
(function(root) {
  "use strict";
  const defaults = {tom_mode:"legacy", tom_ka_bias:.5, tom_alternate:false};
  const fields = Object.keys(defaults);
  const biasTip = "Tom notes only. 0% maps every tom to Don; 50% maps low/floor toms to Don and high toms to Ka; 100% maps every tom to Ka. Intermediate positions move the MIDI kit pitch threshold, not a random percentage. Unpitched toms follow the bias (center uses the existing mapping). Moving the slider activates Pitch faithful if Original mapping or Inherit was selected.";
  const modeTip = "Original mapping: original pitch split and automatic fill balancing; the new slider and alternation are inactive. Pitch faithful: protect mapped tom colors and skip generated phrase replacement in bars containing protected toms. Creative: use the slider as a starting point, then allow normal fill shaping and pattern rules. Density, rolls, source selection, manual edits and explicit color inversion still apply.";
  const altTip = "Alternate consecutive mapped tom hits between Don and Ka, starting with the slider-derived color. Resets after a non-tom hit or a gap longer than one quarter beat. Overrides the pitch colors after the first hit (including slider extremes), and protects alternate colors in faithful and creative modes.";
  const node = id => typeof id === "string" ? document.getElementById(id) : id;
  const part = (host,k) => node(host).querySelector('[data-tom="'+k+'"]');
  function read(host) {
    const h=node(host), m=part(h,"mode").value, b=Number(part(h,"bias").value), a=part(h,"alt");
    return {tom_mode:m || null,tom_ka_bias:b<0?null:b/100,tom_alternate:a.indeterminate?null:a.checked};
  }
  function refresh(host) {
    const h=node(host), v=read(h);
    const title=v.tom_ka_bias == null ? "Auto" : Math.round(v.tom_ka_bias*100)+"% toward Ka";
    part(h,"value").textContent=title;
    part(h,"altlabel").textContent=v.tom_alternate==null?"Alternate (inherit)":"Alternate toms";
    const sample=part(h,"sample");
    sample.replaceChildren();
    const bias=v.tom_ka_bias ?? .5;
    for(let i=0;i<6;i++){
      const dot=document.createElement("i");
      const ka=bias>=1 || (bias>0 && bias>=(6-i-.5)/6);
      dot.className=(ka?"tom-ka":"tom-don");
      dot.title=["Low floor","High floor","Low","Low-mid","High-mid","High"][i]+": "+(ka?"Ka":"Don");
      sample.append(dot);
    }
    sample.title="Illustrative low-to-high pitch mapping. Color only, not note count. Alternation and Original mapping can differ.";
    sample.style.opacity=v.tom_mode==="legacy"?.5:1;
  }
  function write(host, values={}) {
    const h=node(host), local=h.dataset.local==="1";
    const m=values.tom_mode ?? (local?"":defaults.tom_mode);
    const b=values.tom_ka_bias ?? (local?null:defaults.tom_ka_bias);
    const a=values.tom_alternate ?? (local?null:defaults.tom_alternate);
    part(h,"mode").value=m;
    part(h,"bias").value=b==null?"-5":String(Math.round(b*100));
    part(h,"alt").indeterminate=a==null;
    part(h,"alt").checked=a===true;
    refresh(h);
  }
  function mount(host, prefix, local=false, onChange=()=>{}) {
    const h=node(host); h.dataset.local=local?"1":"0"; h.classList.add("tom-controls");
    h.innerHTML='<div class="tom-line"><label for="'+prefix+'Mode">Tom mapping</label><select data-tom="mode" id="'+prefix+'Mode">'+
      (local?'<option value="">Inherit</option>':'')+
      '<option value="legacy">Original mapping</option><option value="faithful">Pitch faithful</option><option value="creative">Creative voicing</option></select></div>'+
      '<div class="tom-line"><span>Tom color balance</span><output data-tom="value"></output></div>'+
      '<div class="tom-slider"><span class="tom-red">D</span><input type="range" data-tom="bias" id="'+prefix+'Bias" min="'+(local?-5:0)+'" max="100" step="5" value="'+(local?-5:50)+'" aria-label="Tom color balance: more Don to more Ka"/><span class="tom-blue">K</span><button type="button" data-tom="reset" class="btn-xs tom-reset" aria-label="Reset tom settings">↺</button></div>'+
      '<div class="tom-line"><span data-tom="sample" class="tom-sample" aria-label="Illustrative tom colors"></span><label class="tom-alt"><input type="checkbox" data-tom="alt" id="'+prefix+'Alt"/><span data-tom="altlabel">Alternate toms</span></label></div>';
    part(h,"mode").title=modeTip;part(h,"bias").title=biasTip;part(h,"alt").title=altTip;part(h,"reset").title=local?"Clear section-specific tom settings; use global or shared section values.":"Restore original tom handling and center bias.";
    part(h,"reset").setAttribute("aria-label",local?"Inherit all tom settings":"Reset tom settings");
    const changed=(event, activate)=>{
      if(activate && event.isTrusted && (event.target===part(h,"bias") ? Number(event.target.value)>=0 : event.target.checked) && ["","legacy"].includes(part(h,"mode").value)) part(h,"mode").value="faithful";
      if(event.target===part(h,"alt")) part(h,"alt").indeterminate=false;
      refresh(h); if(event.isTrusted) onChange(read(h));
    };
    part(h,"mode").addEventListener("change",e=>changed(e,false));
    part(h,"bias").addEventListener("input",e=>changed(e,true));
    part(h,"alt").addEventListener("change",e=>changed(e,true));
    part(h,"reset").addEventListener("click",()=>{write(h);onChange(read(h));});
    write(h);
  }
  function pick(obj={}) {return Object.fromEntries(fields.map(k=>[k,obj[k]??null]));}
  root.TaikoTomUI={mount,read,write,refresh,pick,defaults,fields};
})(window);
