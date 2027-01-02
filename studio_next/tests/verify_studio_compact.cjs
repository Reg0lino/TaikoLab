// Execute the actual shared playability and Builder layout scripts against a minimal DOM fixture.
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const staticDir=path.join(__dirname,"../src/taikolab/ui/static");
class Element{
  constructor(tag){this.tagName=tag;this.children=[];this.attrs={};this.listeners={};this.validity={badInput:false};this.value="";}
  append(...items){for(const child of items){if(child.parent){child.parent.children=child.parent.children.filter(c=>c!==child)}child.parent=this;this.children.push(child)}}
  setAttribute(key,value){this.attrs[key]=String(value)}
  getAttribute(key){return this.attrs[key]}
  addEventListener(ev,fn){this.listeners[ev]=fn;}
  click(){this.listeners.click?.({})}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(c=>c!==this)}
  focus(){}
  matches(sel){if(sel.startsWith("."))return (this.className||"").split(" ").includes(sel.slice(1));const m=sel.match(/^input\[aria-label="([^"]+)"\]$/);return !!m&&this.tagName==="input"&&this.attrs["aria-label"]===m[1]}
  closest(sel){return this.matches(sel)?this:this.parent?.closest(sel)}
  querySelector(sel){for(const child of this.children){if(child.matches(sel))return child;const found=child.querySelector(sel);if(found)return found;}return null}
}
const mount=new Element("div"),dom={},cells={};
for(const r of ["studioNpsRow","studioGapRow"]){dom[r]=new Element("tr");for(const c of ["easy","normal","hard","oni","ura"]){const cell=new Element("td");cells['#'+r+' [data-hori-course="'+c+'"]']=cell;dom[r].append(cell)}}
const tabs=["sources","courses"].map(key=>{const b=new Element("button");b.setAttribute("aria-controls","studio-pane-"+key);dom["studio-pane-"+key]=new Element("section");return b});
const document={createElement:t=>new Element(t),querySelector:s=>s==="[data-hori-controls]"||s==="#advancedPlayability [data-hori-controls]"?mount:cells[s]||null,querySelectorAll:()=>tabs,getElementById:s=>dom[s],dispatchEvent:()=>{}};
const context=vm.createContext({document,window:{},CustomEvent:class{},fetch:()=>Promise.resolve({ok:true,json:()=>Promise.resolve({max_nps_easy:2.2})})});
for(const name of ["playability.js","studio-builder.js"])vm.runInContext(fs.readFileSync(path.join(staticDir,name),"utf8"),context);
const api=context.window.TaikoHoriUI;
assert.equal(mount.querySelector(".hori-wrap").hidden,true);
for(const cell of Object.values(cells))assert.equal(cell.children.length,1);
const f=cells['#studioNpsRow [data-hori-course="easy"]'].children[0],input=f.children[0],reset=f.children[1];
input.value="4.2";input.listeners.change();assert.equal(api.read().max_nps_easy,4.2);
api.write({max_nps_easy:5.5});assert.equal(input.value,"5.5");
reset.click();assert.equal(api.read().max_nps_easy,null);
tabs[1].click();assert.equal(dom["studio-pane-courses"].hidden,false);assert.equal(dom["studio-pane-sources"].hidden,true);
tabs[1].listeners.keydown({key:"ArrowRight",preventDefault(){}});assert.equal(dom["studio-pane-sources"].hidden,false);assert.equal(dom["studio-pane-courses"].hidden,true);
console.log("Live Hori edit/reset and tab navigation verified.");
