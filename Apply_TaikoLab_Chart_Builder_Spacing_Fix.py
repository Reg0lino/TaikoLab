"""Fix compact Chart Builder layout collision and scale controls up."""
from pathlib import Path
from datetime import datetime
import json
import re
import shutil
import sys

ROOT = Path.cwd()
INDEX = Path("src/taikolab/ui/static/index.html")
STYLE = Path("src/taikolab/ui/static/styles.css")
MARKER = "TaikoLab compact Chart Builder v2"
OLD_MARKER = "/* TaikoLab compact Chart Builder v1"
def once(s, old, new, expected=1):
    if s.count(old) != expected:
        raise ValueError(f"Unexpected source for {old!r}; expected {expected} matches, found {s.count(old)}")
    return s.replace(old, new)

def update(index, css):
    if MARKER in css and "chart-builder-compact-2" in index:
        return None
    if MARKER in css or "chart-builder-compact-2" in index:
        raise ValueError("Mixed patch state")
    if css.count(OLD_MARKER) != 1:
        raise ValueError("Apply the original Compact Chart Builder patch first")
    start=css.index(OLD_MARKER)
    # Leave all prior sections of the global stylesheet untouched.
    prefix, block = css[:start], css[start:]
    # The details section and inner motif rows used the same class name.
    # Rename only the actual motif divs, and target only those divs in CSS.
    index=once(index,'<div class="cb-patterns">','<div class="cb-pattern-examples">',3)
    if '<details class="chart-builder-group cb-patterns" open>' not in index:
        raise ValueError("Grooves and patterns details group missing")
    block=once(block,'#chartControlsCard .cb-patterns','#chartControlsCard div.cb-pattern-examples',3)
    index=once(index,'/static/styles.css?v=chart-builder-compact-1','/static/styles.css?v=chart-builder-compact-2')
    edits=[
        ("TaikoLab compact Chart Builder v1", "TaikoLab compact Chart Builder v1; "+MARKER),
        ("padding:8px 10px; }","padding:10px 12px; }"),
        ("align-items:start; gap:7px; max-width:1580px; margin:0 auto;","align-items:start; gap:10px; width:100%; max-width:none; margin:0;"),
        ("flex-direction:column; gap:7px;","flex-direction:column; gap:10px;"),
        ("padding:6px 8px; font-size:12px; line-height:1.3;","padding:8px 10px; font-size:14px; line-height:1.3;"),
        ("gap:6px 9px;","gap:9px 12px;"),
        ("align-items:start; padding:7px 8px;","align-items:start; padding:9px 10px;"),
        ("font-size:11px; gap:3px;","font-size:12px; gap:4px;"),
        ("font-size:11px; line-height:1.2;","font-size:12px; line-height:1.3;"),
        ("font:600 11px/1.25 Consolas,monospace; white-space:nowrap; padding:1px 4px;","font:600 12px/1.3 Consolas,monospace; white-space:nowrap; padding:2px 5px;"),
        ("gap:4px; min-width:0; min-height:23px;","gap:7px; min-width:0; min-height:28px;"),
        ("font-size:10px; padding:2px 5px; min-height:20px;","font-size:11px; padding:3px 7px; min-height:25px;"),
        ("padding:4px 5px; min-height:25px; font-size:11px;","padding:5px 7px; min-height:29px; font-size:12px;"),
        ("gap:4px 7px;","gap:6px 9px;"),
        ("font-size:11px!important; width:auto;","font-size:12px!important; width:auto;"),
        ("font-size:10px; padding:6px 8px 0;","font-size:11px; padding:7px 10px 0;"),
        ("gap:3px 5px; margin:3px 0;","gap:4px 6px; margin:5px 0;"),
        ("grid-template-columns:repeat(8,7px);","grid-template-columns:repeat(8,10px);"),
        ("gap:3px; width:max-content;","gap:4px; width:max-content;"),
        ("padding:4px 3px;","padding:5px 4px;"),
        ("width:7px; height:7px;","width:10px; height:10px;"),
        ("height:3px; width:3px;","height:4px; width:4px;"),
        # 8x10 + 7x4 + padding + borders = 118px.
        ("minmax(84px,1fr)","minmax(min(118px,100%),1fr)"),
        ("max-width:1580px; margin:0 auto 7px; padding:6px 0;","width:100%; max-width:none; margin:0 0 9px; padding:7px 0;"),
        ("padding:5px 7px; font-size:11px; flex:1 1 160px;","padding:6px 8px; font-size:12px; flex:1 1 160px;"),
        ("flex:1 0 100%; font-size:10px;","flex:1 0 100%; font-size:11px;"),
        ("flex-direction:row; gap:4px; font-size:11px;","flex-direction:row; gap:5px; font-size:12px;"),
        ("font-size:11px; padding:5px 7px; white-space:nowrap;","font-size:12px; padding:6px 8px; white-space:nowrap;"),
    ]
    for old,new in edits:
        block=once(block,old,new)
    # Keep compact layout at smaller window sizes; motif tiles wrap at the
    # exact maximum available width instead of overflowing narrow controls.
    block += '''
/* Prevent the open details group from becoming a flex row; only motif rows wrap. */
#chartControlsCard details.cb-patterns { display:block; }
#chartControlsCard div.cb-pattern-examples .cb-pattern { max-width:100%; box-sizing:border-box; }
#chartControlsCard div.cb-pattern-examples .cb-pattern {
  grid-template-columns:repeat(8,minmax(0,10px));
  width:118px;
}
#chartControlsCard div.cb-pattern-examples .cb-hit {
  max-width:100%;
}
/* Four motifs stay grouped as 2 pairs at normal wide editor sizes. */
#chartControlsCard div.cb-pattern-examples:has(.cb-pattern:nth-child(3)) {
  grid-template-columns:repeat(auto-fit,minmax(min(118px,100%),1fr));
}
'''
    assert "#chartControlsCard .cb-patterns {" not in block
    assert index.count('class="cb-pattern-examples"')==3
    return index,prefix+block

def main():
    paths=[INDEX,STYLE]
    old={p:(ROOT/p).read_text(encoding="utf-8") for p in paths}
    new=update(old[INDEX],old[STYLE])
    if new is None:
        print("Chart Builder spacing fix already applied.")
        return
    backup=ROOT/".taikolab_patch_backup"/("chart-builder-spacing-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    backup.mkdir(parents=True,exist_ok=False)
    for p in paths:
        dest=backup/p
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/p,dest)
    (backup/"manifest.json").write_text(json.dumps({"files":[str(p) for p in paths],"created":[]},indent=2),encoding="utf-8")
    try:
        for p,s in zip(paths,new):
            (ROOT/p).write_text(s,encoding="utf-8",newline="\n")
    except BaseException:
        for p in paths:
            shutil.copy2(backup/p,ROOT/p)
        raise
    print(f"Chart Builder spacing fixed. Restart TaikoLab. Backup: {backup.relative_to(ROOT)}")

if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError) as exc:
        print(f"{exc}. No changes applied or changes rolled back.",file=sys.stderr)
        raise SystemExit(1)
