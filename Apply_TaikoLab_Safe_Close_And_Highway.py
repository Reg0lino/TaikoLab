"""TaikoLab: safe native exit, matrix-only close, dark highway.
Run from the TaikoLab repository root after the Console Workbench patch.
Validates exact source anchors and backs up files before writing.
"""
from pathlib import Path
from datetime import datetime
import json, re, shutil, sys

OPERATIONS = {'src/taikolab/ui/desktop.py': [['import tkinter as tk\n', 'import tkinter as tk\nfrom tkinter import messagebox\n'], ['    def on_closing() -> None:\n        try:', '    def on_closing() -> None:\n        # Destroying WebView directly bypasses its JavaScript beforeunload handler.\n        # Do not depend on a browser dirty-state notification arriving in time.\n        if not messagebox.askyesno(\n            "Exit TaikoLab?",\n            "Close the entire program? Unsaved edits or in-progress builds may be lost.\\n\\n"\n            "To close only the Section Matrix, choose No and use the red Close Matrix button.",\n            parent=root,\n            default=messagebox.NO,\n            icon=messagebox.WARNING,\n        ):\n            return\n        try:']], 'src/taikolab/ui/static/app.js': [['  ctx.clearRect(0, 0, W, H);\n  ctx.fillStyle = "#161a22";\n  ctx.fillRect(0, 32, W, H - 48);\n  ctx.fillStyle = "#121720";\n  ctx.fillRect(0, ghostY - 28, W, H - ghostY + 4);\n  ctx.strokeStyle = "#2a303d";', '  const blackHighway = document.body.dataset.theme === "taiko-dark";\n  ctx.clearRect(0, 0, W, H);\n  ctx.fillStyle = blackHighway ? "#111111" : "#161a22";\n  ctx.fillRect(0, 32, W, H - 48);\n  ctx.fillStyle = blackHighway ? "#090909" : "#121720";\n  ctx.fillRect(0, ghostY - 28, W, H - ghostY + 4);\n  ctx.strokeStyle = blackHighway ? "#303030" : "#2a303d";'], ['  ctx.strokeStyle = state.tapArmed ? "#e12d39" : "#5a657d";', '  ctx.strokeStyle = state.tapArmed ? "#e12d39" : (blackHighway ? "#676767" : "#5a657d");'], ['            ctx.strokeStyle = isBeat ? "#2b3342" : "#1c222e";', '            ctx.strokeStyle = blackHighway ? (isBeat ? "#343434" : "#202020") : (isBeat ? "#2b3342" : "#1c222e");'], ['            ctx.strokeStyle = "#2b3342";', '            ctx.strokeStyle = blackHighway ? "#343434" : "#2b3342";'], ['              : "#3a4254";', '              : (blackHighway ? "#4c4c4c" : "#3a4254");'], ['      ctx.fillStyle = "#101319";', '      ctx.fillStyle = blackHighway ? "#101010" : "#101319";'], ['function hasEdits() {\n  if (chartBuilderDraft) return true;', 'function hasPendingMatrixEdits() {\n  const modal = document.getElementById("sectionMatrixModal");\n  return Boolean(modal && !modal.classList.contains("hidden") &&\n    modal.querySelector(\'#sectionMatrixBody tr[data-dirty="1"]\'));\n}\nfunction markMatrixRowsApplied() {\n  document.querySelectorAll(\'#sectionMatrixBody tr[data-dirty="1"]\').forEach(row => {\n    row.dataset.dirty = "0";\n    row.dataset.sourceDirty = "0";\n    row.classList.remove("matrix-row-dirty");\n  });\n}\nfunction hasEdits() {\n  if (chartBuilderDraft || hasPendingMatrixEdits()) return true;'], ['      el.addEventListener("change", markDirty);', '      el.addEventListener("change", markDirty);\n      if (el instanceof HTMLInputElement && el.type === "number") el.addEventListener("input", markDirty);'], ['document.getElementById("btnCloseSectionMatrix").addEventListener("click", () => {\n  document.getElementById("sectionMatrixModal").classList.add("hidden");\n});', 'let matrixClosePending = false;\nasync function closeSectionMatrix() {\n  if (matrixClosePending || matrixModal.classList.contains("hidden")) return;\n  if (state.rebuildInFlight) {\n    showToast("Wait for the chart rebuild to finish before closing the matrix.");\n    return;\n  }\n  matrixClosePending = true;\n  try {\n    if (hasPendingMatrixEdits()) {\n      const answer = await labDialog("Unapplied Section Matrix edits",\n        "These changes have not been applied to the chart. Close the matrix and discard them?",\n        [["cancel","Keep editing"],["discard","Discard and close","btn-danger"]]);\n      if (answer !== "discard") return;\n      markMatrixRowsApplied();\n    }\n    matrixModal.classList.add("hidden");\n    document.getElementById("btnOpenSectionMatrix")?.focus({preventScroll:true});\n  } finally {\n    matrixClosePending = false;\n  }\n}\ndocument.getElementById("btnCloseSectionMatrix").addEventListener("click", closeSectionMatrix);'], ['window.addEventListener("keydown", (e) => {\n  if (e.target?.closest?.(".lab-overlay")) return;\n  if (e.code === "Space" && !isTextInputElement(e.target)) {', 'window.addEventListener("keydown", (e) => {\n  if (e.target?.closest?.(".lab-overlay")) return;\n  if (!document.getElementById("sectionMatrixModal").classList.contains("hidden")) {\n    // The modal owns keyboard focus. Never route keys to note editing or playback.\n    if (e.code === "Escape" && document.getElementById("saveAsModal").classList.contains("hidden") &&\n        !document.querySelector(".lab-overlay")) {\n      e.preventDefault();\n      e.stopImmediatePropagation();\n      void closeSectionMatrix();\n    }\n    return;\n  }\n  if (e.code === "Space" && !isTextInputElement(e.target)) {'], ['window.addEventListener("keyup", (e) => {\n  if (e.code === "Space" && !isTextInputElement(e.target)) {', 'window.addEventListener("keyup", (e) => {\n  if (!document.getElementById("sectionMatrixModal").classList.contains("hidden")) return;\n  if (e.code === "Space" && !isTextInputElement(e.target)) {'], ['  renderSectionMatrixModal();\n  document.getElementById("sectionMatrixModal").classList.remove("hidden");\n});', '  renderSectionMatrixModal();\n  document.getElementById("sectionMatrixModal").classList.remove("hidden");\n  document.getElementById("btnCloseSectionMatrix").focus({preventScroll:true});\n});'], ['  const changed = applySectionMatrixToOverrides();\n  if (changed < 0) return;\n  state.editSeq += 1;\n  await rebuildChart(false);\n  populateInspector();\n  renderSectionList();\n  showToast(changed > 0 ? `Applied ${changed} modified section(s) to preview` : "Preview refreshed");', '  const changed = applySectionMatrixToOverrides();\n  if (changed < 0) return;\n  // The edited rows now live in state.data.overrides, not only in matrix controls.\n  // They remain unsaved at the editor checkpoint even if the rebuild needs retrying.\n  markMatrixRowsApplied();\n  state.editSeq += 1;\n  await rebuildChart(false);\n  populateInspector();\n  renderSectionList();\n  showToast(changed > 0 ? `Applied ${changed} modified section(s) to preview` : "Preview refreshed");']], 'src/taikolab/ui/static/index.html': [['<button type="button" id="btnCloseSectionMatrix">Close</button>', '<button type="button" id="btnCloseSectionMatrix" title="Close the Section Matrix only (Esc). Does not exit TaikoLab.">✕ Close Matrix</button>']]}
CSS = '\n/* Safe Close: conspicuous local matrix action, independent of OS window close. */\n.editor-page #btnCloseSectionMatrix {\n  background:#e21c32 !important;\n  color:#fff !important;\n  border:1px solid #ff6572 !important;\n  font-weight:800;\n  padding:7px 12px;\n  border-radius:0 !important;\n}\n.editor-page #btnCloseSectionMatrix:hover:not(:disabled) { background:#ff3045 !important; }\n.editor-page #btnCloseSectionMatrix:focus-visible { outline:2px solid #fff; outline-offset:2px; }\n'
TEST = '"""Regression tests for native close guard and matrix-only dismissal."""\nimport ast\nfrom pathlib import Path\nfrom types import SimpleNamespace\n\nROOT = Path(__file__).resolve().parents[1]\nUI = ROOT / "src/taikolab/ui"\nSTATIC = UI / "static"\n\ndef _exercise_native_close(answer):\n    tree = ast.parse((UI / "desktop.py").read_text(encoding="utf-8"))\n    handler = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "on_closing")\n    events = []\n    root = SimpleNamespace(destroy=lambda: events.append("destroy root"))\n    def ask(*args, **kwargs):\n        assert kwargs["parent"] is root\n        assert kwargs["default"] == "no"\n        assert kwargs["icon"] == "warning"\n        assert "Unsaved" in args[1]\n        events.append("prompt")\n        return answer\n    scope = {\n        "root": root,\n        "messagebox": SimpleNamespace(askyesno=ask, NO="no", WARNING="warning"),\n        "server": SimpleNamespace(stop=lambda: events.append("stop server")),\n        "webview": SimpleNamespace(destroy_webview=lambda: events.append("destroy webview")),\n    }\n    exec(compile(ast.Module(body=[handler], type_ignores=[]), "<close handler>", "exec"), scope)\n    scope["on_closing"]()\n    return events\n\ndef test_native_close_cancel_keeps_window_and_server():\n    assert _exercise_native_close(False) == ["prompt"]\n\ndef test_native_close_confirm_shuts_down():\n    assert _exercise_native_close(True) == ["prompt", "destroy webview", "stop server", "destroy root"]\n\ndef test_matrix_close_is_local_and_guards_unapplied_rows():\n    js = (STATIC / "app.js").read_text(encoding="utf-8")\n    close = js.split("async function closeSectionMatrix() {", 1)[1].split(\'document.getElementById("btnCloseSectionMatrix").addEventListener\', 1)[0]\n    assert "hasPendingMatrixEdits()" in close\n    assert \'answer !== "discard"\' in close\n    assert \'matrixModal.classList.add("hidden")\' in close\n    assert "window.close" not in close\n    assert "chartBuilderDraft || hasPendingMatrixEdits()" in js\n    assert \'el.addEventListener("input", markDirty)\' in js\n\ndef test_matrix_close_and_highway_visuals():\n    html = (STATIC / "index.html").read_text(encoding="utf-8")\n    css = (STATIC / "styles.css").read_text(encoding="utf-8")\n    js = (STATIC / "app.js").read_text(encoding="utf-8")\n    assert \'✕ Close Matrix\' in html\n    assert \'#btnCloseSectionMatrix\' in css and \'#e21c32\' in css\n    assert \'blackHighway = document.body.dataset.theme === "taiko-dark"\' in js\n    assert \'blackHighway ? "#111111"\' in js\n    assert \'blackHighway ? "#090909"\' in js\n'

STATIC = "src/taikolab/ui/static/"
STYLE = STATIC + "styles.css"
EDITOR_HTML = STATIC + "index.html"
TEST_PATH = "tests/test_safe_close_ui.py"
MARKERS = {
    STATIC+"app.js": "async function closeSectionMatrix()",
    STYLE: "Safe Close: conspicuous local matrix action",
    EDITOR_HTML: "✕ Close Matrix",
    "src/taikolab/ui/desktop.py": "Exit TaikoLab?",
    TEST_PATH: "test_native_close_cancel_keeps_window_and_server",
}

def cache_bump(content, asset):
    pattern = r'(/static/'+re.escape(asset)+r')(?:\?v=[^"\s]*)?(?=")'
    result, count = re.subn(pattern, r'\g<1>?v=safe-close-1', content)
    if count != 1:
        raise ValueError(f"Expected exactly one reference to {asset}; found {count}")
    return result

def main():
    root = Path.cwd()
    if not (root / EDITOR_HTML).is_file():
        raise ValueError("Run in the TaikoLab repository root.")
    original = {}
    for path in MARKERS:
        p = root/path
        original[path] = p.read_text(encoding="utf-8") if p.is_file() else None
    present = [path for path,marker in MARKERS.items() if marker in (original[path] or "")]
    if len(present)==len(MARKERS):
        print("Safe Close and Highway already applied.")
        return
    if present:
        raise ValueError(f"Partial/mixed patch detected: {present}. Nothing written.")
    if original[TEST_PATH] is not None:
        raise ValueError(f"Refusing to overwrite existing {TEST_PATH}")
    updated = {}
    for path, edits in OPERATIONS.items():
        text = original[path]
        if text is None:
            raise ValueError(f"Missing {path}")
        for old,new in edits:
            count=text.count(old)
            if count!=1:
                raise ValueError(f"Unexpected source at {path}: {old[:130]!r} (matches={count}). Nothing written.")
            text=text.replace(old,new,1)
        updated[path]=text
    updated[STYLE]=original[STYLE]+"\n"+CSS
    updated[EDITOR_HTML]=cache_bump(cache_bump(updated[EDITOR_HTML],"styles.css"),"app.js")
    updated[TEST_PATH]=TEST
    for path,text in updated.items():
        if path.endswith(".py"):
            compile(text,path,"exec")
    assert all(marker in updated[path] for path,marker in MARKERS.items())
    stamp=datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup=root/".taikolab_patch_backup"/f"safe-close-highway-{stamp}"
    backup.mkdir(parents=True,exist_ok=False)
    for path in updated:
        if original[path] is not None:
            dest=backup/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(root/path,dest)
    (backup/"manifest.json").write_text(json.dumps({"files":list(updated),"created":[p for p in updated if original[p] is None]},indent=2),encoding="utf-8")
    written=[]
    try:
        for path,text in updated.items():
            p=root/path
            p.parent.mkdir(parents=True,exist_ok=True)
            written.append(path)
            p.write_text(text,encoding="utf-8",newline="\n")
    except BaseException:
        for path in reversed(written):
            if original[path] is None:
                (root/path).unlink(missing_ok=True)
            else:
                shutil.copy2(backup/path,root/path)
        raise
    print(f"Safe Close and Highway applied ({len(updated)} files). Restart TaikoLab.")
    print(f"Backup: {backup.relative_to(root)}")

if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError) as exc:
        print(exc,file=sys.stderr)
        raise SystemExit(1)
