from pathlib import Path
import shutil
import subprocess


def test_wizard_pipeline_log_survives_customizer_navigation():
    static_dir = Path("src/taikolab/ui/static")
    js = (static_dir / "wizard.js").read_text(encoding="utf-8")
    editor = (static_dir / "app.js").read_text(encoding="utf-8")
    for page in ("wizard.html", "index.html"):
        html = (static_dir / page).read_text(encoding="utf-8")
        assert "/static/diagnostics.js?" in html
        assert "data-diagnostics-log" in html
        assert "data-diagnostics-copy" in html
    assert "restoreBuildLog();" in js
    assert 'd?.log(d.classify(message,"pipeline"),message,activeWorkspace)' in js
    assert "TaikoDiagnostics" in editor
    node = shutil.which("node")
    if not node:
        return  # Static checks still run without Node.
    # Exercise real shared diagnostics across fresh VM page instances, including
    # navigation before the debounced persistence timer has fired.
    harness = r"""
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const code=fs.readFileSync(process.argv[1],"utf8");
const storage=new Map();
const localStorage={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v)};
function page(builder){
  const listeners={}, log={textContent:"",scrollTop:0,scrollHeight:0};
  const ctx={localStorage,sessionStorage:{getItem:()=>null},
    document:{body:{classList:{contains:()=>builder}},
      querySelectorAll:s=>s==="[data-diagnostics-log]"?[log]:[]},
    setTimeout:()=>1,clearTimeout(){},addEventListener:(e,f)=>listeners[e]=f};
  ctx.window=ctx;
  vm.createContext(ctx);vm.runInContext(code,ctx);
  return {api:ctx.TaikoDiagnostics,log,leave:()=>listeners.pagehide()};
}
const builder=page(true);
builder.api.log("pipeline","Build finished","fixture");
builder.leave();
const editor=page(false);
assert.match(editor.log.textContent,/\[Builder \/ PIPELINE\].*Build finished/);
editor.api.log("editor","Chart opened","fixture");
editor.leave();
const resumed=page(true);
assert.match(resumed.log.textContent,/Build finished/);
assert.match(resumed.log.textContent,/\[Editor \/ EDITOR\].*Chart opened/);
"""
    subprocess.run([node, "-e", harness, str(static_dir / "diagnostics.js")], check=True)
