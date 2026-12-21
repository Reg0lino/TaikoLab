"""Mirror Customizer tooltips in Auto Builder, and scope native exit hints to open matrix."""
from pathlib import Path
from datetime import datetime
import html
import json
import re
import shutil
import sys

STATIC = "src/taikolab/ui/static/"
WIZARD = STATIC+"wizard.html"
EDITOR = STATIC+"index.html"
DESKTOP = "src/taikolab/ui/desktop.py"
BRIDGE = STATIC+"native-matrix-state.js"
TEST = "tests/test_safe_close_ui.py"
TIPS = {
    "themeSelect": "Change the application's appearance, not chart colors or timing.",
    "ingestModeSelect": "Fast CPU: standard HPSS-based analysis. Balanced GPU: separate selected anchor passages. Full GPU: separate full-song stems, with additional compute and storage. GPU modes require the ML edition.",
    "demucsModelSelect": "Stem separation model for GPU modes. htdemucs: standard hybrid model. mdx_q: quantized MDX alternative. No effect on CPU-only analysis.",
    "metaSuggestionsSelect": "Choose a metadata lookup result to fill song information. Does not select or replace the audio file.",
    "scenePresetSelect": "Choose the YataiDON scene preset written to the chart. Auto / None leaves no explicit scene preference. Does not affect note placement.",
    "sliderProfileSelect": "Choose a built-in or saved set of arrangement settings, then click Load to populate the controls.",
    "blendStyleSelect": "Simultaneous: layer permitted sources. Alternating 2/4-bar: rotate sources every two/four bars. Adaptive: follow phrase context. Source policy still applies.",
    "leadSourceSelect": "Auto: choose a lead from the allowed sources. Vocals, Drums or Instruments: favor that source when alternating or using adaptive phrasing.",
    "tripleStyleSelect": "Pockets: isolated accents in eligible gaps. Full-measure: recurring rhythmic motifs. Hybrid: both. Universal: extend phrasing to eligible repeating beats. Does not change meter.",
    "phraseCadenceSelect": "Classic: four-bar phrasing. Turnaround: compact bar-4/8 fills. Escalation: build from bar 2 to bar 4. Call/response: eight-bar exchange. Asymmetric: staggered phrases.",
    "quietBehaviorSelect": "One downbeat: keep a single anchor note in an eligible quiet passage. Leave empty: avoid chart notes there. Does not trim the audio or move barlines.",
    "rideModeSelect": "Solo & Phrase Accents: selective ride hits as Ka. Full Ride as Ka: include eligible ride hits. Ignore Ride: omit ride contribution. Other drum sources remain available.",
    "chkSelectivePhrase": "Alternate sources in eligible verses and breaks while keeping choruses layered. Strict source limits still apply.",
    "chkBigNotes": "Allow stronger accents to become big Don or big Ka. The Big-Note Threshold controls eligibility.",
    "chkFoldBlasts": "Allow dense blast-beat passages to become rolls instead of individual hits.",
    "chkAutoSection": "Automatically divide the song into sections using available analysis and score hints. Sections remain editable in the Customization Console.",
    "chkAppendVersion": "Append the entered tag to the displayed song title. Useful for comparing chart versions.",
    "btnLoadProfile": "Load the selected profile into the controls. Does not start a build.",
    "btnSaveProfile": "Save the current arrangement controls as a reusable named profile.",
    "btnDeleteProfile": "Delete the selected saved profile, not the song or chart.",
    "btnResetAllStudio": "Restore the default chart control settings. Does not change the staged source files.",
}
OPTION_TIPS = {
    "ingestModeSelect": {
        "cpu_hpss":"Use standard CPU HPSS and drum analysis.",
        "gpu_anchors":"Use GPU stem separation on selected anchor passages.",
        "gpu_full":"Use GPU separation for the full recording; higher resource cost.",
    },
    "demucsModelSelect": {
        "htdemucs":"Standard hybrid Demucs model.",
        "mdx_q":"Quantized MDX variant.",
    },
    "blendStyleSelect": {
        "simultaneous":"Layer permitted rhythm sources together.",
        "alt_2bar":"Alternate permitted lead sources in two-bar phrases.",
        "alt_4bar":"Alternate permitted lead sources in four-bar phrases.",
        "adaptive":"Choose phrasing based on section and phrase context.",
    },
    "leadSourceSelect":{
        "auto":"Select a lead automatically from allowed sources.",
        "vocals":"Favor vocal rhythm as lead where permitted.",
        "drums":"Favor drum rhythm as lead where permitted.",
        "instruments":"Favor instrument rhythm as lead where permitted.",
    },
    "tripleStyleSelect":{
        "pockets":"Generate isolated groove accents in eligible pockets.",
        "full_phrases":"Generate full-measure rhythmic motifs.",
        "hybrid":"Allow both full-measure motifs and isolated accents.",
        "universal":"Allow generation in eligible repeating beats more broadly.",
    },
    "phraseCadenceSelect":{
        "classic_4bar":"Classic four-bar phrase structure.",
        "turnaround":"Compact turnarounds near bars 4 and 8.",
        "escalate_4bar":"Build intensity toward the fourth bar.",
        "call_resp_8bar":"Eight-bar call and response.",
        "asymmetric":"Stagger phrase placement rather than enforcing symmetric repetition.",
    },
    "quietBehaviorSelect":{
        "downbeat":"Allow a single downbeat note in eligible quiet passages.",
        "empty":"Leave eligible quiet passages without notes.",
    },
    "rideModeSelect":{
        "accents_and_solo":"Select ride hits in solos and phrase accents.",
        "full_kat":"Include eligible ride hits as Ka notes.",
        "ignore":"Do not use ride cymbal contribution.",
    },
}
FOLLOW = {
    "auto":"Let the arrangement choose rhythm sources automatically.",
    "drums":"Follow drum rhythm.",
    "hybrid":"Follow drums and instruments.",
    "drums_vocals":"Follow drums and vocal rhythm.",
    "vocals_guitar":"Follow vocal and instrument rhythm.",
    "all_balanced":"Allow drums, vocals and instruments.",
    "vocals":"Follow vocal rhythm.",
    "guitar":"Follow instrument rhythm.",
}
POLICY = {
    "strict":"Use only explicitly selected sources; do not fill gaps with unselected sources.",
    "preferred":"Favor selected sources; allow fallback in empty bars.",
    "automatic":"Select sources according to section context.",
    "":"Legacy: retain existing arrangement behavior.",
}
SOURCE_TIPS={"drums":"Include drum rhythm in this course's source selection.",
             "vocals":"Include vocal rhythm in this course's source selection.",
             "guitar":"Include instrument rhythm in this course's source selection."}
for difficulty in ("Easy","Normal","Hard","Oni"):
    follow="follow"+difficulty+"Select"
    policy="policy"+difficulty+"Select"
    TIPS[follow]=f"{difficulty}: choose the rhythm sources for this course. Drums, vocals, instruments or combinations. Use Strict with a specific selection for no unselected-source fallback."
    TIPS[policy]=f"{difficulty}: Strict = selected sources only. Preferred = allow fallback in empty bars. Automatic = section-aware source selection."
    OPTION_TIPS[follow]=FOLLOW
    OPTION_TIPS[policy]=POLICY

def title(tag, description):
    escaped=html.escape(description,quote=True)
    if re.search(r'\stitle="[^"]*"',tag):
        return re.sub(r'\stitle="[^"]*"',lambda _:f' title="{escaped}"',tag,count=1)
    if tag.endswith("/>"):
        return tag[:-2].rstrip()+f' title="{escaped}" />'
    return tag[:-1]+f' title="{escaped}">'

def field(tag, key):
    m=re.search(r'\b'+re.escape(key)+r'="([^"]*)"',tag)
    return html.unescape(m.group(1)) if m else None

def wizard_tooltips(source):
    found=set()
    def select(m):
        opening,contents=m.group(1),m.group(2)
        ident=field(opening,"id")
        if ident not in TIPS:
            return m.group()
        found.add(ident)
        options=OPTION_TIPS.get(ident,{})
        def option(om):
            tag=om.group()
            desc=options.get(field(tag,"value"))
            return title(tag,desc) if desc else tag
        return title(opening,TIPS[ident])+re.sub(r'<option\b[^>]*>',option,contents)+"</select>"
    result=re.sub(r'(<select\b[^>]*>)(.*?)</select>',select,source,flags=re.S)
    required={"blendStyleSelect","leadSourceSelect","tripleStyleSelect","phraseCadenceSelect","quietBehaviorSelect","rideModeSelect"}
    required.update(k for k in TIPS if k.startswith(("follow","policy")))
    if not required<=found:
        raise ValueError(f"Missing expected dropdowns: {sorted(required-found)}")
    def other(m):
        tag=m.group()
        ident=field(tag,"id")
        data_source=field(tag,"data-rhythm-source")
        description=TIPS.get(ident) or SOURCE_TIPS.get(data_source)
        if description is None and field(tag,"data-reset") is not None:
            description="Restore this slider's default. Applies to the next build."
        return title(tag,description) if description else tag
    result=re.sub(r'<(?:input|button)\b[^>]*>',other,result)
    # Validate that no IDs, values, option labels, defaults, or other markup were altered.
    def without_titles(s):
        s=re.sub(r'\stitle="[^"]*"', "",s)
        return re.sub(r'\s*/>',' />',s)
    if without_titles(source)!=without_titles(result):
        raise ValueError("Tooltip edit unexpectedly changed unrelated markup")
    return result

def replace_once(text,old,new):
    if text.count(old)!=1:
        raise ValueError(f"Expected one match for {old[:100]!r}, found {text.count(old)}")
    return text.replace(old,new,1)

def append_bridge_tag(text):
    tag='  <script src="/static/native-matrix-state.js?v=1"></script>\n'
    return replace_once(text,"</body>",tag+"</body>")

def desktop_update(text):
    text=replace_once(text,'    webview.navigate(base_url)\n','''    matrix_open = False

    def set_matrix_open_from_page(resolve: Callable[..., None], is_open: bool) -> None:
        nonlocal matrix_open
        matrix_open = is_open is True
        resolve({"ok": True})

    webview.bindjs("taikolabSetMatrixOpen", set_matrix_open_from_page, is_async_return=True)
    webview.navigate(base_url)
''')
    text=replace_once(text,'''        if not messagebox.askyesno(
            "Exit TaikoLab?",
            "Close the entire program? Unsaved edits or in-progress builds may be lost.\\n\\n"
            "To close only the Section Matrix, choose No and use the red Close Matrix button.",
''','''        message = "Close the entire program? Unsaved edits or in-progress builds may be lost."
        if matrix_open:
            message += "\\n\\nTo close only the Section Matrix, choose No and use the red Close Matrix button."
        if not messagebox.askyesno(
            "Exit TaikoLab?",
            message,
''')
    return text
JS = '''// Report matrix visibility to the native exit prompt, without changing chart state.
(() => {
  const modal = document.getElementById("sectionMatrixModal");
  let last = null;
  function report(open, force = false) {
    if (typeof window.taikolabSetMatrixOpen !== "function") return;
    if (!force && last === open) return;
    last = open;
    try {
      Promise.resolve(window.taikolabSetMatrixOpen(open)).catch(() => { last = null; });
    } catch (_) { last = null; }
  }
  const sync = () => report(Boolean(modal && !modal.classList.contains("hidden")));
  if (modal) new MutationObserver(sync).observe(modal, {attributes: true, attributeFilter: ["class"]});
  // Also clear state on Auto Builder entry and editor navigation.
  sync();
  window.addEventListener("pageshow", () => report(Boolean(modal && !modal.classList.contains("hidden")), true));
  window.addEventListener("pagehide", () => report(false, true));
})();
'''
def test_update(text):
    text=replace_once(text,'def _exercise_native_close(answer):','def _exercise_native_close(answer, matrix_open=False):')
    text=replace_once(text,'        assert "Unsaved" in args[1]','        assert "Unsaved" in args[1]\n        assert ("Section Matrix" in args[1]) == matrix_open')
    text=replace_once(text,'    scope = {\n        "root": root,','    scope = {\n        "matrix_open": matrix_open,\n        "root": root,')
    return text+'''

def test_native_exit_mentions_matrix_only_when_open():
    assert _exercise_native_close(False, matrix_open=True) == ["prompt"]
    assert _exercise_native_close(False, matrix_open=False) == ["prompt"]
'''

def main():
    root=Path.cwd()
    paths=[WIZARD,EDITOR,DESKTOP,BRIDGE,TEST]
    old={p:(root/p).read_text(encoding="utf-8") if (root/p).is_file() else None for p in paths}
    flags=[old[BRIDGE] is not None, "native-matrix-state.js" in (old[WIZARD] or ""),
           "native-matrix-state.js" in (old[EDITOR] or ""), "taikolabSetMatrixOpen" in (old[DESKTOP] or "")]
    if all(flags):
        print("Wizard tooltips and context-aware exit already applied.")
        return
    if any(flags):
        raise ValueError("Mixed patch state; nothing written.")
    if any(old[p] is None for p in (WIZARD,EDITOR,DESKTOP,TEST)):
        raise ValueError("Run from the TaikoLab root after Safe Close patch.")
    updated={WIZARD:append_bridge_tag(wizard_tooltips(old[WIZARD])),
             EDITOR:append_bridge_tag(old[EDITOR]),DESKTOP:desktop_update(old[DESKTOP]),
             BRIDGE:JS,TEST:test_update(old[TEST])}
    for p in (DESKTOP,TEST):
        compile(updated[p],p,"exec")
    backup=root/".taikolab_patch_backup"/("wizard-tooltips-exit-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    backup.mkdir(parents=True,exist_ok=False)
    for p in updated:
        if old[p] is not None:
            dest=backup/p
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(root/p,dest)
    (backup/"manifest.json").write_text(json.dumps({"files":list(updated),"created":[p for p in updated if old[p] is None]},indent=2),encoding="utf-8")
    written=[]
    try:
        for p,s in updated.items():
            written.append(p)
            (root/p).write_text(s,encoding="utf-8",newline="\n")
    except BaseException:
        for p in reversed(written):
            if old[p] is None: (root/p).unlink(missing_ok=True)
            else: shutil.copy2(backup/p,root/p)
        raise
    print(f"Wizard tooltips and context-aware exit applied. Restart TaikoLab. Backup: {backup.relative_to(root)}")

if __name__=="__main__":
    try: main()
    except (ValueError,OSError) as exc:
        print(exc,file=sys.stderr)
        raise SystemExit(1)
