"""TaikoLab compact Chart Builder. Layout and tooltip patch only."""
from pathlib import Path
from datetime import datetime
import html
import json
import re
import shutil
import sys

STATIC = "src/taikolab/ui/static/"
INDEX = STATIC + "index.html"
STYLE = STATIC + "styles.css"
TEST_PATH = "tests/test_chart_builder_compact_ui.py"
MARKER = "TaikoLab compact Chart Builder v1"

# All examples use the arranger's 8-slot turnarounds, with primary=Don, secondary=Ka.
PATTERNS = {
    "ctrlCourseDoubles": [("Paired accents", "dd_kk_d_"), ("Mixed pair (complexity ≥30%)", "dd_dk_d_")],
    "ctrlCourseTriples": [("Same-color cluster", "ddd_d_d_"), ("Mixed cluster (complexity ≥45%)", "ddk_d_k_")],
    "ctrlCourseQuads": [("Paired pickup", "d_d_ddkk"), ("Alternating (complexity ≥68%)", "d_d_dkdk"),
                        ("Six-hit fill", "d_ddkkdd"), ("Mixed six-hit fill", "d_dkkddk")],
}
SHORT_LABELS = {
    "ctrlCourseDensity": "Max density",
    "ctrlCourseVariation": "Repeat color variation",
    "ctrlQuietThreshold": "Quiet mix threshold",
    "ctrlVocalMin": "Vocal onset min",
    "ctrlGuitarMin": "Guitar onset min",
    "ctrlCymbalSens": "Cymbal inclusion",
    "ctrlCourseDoubles": "Doubles",
    "ctrlCourseTriples": "Triples",
    "ctrlCourseQuads": "Quads &amp; mini-streams",
    "ctrlTripleComp": "Phrase complexity",
    "ctrlSnareUpbeat": "Snare-upbeat triples",
    "ctrlSyncopation": "Gallop / syncopation",
    "ctrlDonKatBalance": "Don / Ka balance",
    "ctrlTripleMaxBpm": "Triple max BPM",
    "ctrlTripleRamp": "Triple ending ramp",
    "ctrlTripleMaxHits": "Triple max hits/bar",
    "ctrlBigNote": "Big-note threshold",
    "ctrlCourseRolls": "Roll / balloon density",
    "ctrlKusudamaDensity": "Shaking ball (9)",
    "ctrlSectionVariety": "Section phrase variety",
    "ctrlHighwaySpeed": "Highway speed",
}
SPECIAL_TIPS = {
    "ctrlCourseFollow": "Choose the rhythm sources for this course. Strict policy is required to guarantee that only the selected sources are used.",
    "ctrlCoursePolicy": "Strict: only selected sources. Preferred: allow fallback in empty bars. Automatic: section-aware selection. Legacy: keep existing arrangement behavior.",
    "ctrlHonorSectionSources": "Strict/Preferred only: preserve explicit per-section source exceptions. Uncheck to enforce course sources instead; other section overrides remain.",
    "ctrlQuietBehavior": "For quiet guitar/mix passages, choose a single downbeat or leave empty. This is chart phrasing, not audio alignment.",
    "ctrlRideMode": "Choose whether ride cymbals map to Ka at solos and phrase accents, at all eligible hits, or not at all.",
    "ctrlTripleStyle": "Pockets: isolated accents. Full-measure phrases: repeating rhythmic motifs. Hybrid: both. Universal: any eligible repeating beat.",
    "ctrlPhraseCadence": "Choose the multi-bar shape of generated phrases: classic four-bar, compact turnaround, escalation, eight-bar call/response, or staggered.",
    "ctrlEnableBigNotes": "Allow stronger accents to become big Don or big Ka notes. Big-note threshold controls which accents are eligible.",
    "ctrlFoldBlasts": "Allow dense blast-beat passages to be represented as rolls instead of individual hits.",
    "ctrlDefaultBlendStyle": "Simultaneous layers permitted sources; alternating 2/4-bar rotates them; adaptive follows phrase context. Strict source policy still applies.",
    "ctrlDefaultPhrasingLead": "Preferred leading rhythm source for alternating or adaptive phrasing, subject to the selected sources and source policy.",
    "ctrlSelectivePhraseParts": "Limit source alternation to verses and breaks, keeping choruses layered when the source policy allows it.",
    "sliderProfileSelect": "Stage a saved slider profile without altering the accepted chart. Selecting a profile disables Live preview.",
    "btnSaveSliderProfile": "Save the current slider settings as a reusable profile, without applying or exporting the chart.",
    "btnDeleteSliderProfile": "Delete the selected saved slider profile. Does not delete a song or chart.",
    "chartBuilderLiveScope": "Active course only or all courses for the rebuild. Shared settings remain shared.",
    "chkChartBuilderLive": "Opt in to automatic temporary previews; the accepted chart changes only when you Apply.",
    "ctrlCourseQuads": "Course preference for four-hit pickups and mini-streams. Easy has no generated quads. Normal quads require ≤165 BPM. Hard streams require ≥55% complexity and ≤190 BPM; Oni streams require ≥35%. Other eligibility gates also apply.",
}
GROUPS = [
    ("Course &amp; difficulty", "Course &amp; sources", "course"),
    ("Instrument selection &amp; sensitivity", "Instrument sensitivity", "instrument"),
    ("Grooves &amp; note patterns", "Grooves &amp; patterns", "patterns"),
    ("Rolls, balloons &amp; accents", "Rolls, balloons &amp; accents", "expression"),
    ("Section phrasing &amp; source blend", "Section phrasing &amp; blend", "blend"),
    ("Highway &amp; slider profiles", "Highway &amp; profiles", "profiles"),
]

def attr(tag, key, value):
    value = html.escape(value, quote=True)
    if re.search(r'\s'+key+r'="[^"]*"',tag):
        return re.sub(r'\s'+key+r'="[^"]*"',lambda _:f' {key}="{value}"',tag,count=1)
    tail = " />" if tag.endswith("/>") else ">"
    return tag[:-2].rstrip()+f' {key}="{value}"'+tail if tag.endswith("/>") else tag[:-1]+f' {key}="{value}"'+tail

def ident(tag):
    m=re.search(r'\bid="([^"]+)"',tag)
    return m.group(1) if m else ""

def pattern_examples(key):
    out=[]
    for name,spec in PATTERNS[key]:
        dots="".join(f'<i class="cb-hit cb-{c if c != "_" else "rest"}" aria-hidden="true"></i>' for c in spec)
        readable=" ".join({"d":"Don","k":"Ka","_":"rest"}[c] for c in spec)
        desc=f"{name}: {readable}. Example only; actual colors and placement depend on eligibility."
        out.append(f'<div class="cb-pattern" role="img" aria-label="{html.escape(desc,quote=True)}" title="{html.escape(desc,quote=True)}">{dots}</div>')
    return '<div class="cb-patterns">'+''.join(out)+'</div>'

def compact(card):
    # Preserve all original control tags, IDs, options and values. Replace only
    # presentation wrappers and tooltip attributes. Fail closed if structure changed.
    old_ids=re.findall(r'\bid="([^"]+)"',card)
    old_controls=re.findall(r'<(?:input|select|button)\b[^>]*>',card)
    slider_re=re.compile(r'<label>([^<>\n]+?) \(<span id="([^"]+)">([^<]*)</span>\)\s*(<div class="ctrl-row">\s*<input type="range" id="([^"]+)"[^>]*>\s*<button[^>]*>Reset</button>\s*</div>)\s*</label>')
    seen=set()
    def slider(m):
        old_label,value_id,value,row,key=m.groups()
        if key not in SHORT_LABELS or key in seen:
            raise ValueError(f"Unexpected Chart Builder slider: {key}")
        seen.add(key)
        return (f'<div class="cb-slider-label"><label for="{key}">{SHORT_LABELS[key]}</label>'
                f'<span id="{value_id}" class="cb-value">{value}</span></div>\n'
                + (pattern_examples(key)+"\n" if key in PATTERNS else "") + row)
    card=slider_re.sub(slider,card)
    if seen!=set(SHORT_LABELS):
        raise ValueError(f"Chart Builder slider mismatch. Missing: {sorted(set(SHORT_LABELS)-seen)}")
    # Pattern previews take one two-column-wide row per family pair.
    # Annotate source and profile items for internal grid placement.
    card=card.replace('class="ctrl-item">\n          <label>Course Source Mode','class="ctrl-item cb-source-controls">\n          <label>Course Source Mode',1)
    card=card.replace('class="ctrl-item">\n          <label>Saved Slider Profile','class="ctrl-item cb-profile-controls">\n          <label>Saved Slider Profile',1)
    if 'cb-source-controls' not in card or 'cb-profile-controls' not in card:
        raise ValueError("Course or profile layout anchor not found")
    # Add explicit tooltip to every interactive element. Existing descriptions
    # are retained; labels and slider resets are covered by the same semantics.
    def decorate(m):
        tag=m.group()
        key=ident(tag)
        existing=re.search(r'\stitle="([^"]*)"',tag)
        course_keys = {"ctrlCourseDensity", "ctrlCourseVariation", "ctrlCourseDoubles",
                       "ctrlCourseTriples", "ctrlCourseQuads", "ctrlTripleComp", "ctrlCourseRolls",
                       "ctrlCourseFollow", "ctrlCoursePolicy", "ctrlHonorSectionSources"}
        scope = "Active course: " if key in course_keys else "Shared setting: " if key in SHORT_LABELS or key in {
            "ctrlQuietBehavior", "ctrlRideMode", "ctrlTripleStyle", "ctrlPhraseCadence",
            "ctrlEnableBigNotes", "ctrlFoldBlasts", "ctrlDefaultBlendStyle", "ctrlDefaultPhrasingLead",
            "ctrlSelectivePhraseParts"} else ""
        if key in SPECIAL_TIPS:
            return attr(tag,"title",scope+SPECIAL_TIPS[key])
        if existing:
            return attr(tag,"title",scope+html.unescape(existing.group(1))) if scope else tag
        if key.startswith("btnResetCtrl"):
            return attr(tag,"title","Reset this slider to its configured default. Stages the change; Apply commits it.")
        source=re.search(r'data-rhythm-source="([^"]+)"',tag)
        if source:
            names={"drums":"drums","vocals":"vocals","guitar":"instruments"}
            return attr(tag,"title",f"Include {names[source.group(1)]} in the selected course rhythm sources.")
        raise ValueError(f"No tooltip for Chart Builder control: {tag[:120]}")
    card=re.sub(r'<(?:input|select|button)\b[^>]*>',decorate,card)
    # The entire original details elements are retained, divided into three
    # independent columns so compact or collapsed groups do not leave holes.
    block=re.search(r'<div class="chart-builder-groups">\s*((?:<details class="chart-builder-group"[^>]*>.*?</details>\s*){6})</div>',card,re.S)
    if not block:
        raise ValueError("Expected six Chart Builder details groups")
    groups=re.findall(r'<details class="chart-builder-group"[^>]*>.*?</details>',block.group(1),re.S)
    by={}
    for group,(old,new,key) in zip(groups,GROUPS):
        if old+'</summary>' not in group:
            raise ValueError(f"Expected Chart Builder group {old}")
        group=group.replace(old+'</summary>',new+'</summary>',1)
        group=re.sub(r'<details class="chart-builder-group"[^>]*>',f'<details class="chart-builder-group cb-{key}" open>',group,count=1)
        if key=="patterns":
            group=group.replace('<div class="chart-controls-grid">','<div class="cb-note-legend"><span><i class="cb-hit cb-d"></i> Don</span><span><i class="cb-hit cb-k"></i> Ka</span><span><i class="cb-hit cb-rest"></i> Rest</span><span>Example half-bar motifs</span></div>\n          <div class="chart-controls-grid">',1)
            # Keep pattern families paired on side-by-side grid, then style/cadence.
        by[key]=group
    columns=[("course","blend","profiles"),("patterns",),("instrument","expression")]
    compact_groups='<div class="chart-builder-groups cb-workbench">\n'+ "\n".join(
        '<div class="cb-column">\n'+"\n".join(by[key] for key in col)+'\n</div>' for col in columns
    )+'\n</div>'
    card=card[:block.start()]+compact_groups+card[block.end():]
    footer=re.search(r'<div class="chart-builder-footer">.*?\n      </div>(?=\s*</section>)',card,re.S)
    if not footer:
        raise ValueError("Chart Builder actions anchor not found")
    toolbar=footer.group().replace('class="chart-builder-footer"','class="chart-builder-footer cb-toolbar"',1)
    toolbar=re.sub(r'<p class="hint chart-builder-hint">.*?</p>',
        '<p class="hint chart-builder-hint">Stage settings • Preview optional • Apply commits • Discard restores</p>',toolbar,count=1)
    card=card[:footer.start()]+card[footer.end():]
    card=card.replace(compact_groups,toolbar+"\n"+compact_groups,1)
    # Verify no controls or ID bindings were lost, duplicated or modified.
    if sorted(old_ids)!=sorted(re.findall(r'\bid="([^"]+)"',card)):
        raise ValueError("Chart Builder IDs changed unexpectedly")
    def strip_title(tag):
        return re.sub(r'\s+title="[^"]*"',"",tag).replace(" />","/>")
    if sorted(map(strip_title,old_controls))!=sorted(map(strip_title,re.findall(r'<(?:input|select|button)\b[^>]*>',card))):
        raise ValueError("Chart Builder controls changed unexpectedly")
    return card

def build_index(source):
    m=re.search(r'<section id="chartControlsCard"[^>]*>.*?</section>',source,re.S)
    if not m:
        raise ValueError("Chart Builder card not found")
    result=source[:m.start()]+compact(m.group())+source[m.end():]
    result,count=re.subn(r'(/static/styles\.css)(?:\?v=[^"\s]*)?(?=")',r'\g<1>?v=chart-builder-compact-1',result)
    if count!=1:
        raise ValueError("Expected one CSS asset reference")
    return result

def main():
    root=Path.cwd()
    original={p:(root/p).read_text(encoding="utf-8") if (root/p).is_file() else None for p in [INDEX,STYLE,TEST_PATH]}
    if original[INDEX] is None or original[STYLE] is None:
        raise ValueError("Run from the TaikoLab repo root.")
    flags=[MARKER in original[STYLE], "cb-workbench" in original[INDEX], original[TEST_PATH] is not None]
    if all(flags):
        print("Compact Chart Builder already applied.")
        return
    if any(flags):
        raise ValueError("Mixed or partial patch detected; nothing written.")
    updated={INDEX:build_index(original[INDEX]),STYLE:original[STYLE]+"\n"+CSS,TEST_PATH:TEST}
    compile(TEST,TEST_PATH,"exec")
    stamp=datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup=root/".taikolab_patch_backup"/f"chart-builder-compact-{stamp}"
    backup.mkdir(parents=True,exist_ok=False)
    for path in updated:
        if original[path] is not None:
            dst=backup/path
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(root/path,dst)
    (backup/"manifest.json").write_text(json.dumps({"files":list(updated),"created":[p for p in updated if original[p] is None]},indent=2),encoding="utf-8")
    written=[]
    try:
        for path,content in updated.items():
            dst=root/path
            dst.parent.mkdir(parents=True,exist_ok=True)
            written.append(path)
            dst.write_text(content,encoding="utf-8",newline="\n")
    except BaseException:
        for path in reversed(written):
            if original[path] is None:
                (root/path).unlink(missing_ok=True)
            else:
                shutil.copy2(backup/path,root/path)
        raise
    print(f"Compact Chart Builder applied. Restart TaikoLab. Backup: {backup.relative_to(root)}")

CSS = '/* TaikoLab compact Chart Builder v1 — controls only; no lane or arrangement changes. */\n#chartControlsCard { padding:8px 10px; }\n#chartControlsCard .chart-controls-header { margin:0 0 6px; }\n#chartControlsCard .cb-workbench {\n  display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1.16fr) minmax(0,1fr);\n  align-items:start; gap:7px; max-width:1580px; margin:0 auto;\n}\n#chartControlsCard .cb-column { min-width:0; display:flex; flex-direction:column; gap:7px; }\n#chartControlsCard .chart-builder-group { min-width:0; border:1px solid var(--border); background:var(--card); }\n#chartControlsCard .chart-builder-group > summary {\n  padding:6px 8px; font-size:12px; line-height:1.3;\n  color:var(--text); background:var(--surface-alt); border-color:var(--border);\n}\n#chartControlsCard .chart-builder-group[open] > summary { border-bottom:1px solid var(--border); }\n#chartControlsCard .chart-controls-grid {\n  grid-template-columns:repeat(2,minmax(0,1fr)); gap:6px 9px;\n  align-items:start; padding:7px 8px;\n}\n#chartControlsCard .ctrl-item { min-width:0; margin:0; }\n#chartControlsCard .ctrl-item > label { width:100%; min-width:0; font-size:11px; gap:3px; }\n#chartControlsCard .cb-slider-label { display:flex; align-items:baseline; justify-content:space-between; gap:4px; min-width:0; }\n#chartControlsCard .cb-slider-label > label {\n  display:block; width:auto; min-width:0; font-size:11px; line-height:1.2; color:var(--text);\n}\n#chartControlsCard .cb-value { border:1px solid var(--border); color:var(--accent); background:var(--input-bg);\n  font:600 11px/1.25 Consolas,monospace; white-space:nowrap; padding:1px 4px; }\n#chartControlsCard .ctrl-row { gap:4px; min-width:0; min-height:23px; }\n#chartControlsCard .ctrl-row input[type="range"] { min-width:0; width:0; flex:1 1 0; margin:0; accent-color:var(--accent); cursor:pointer; }\n#chartControlsCard .ctrl-row button { flex:none; font-size:10px; padding:2px 5px; min-height:20px; }\n#chartControlsCard select { min-width:0; width:100%; padding:4px 5px; min-height:25px; font-size:11px; }\n#chartControlsCard .cb-source-controls, #chartControlsCard .cb-profile-controls { grid-column:1/-1; }\n#chartControlsCard .cb-source-controls { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:4px 7px; }\n#chartControlsCard .cb-source-controls > :nth-child(1) { grid-column:1; grid-row:1; }\n#chartControlsCard .cb-source-controls > :nth-child(3) { grid-column:2; grid-row:1; }\n#chartControlsCard .cb-source-controls > :nth-child(2),\n#chartControlsCard .cb-source-controls > :nth-child(4) { grid-column:1/-1; }\n#chartControlsCard .checks-row { gap:5px 10px; flex-wrap:wrap; }\n#chartControlsCard .inline-check { font-size:11px!important; width:auto; min-width:0; gap:4px; }\n#chartControlsCard .ctrl-item > label.inline-check { width:auto; }\n#chartControlsCard .inline-check input[type="checkbox"] { margin:0; flex:none; }\n#chartControlsCard .checks-row.ctrl-item { grid-column:1/-1; padding-block:3px; }\n#chartControlsCard .cb-blend .chart-controls-grid > :first-child { grid-column:1/-1; }\n#chartControlsCard .cb-profiles .chart-controls-grid > :first-child { grid-column:1/-1; }\n#chartControlsCard .cb-profile-controls .ctrl-row select { flex:1 1 0; width:0; }\n#chartControlsCard .cb-note-legend { display:flex; gap:7px; flex-wrap:wrap; align-items:center;\n  color:var(--muted); font-size:10px; padding:6px 8px 0; }\n#chartControlsCard .cb-note-legend > span { display:inline-flex; gap:3px; align-items:center; }\n#chartControlsCard .cb-patterns { display:flex; flex-wrap:wrap; gap:3px 5px; margin:3px 0; }\n#chartControlsCard .cb-pattern { display:inline-grid; grid-template-columns:repeat(8,7px); align-items:center;\n  justify-items:center; gap:3px; width:max-content; border:1px solid var(--border); background:var(--input-bg); padding:4px 3px; }\n#chartControlsCard .cb-hit { display:inline-block; border-radius:50%; width:7px; height:7px; box-sizing:border-box; }\n#chartControlsCard .cb-d { background:#e65b39; border:1px solid #ffad96; }\n#chartControlsCard .cb-k { background:#50a3e6; border:1px solid #a8dbff; }\n#chartControlsCard .cb-rest { background:#777; height:3px; width:3px; }\n#chartControlsCard .cb-patterns:has(.cb-pattern:nth-child(3)) { display:grid; grid-template-columns:repeat(auto-fit,minmax(84px,1fr)); }\n#chartControlsCard .cb-patterns:has(.cb-pattern:nth-child(3)) .cb-pattern { max-width:100%; }\n#chartControlsCard .cb-toolbar { display:flex; flex-wrap:wrap; align-items:center; gap:5px 8px;\n  max-width:1580px; margin:0 auto 7px; padding:6px 0; border:0; border-bottom:1px solid var(--border); }\n#chartControlsCard .cb-toolbar .chart-builder-status { padding:5px 7px; font-size:11px; flex:1 1 160px; border-color:var(--border); }\n#chartControlsCard .cb-toolbar .chart-builder-status.pending { border-color:#cda24d; }\n#chartControlsCard .cb-toolbar .chart-builder-hint { flex:1 0 100%; font-size:10px; }\n#chartControlsCard .cb-toolbar .chart-builder-actions { flex:0 1 auto; gap:4px; justify-content:flex-start; }\n#chartControlsCard .cb-toolbar .chart-builder-actions > label { flex-direction:row; gap:4px; font-size:11px; }\n#chartControlsCard .cb-toolbar .chart-builder-actions label select { width:auto; }\n#chartControlsCard .cb-toolbar .chart-builder-actions button { font-size:11px; padding:5px 7px; white-space:nowrap; }\n#chartControlsCard .cb-toolbar #btnRebuildWholeChart { border-color:#e65b30; }\n#chartControlsCard :is(button,select,input,summary):focus-visible { outline:2px solid var(--accent); outline-offset:1px; }\n@media (max-width:1120px) {\n  #chartControlsCard .cb-workbench { grid-template-columns:repeat(2,minmax(0,1fr)); }\n  #chartControlsCard .cb-column:last-child { grid-column:1/-1; display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); align-items:start; }\n}\n@media (max-width:680px) {\n  #chartControlsCard .cb-workbench, #chartControlsCard .cb-column:last-child { grid-template-columns:minmax(0,1fr); }\n  #chartControlsCard .cb-column:last-child { display:flex; }\n}\n@media (max-width:420px) {\n  #chartControlsCard .chart-controls-grid, #chartControlsCard .cb-source-controls { grid-template-columns:minmax(0,1fr); }\n  #chartControlsCard .cb-source-controls > :nth-child(n) { grid-row:auto; grid-column:1; }\n}\n'
TEST = 'from pathlib import Path\nimport re\nfrom html.parser import HTMLParser\n\nROOT = Path(__file__).resolve().parents[1]\nSTATIC = ROOT / "src/taikolab/ui/static"\n\nclass ChartBuilder(HTMLParser):\n    def __init__(self):\n        super().__init__()\n        self.ids = {}\n        self.controls = []\n        self.labels = set()\n    def handle_starttag(self, tag, attrs):\n        attrs = dict(attrs)\n        ident = attrs.get("id")\n        if ident:\n            assert ident not in self.ids, f"duplicate id {ident}"\n            self.ids[ident] = attrs\n        if tag in ("button", "select", "input"):\n            self.controls.append((tag, attrs))\n        if tag == "label" and "for" in attrs:\n            self.labels.add(attrs["for"])\n\ndef _read():\n    index = (STATIC / "index.html").read_text(encoding="utf-8")\n    card = re.search(r\'<section id="chartControlsCard"[^>]*>.*?</section>\',index,re.S).group()\n    parser = ChartBuilder()\n    parser.feed(card)\n    return card, parser\n\ndef test_compact_builder_all_controls_have_tooltips():\n    _, parser = _read()\n    assert len(parser.controls) >= 50\n    assert all(attrs.get("title") for _, attrs in parser.controls)\n    sliders = [attrs["id"] for tag, attrs in parser.controls if attrs.get("type") == "range"]\n    assert len(sliders) == 21\n    assert set(sliders) == parser.labels\n\ndef test_compact_builder_preserves_actions_and_defaults():\n    card, parser = _read()\n    for key in ("btnPreviewChartBuilder","btnDiscardChartBuilder","btnRebuildWholeChart",\n                "btnExpandChartGroups","btnCollapseChartGroups","sliderProfileSelect",\n                "btnSaveSliderProfile","btnDeleteSliderProfile","ctrlCoursePolicy","ctrlHonorSectionSources"):\n        assert key in parser.ids\n    assert "checked" not in parser.ids["chkChartBuilderLive"]\n    assert "disabled" in parser.ids["btnPreviewChartBuilder"]\n    assert "disabled" in parser.ids["btnDiscardChartBuilder"]\n    assert card.index(\'id="btnRebuildWholeChart"\') < card.index(\'class="chart-builder-groups cb-workbench"\')\n    assert card.count(\'<details class="chart-builder-group cb-\') == 6\n\ndef test_compact_builder_patterns_and_responsiveness():\n    card, _ = _read()\n    css = (STATIC / "styles.css").read_text(encoding="utf-8")\n    assert card.count(\'class="cb-pattern"\') == 8\n    assert \'class="cb-note-legend"\' in card\n    assert \'TaikoLab compact Chart Builder v1\' in css\n    assert \'#chartControlsCard .cb-workbench\' in css\n    assert \'@media (max-width:1120px)\' in css\n'

if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError) as exc:
        print(f"{exc}. Nothing written or changes rolled back.",file=sys.stderr)
        raise SystemExit(1)
