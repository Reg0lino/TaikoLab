from pathlib import Path
import re
import unittest

from taikolab.arranger.engine import arrange_song
from taikolab.arranger.chart_rebuild import geometry
from taikolab.schemas import SongAnalysis, TempoRegion, DrumHit, SavedProject, TaikoChart, DownbeatMarker, SectionOverride
from test_editor_naming_safety import TestEditorFiles as _Fixture


class TestLockedChartRebuild(unittest.TestCase):
    setUp = _Fixture.setUp

    def setup_song(self, trimmed=True):
        self.analysis = SongAnalysis(song_id=self.key, title=self.title, artist="Kate Bush",
            audio_path="audio.wav", duration_sec=8,
            tempo_regions=[TempoRegion(start_sec=0, end_sec=8, bpm=120)],
            drum_hits=[DrumHit(time_sec=i/4, drum_class="kick" if i%2 else "snare", source="tab")
                       for i in range(1,32)], energy_curve=[{"time_sec":0.0}])
        self.analysis_path = self.folder/"analysis.json"
        self.analysis_path.write_text(self.analysis.model_dump_json(), encoding="utf-8")
        self.ov.global_offset_ms = -125
        self.ov.barline_times = [0.,1.95,4.03,6.12,8.]
        self.ov.groove_triple_density_by_course = {"oni":0.0,"hard":0.0}
        self.ov.groove_double_density_by_course = {"oni":0.0,"hard":0.0}
        self.chart = arrange_song(self.analysis, self.cfg, self.ov, difficulties=("hard","oni"))
        if trimmed:
            self.ov.trim_end_sec = 4.03
            self.ov.outro_bars = 3
            for c in self.chart.courses:
                c.measures = c.measures[:2]
                c.balloon_counts = [10 for m in c.measures for n in m.notes if n in (7,9)]
        self.chart.courses[1].measures[0].gogo = True
        self.chart.courses[1].measures[0].scroll = 1.25
        self.chart.scene_preset = "Clouds"
        self.tja = self.folder/(self.key+".tja")
        self.tja.write_text("unchanged", encoding="utf-8")
        self.game = self.box/self.key
        self.game.mkdir(parents=True)
        self.game_tja = self.game/(self.key+".tja")
        self.game_tja.write_text("BGMOVIE:../../../VideoLibrary/foo.mp4",encoding="utf-8")

    def request(self, **fields):
        return self.client.post(f"/api/songs/{self.key}/rebuild-locked",
            json=dict(overrides=self.ov.model_dump(), chart_snapshot=self.chart.model_dump(), **fields))

    def test_selected_course_keeps_exact_clock_and_other_course(self):
        self.setup_song()
        # Use an editor snapshot with extra local adjustments not represented in the base grid.
        oni=self.chart.courses[1]
        oni.measures[0].end_sec=1.91
        oni.measures[1].start_sec=1.91
        self.ov.note_edits={"oni:0:p0/1":4,"hard:0:p0/1":3}
        before=self.analysis_path.read_bytes()
        res=self.request(difficulties=["oni"],recovery=True)
        self.assertEqual(res.status_code,200,res.text)
        data=res.json()
        new=TaikoChart.model_validate(data["chart"])
        self.assertEqual(new.courses[0],self.chart.courses[0])
        self.assertEqual([geometry(m) for m in new.courses[1].measures],[geometry(m) for m in oni.measures])
        self.assertEqual(new.courses[1].measures[0].notes[0],4)
        self.assertEqual(new.courses[1].measures[0].scroll,1.25)
        self.assertTrue(new.courses[1].measures[0].gogo)
        self.assertEqual(new.model_dump(exclude={"courses"}),self.chart.model_dump(exclude={"courses"}))
        self.assertEqual(data["overrides"],self.ov.model_dump())
        backup=SavedProject.model_validate_json(Path(data["recovery_path"]).read_text(encoding="utf-8"))
        self.assertEqual(backup.chart_snapshot,self.chart)
        self.assertEqual(backup.overrides,self.ov)
        self.assertEqual(self.analysis_path.read_bytes(),before)
        self.assertEqual(self.tja.read_text(),"unchanged")
        self.assertEqual(self.game_tja.read_text(),"BGMOVIE:../../../VideoLibrary/foo.mp4")
        self.assertFalse((self.folder/"overrides.json").exists())

    def test_replace_scoped_manual_ledger(self):
        self.setup_song()
        self.ov.note_edits={"oni:0:p0/1":4,"hard:0:p0/1":3}
        self.assertEqual(self.request(difficulties=["oni"],keep_manual_edits=False).status_code,422)
        res=self.request(difficulties=["oni"],keep_manual_edits=False,recovery=True)
        self.assertEqual(res.status_code,200,res.text)
        self.assertEqual(res.json()["overrides"]["note_edits"],{"hard:0:p0/1":3})

    def test_all_untrimmed_and_no_disk_writes(self):
        self.setup_song(False)
        res=self.request()
        self.assertEqual(res.status_code,200,res.text)
        data=res.json()
        for before,after in zip(self.chart.courses,TaikoChart.model_validate(data["chart"]).courses):
            self.assertEqual([geometry(m) for m in before.measures],[geometry(m) for m in after.measures])
        self.assertIsNone(data["recovery_path"])
        self.assertFalse((self.folder.parent/"_backups").exists())

    def test_tapped_grid_and_section_boundaries_preserved(self):
        self.setup_song(False)
        self.ov.custom_downbeats = [DownbeatMarker(time_sec=t) for t in (0.1, 2.08, 4.15, 6.05)]
        self.ov.barline_times = [0.1, 2.02, 4.19, 6.11, 7.99]
        self.ov.sections = [SectionOverride(label="Verse",start_sec=0,end_sec=4.19),
                            SectionOverride(label="Chorus",start_sec=4.19,end_sec=8)]
        self.chart = arrange_song(self.analysis, self.cfg, self.ov, difficulties=("hard","oni"))
        r=self.request(difficulties=["oni"])
        self.assertEqual(r.status_code,200,r.text)
        data=r.json()
        self.assertEqual(data["overrides"],self.ov.model_dump())
        self.assertEqual([geometry(m) for m in TaikoChart.model_validate(data["chart"]).courses[1].measures],
                         [geometry(m) for m in self.chart.courses[1].measures])

    def test_mismatched_grid_rejected(self):
        self.setup_song(False)
        self.chart.courses[0].measures.pop()
        res=self.request(recovery=True)
        self.assertEqual(res.status_code,422,res.text)
        self.assertFalse((self.folder.parent/"_backups").exists())

    def test_group_controls_unique_and_live_route(self):
        root=Path(__file__).resolve().parents[1]/"src/taikolab/ui/static"
        html=(root/"index.html").read_text(encoding="utf-8")
        js=(root/"app.js").read_text(encoding="utf-8")
        card=html.split('id="chartControlsCard"',1)[1].split("</section>",1)[0]
        groups=re.findall(r'class="([^"]*)"', card)
        group_names=[set(classes.split()) for classes in groups if "chart-builder-group" in classes.split()]
        for name in ("cb-course","cb-blend","cb-profiles","cb-patterns","cb-drums","cb-instrument","cb-expression"):
            self.assertEqual(sum(name in classes for classes in group_names),1,name)
        ids=re.findall(r'id="([^"]+)"',card)
        self.assertEqual(len(ids),len(set(ids)))
        for key in re.findall(r'bindSliderPair\(\s*"(ctrl\w+)"',js):
            self.assertIn(key,ids)
        self.assertIn("requestChartBuilder(draft, result.difficulties, result.keep, true)",js)
        self.assertIn("/rebuild-locked",js)


del _Fixture
