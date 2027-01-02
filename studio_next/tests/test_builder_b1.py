"""Studio B1: CPU-only analysis and builder control placement contracts."""
import ast
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
PACKAGE=ROOT/"src/taikolab"
STATIC=PACKAGE/"ui/static"

class Markup(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.ids=Counter()
        self.panes={}
        self.pane=None
        self.sections=[]
        self.feed(text)
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag=="section":
            self.sections.append(self.pane)
            if attrs.get("role")=="tabpanel":
                self.pane=attrs["id"]
        id_=attrs.get("id")
        if id_:
            self.ids[id_]+=1
            self.panes[id_]=self.pane
    def handle_endtag(self, tag):
        if tag=="section" and self.sections:
            self.pane=self.sections.pop()

class BuilderB1Tests(unittest.TestCase):
    def test_tabs_and_existing_controls(self):
        current=Markup((STATIC/"wizard.html").read_text(encoding="utf-8"))
        original=Markup((ROOT.parent/"src/taikolab/ui/static/wizard.html").read_text(encoding="utf-8"))
        self.assertEqual(set(original.ids)-set(current.ids),{"mlPipelineOptions","ingestModeSelect","demucsModelSelect","standardPipelineNotice"})
        self.assertTrue(all(v==1 for v in current.ids.values()))
        for id_,pane in {
            "audioPathInput":None, "midiPathInput":None, "alignmentEngineSelect":"sources",
            "chkReuseAlignmentCache":"sources","midiRoleWeights":"sources","followOniSelect":"sources",
            "leadSourceSelect":"sources","advancedPlayability":"courses","chkIncludeUra":"courses",
            "tripleStyleSelect":"sources","chkSelectivePhrase":"sources",
            "highwaySpeedInput":"courses","midiRoutingDevelopment":"courses",
            "midiRoutingSustain":"courses","tripleRampInput":"sources",
            "studioNpsRow":"courses","studioGapRow":"courses",
            "studioAudioFillRolls":"courses","studioVocalPriority":"sources",
            "hihatModeSelect":"courses","rideModeSelect":"courses","donKatBalanceInput":"courses",
            "quietBehaviorSelect":"sources","quietThreshInput":"sources","midiRoutingPhrasing":"sources",
            "SourceBalloonShareInput":"courses","kusudamaInput":"courses","CymbalKaInput":"courses",
            "patternPocketsSelect":"courses","streamRateSelect":"courses",
        }.items():
            self.assertEqual(current.panes[id_],f"studio-pane-{pane}" if pane else None,id_)
    def test_compact_ui_contract(self):
        page=(STATIC/"wizard.html").read_text(encoding="utf-8")
        self.assertEqual(page.count('role="tab"'),2)
        self.assertNotIn('studio-pane-alignment',page)
        self.assertNotIn('studio-pane-expression',page)
        self.assertNotIn('studio-vocab',page)
        self.assertEqual(page.count('class="studio-inline-pattern"'),4)
        self.assertEqual(page.count('data-studio-hori="true"'),2)
        self.assertIn('Sources &amp; Arrangement',page)
        js=(STATIC/"studio-builder.js").read_text(encoding="utf-8")
        self.assertIn('destination.append(field)',js)
        self.assertIn('moves.length === 10',js)
        self.assertEqual((STATIC/"playability.js").read_bytes(),(ROOT.parent/"src/taikolab/ui/static/playability.js").read_bytes())
        self.assertLess(page.index('src="/static/playability.js'),page.index('src="/static/studio-builder.js'))
        self.assertLess(page.index('src="/static/studio-builder.js'),page.index('src="/static/wizard.js'))
    def test_unified_builder_explains_control_interactions(self):
        class Tips(HTMLParser):
            def __init__(self, markup):
                super().__init__();self.tips={};self.feed(markup)
            def handle_starttag(self, tag, attrs):
                attrs=dict(attrs)
                if attrs.get("id") and attrs.get("title"):
                    self.tips[attrs["id"]]=attrs["title"]
        tips=Tips((STATIC/"wizard.html").read_text(encoding="utf-8")).tips
        for id_,term in {
            "studioSourceFidelity":"Develop",
            "midiRoutingDevelopment":"selected pattern families",
            "midiRoutingSustain":"Independent",
            "SourceBalloonShareInput":"Does not create rolls",
            "studioVocalPriority":"simultaneous",
            "streamsHardInput":"zero",
            "varHardInput":"fixed anchors",
            "studioAudioFillRolls":"CPU evidence",
        }.items():
            self.assertGreater(len(tips[id_]),90,id_)
            self.assertIn(term,tips[id_],id_)
    def test_live_playability_fields(self):
        import shutil
        node=shutil.which("node")
        if node is None:self.skipTest("Node.js unavailable")
        subprocess.run([node,str(ROOT/"tests/verify_studio_compact.cjs")],check=True)
    def test_no_gpu_paths(self):
        for rel in ("ingest/stem_loader.py","ingest/tab_sync.py","ingest/pipeline.py",
                    "ingest/drum_transcriber.py","ingest/beat_tracker.py","cli.py","ui/server.py"):
            source=(PACKAGE/rel).read_text(encoding="utf-8")
            tree=ast.parse(source)
            self.assertFalse(any(isinstance(node,ast.Attribute) and node.attr=="cuda" for node in ast.walk(tree)),rel)
            self.assertNotIn("separate_stems_demucs",source,rel)
            self.assertNotIn("gpu_anchors",source,rel)
            self.assertNotIn("gpu_full",source,rel)
        self.assertNotIn("demucs==",(ROOT/"pyproject.toml").read_text())
    def test_cpu_only_even_with_old_marker(self):
        from taikolab.edition import get_install_edition
        from taikolab.config import save_wizard_preferences
        import json
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/".taikolab-edition").write_text("ML")
            self.assertEqual(get_install_edition(root),"Standard")
            (root/"configs").mkdir()
            path=root/"configs/wizard_settings.json"
            path.write_text(json.dumps({"ingest_mode":"gpu_full","demucs_model":"htdemucs","use_demucs_stems":True}))
            save_wizard_preferences(root)
            result=json.loads(path.read_text())
            self.assertFalse(set(result)&{"ingest_mode","demucs_model","use_demucs_stems"})
    def test_existing_alignment_solvers_unchanged(self):
        def defs(path):
            return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(path.read_text(encoding="utf-8")).body if isinstance(n,ast.FunctionDef)}
        original=defs(ROOT.parent/"src/taikolab/ingest/tab_sync.py")
        current=defs(PACKAGE/"ingest/tab_sync.py")
        changed={"_extract_audio_beats_for_sync","_transcribe_real_drums_for_alignment","import_midi_aligned","_detect_anchor_focus_times"}
        for name in original.keys()-changed:
            self.assertEqual(original[name],current.get(name),name)
    def test_cli_removes_gpu_flags_and_separates_arrangement(self):
        from taikolab import cli
        with patch.object(sys,"argv",["taikolab","import-tab","--help"]),patch("sys.stdout") as output:
            with self.assertRaises(SystemExit) as exit_:
                cli.main()
            self.assertEqual(exit_.exception.code,0)
            helptext="".join(str(call.args[0]) for call in output.write.call_args_list if call.args)
        self.assertIn("--alignment-only",helptext)
        for flag in ("--use-stems","--demucs-model","--ingest-mode"):
            self.assertNotIn(flag,helptext)
    def test_server_uses_cpu_state(self):
        from taikolab.ui.server import create_app
        app=create_app()
        route=next(r for r in app.routes if getattr(r,"path",None)=="/api/wizard/state")
        state=route.endpoint()
        self.assertEqual(state["edition"],"Standard")
        self.assertEqual(state["ingest_mode"],"cpu_hpss")
        self.assertNotIn("demucs_model",state)

if __name__=="__main__":
    unittest.main()
