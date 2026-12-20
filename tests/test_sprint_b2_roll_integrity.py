"""Generated roll markers are optional, valid pairs and never block rebuild."""
import unittest
from unittest.mock import patch

from taikolab.arranger.roll_integrity import prune_invalid_rolls
from taikolab.arranger.chart_rebuild import geometry
from taikolab.schemas import ChartMeasure, TaikoChart
from taikolab.ui.server import _validate_manual_rolls
from test_sprint_b_chart_rebuild import TestLockedChartRebuild as _Fixture


def measure(i, notes):
    return ChartMeasure(measure_idx=i, start_sec=i*2, end_sec=(i+1)*2,
                        bpm=120, notes=notes)


class TestRollIntegrity(unittest.TestCase):
    def test_remove_orphans_without_erasing_notes_or_regridding(self):
        bars = [measure(0, [1, 8, 5, 0, 2, 8, 7, 0]),
                measure(1, [0, 8, 6, 0, 9, 0, 1, 8]),
                measure(2, [2, 5, 0, 0])]
        timing = [geometry(m) for m in bars]
        prune_invalid_rolls(bars)
        self.assertEqual([m.notes for m in bars], [
            [1, 0, 0, 0, 2, 0, 7, 0],
            [0, 8, 0, 0, 0, 0, 1, 0],
            [2, 0, 0, 0],
        ])
        self.assertEqual([geometry(m) for m in bars], timing)
        prune_invalid_rolls(bars)
        self.assertEqual(bars[0].notes[6], 7)

    def test_all_valid_rolls_preserved(self):
        notes = [5, 0, 8, 1, 6, 8, 7, 0, 8, 9, 8, 2]
        bars = [measure(0, notes.copy())]
        prune_invalid_rolls(bars)
        self.assertEqual(bars[0].notes, notes)


class TestRebuildRollIntegrity(unittest.TestCase):
    setUp = _Fixture.setUp
    setup_song = _Fixture.setup_song
    request = _Fixture.request

    def test_max_rolls_is_not_a_required_count(self):
        self.setup_song(False)
        self.analysis.drum_hits = []
        self.analysis_path.write_text(self.analysis.model_dump_json(), encoding="utf-8")
        self.ov.fill_rolls_by_course = {"oni": 12}
        self.ov.balloon_counts_by_course = {"oni": [20]}
        response = self.request(difficulties=["oni"])
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        chart = TaikoChart.model_validate(result["chart"])
        self.assertEqual(chart.courses[1].balloon_counts, [])
        self.assertEqual(result["overrides"]["balloon_counts_by_course"]["oni"], [])
        self.assertFalse(any(n in (5,6,7,8,9) for m in chart.courses[1].measures for n in m.notes))
        _validate_manual_rolls(chart)

    def test_regenerated_payload_reconciles_stale_counts(self):
        self.setup_song(False)
        # The fixture substitutes arrange_song; supply a valid no-balloon chart.
        for course in self.chart.courses:
            for m in course.measures:
                m.notes = [1] + [0]*(len(m.notes)-1)
            course.balloon_counts = []
        self.ov.balloon_counts_by_course = {"oni": [21]}
        response = self.client.post(f"/api/songs/{self.key}/arrange?preview_only=true",
                                    json=self.ov.model_dump())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["overrides"]["balloon_counts_by_course"]["oni"], [])

    def test_direct_manual_roll_authoring_stays_strict_but_rebuild_can_repair(self):
        from taikolab.arranger.engine import arrange_song
        self.setup_song(False)
        self.analysis.drum_hits = []
        self.analysis_path.write_text(self.analysis.model_dump_json(), encoding="utf-8")
        self.ov.fill_roll_density_by_course = {"oni": 0.0}
        self.ov.balloon_counts_by_course = {"oni": [12]}
        url = f"/api/songs/{self.key}/arrange?preview_only=true"

        with patch("taikolab.ui.server.arrange_song", arrange_song):
            self.ov.note_edits = {"oni:0:p1/16": 7}
            response = self.client.post(url, json=self.ov.model_dump())
            self.assertEqual(response.status_code, 422, response.text)
            self.assertIn("unclosed roll", response.json()["detail"])

            # A valid authored pair still survives a normal arrange.
            self.ov.note_edits["oni:0:p3/16"] = 8
            valid = self.client.post(url, json=self.ov.model_dump())
            self.assertEqual(valid.status_code, 200, valid.text)
            course = next(c for c in valid.json()["chart"]["courses"] if c["difficulty"] == "oni")
            self.assertEqual(course["balloon_counts"], [12])
            self.assertEqual([n for m in course["measures"] for n in m["notes"] if n in (7,8)], [7,8])

            # Direct authoring must reject an explicitly orphaned end as well.
            self.ov.note_edits = {"oni:0:p3/16": 8}
            response = self.client.post(url, json=self.ov.model_dump())
            self.assertEqual(response.status_code, 422, response.text)
            self.assertIn("end marker without a roll", response.json()["detail"])

        # Rebuilding an existing chart is a distinct, explicitly tolerant path.
        rebuilt = self.request(difficulties=["oni"])
        self.assertEqual(rebuilt.status_code, 200, rebuilt.text)
        accepted = TaikoChart.model_validate(rebuilt.json()["chart"])
        _validate_manual_rolls(accepted)
        self.assertEqual(rebuilt.json()["overrides"]["balloon_counts_by_course"]["oni"], [])
        self.assertFalse(any(n in (7,8) for m in accepted.courses[1].measures for n in m.notes))

    def test_rebuild_ignores_removed_start_and_saves_valid_snapshot(self):
        self.setup_song(False)
        self.ov.note_edits = {"oni:0:p0/1": 1}
        self.ov.balloon_counts_by_course = {"oni": [21, 31]}
        self.chart.courses[1].measures[0].notes = [7, 0, 8, 0, 0, 0, 0, 0]
        self.chart.courses[1].measures[1].notes = [7, 0, 8, 0, 0, 0, 0, 0]
        self.chart.courses[1].balloon_counts = [21, 31]

        def rolls(_fused, slots, _plans, _cfg, _diff, **kwargs):
            return [measure(i, [7, 0, 8, 0, 0, 0, 0, 0] if i < 2 else [0]*8)
                    .model_copy(update=dict(start_sec=s.start_sec, end_sec=s.end_sec,
                                           bpm=s.bpm, numerator=s.numerator, denominator=s.denominator))
                    for i, s in enumerate(slots)], [8, 12]

        with patch("taikolab.arranger.difficulty.build_ergonomic_measures_with_balloons", rolls):
            response = self.request(difficulties=["oni"], recovery=True)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        chart = TaikoChart.model_validate(result["chart"])
        self.assertEqual(chart.courses[0], self.chart.courses[0])
        self.assertEqual(chart.courses[1].measures[0].notes, [1,0,0,0,0,0,0,0])
        self.assertEqual(chart.courses[1].measures[1].notes, [7,0,8,0,0,0,0,0])
        self.assertEqual(chart.courses[1].balloon_counts, [31])
        self.assertEqual(result["overrides"]["balloon_counts_by_course"]["oni"], [31])
        self.assertEqual([geometry(m) for m in chart.courses[1].measures],
                         [geometry(m) for m in self.chart.courses[1].measures])
        _validate_manual_rolls(chart)
        self.assertEqual(result["overrides"]["note_edits"], self.ov.note_edits)
        # The accepted result can be saved as a draft, including a valid TJA.
        saved = self.client.post("/api/projects/save", json={
            "project_name": "rebuild rolls", "mode": "song", "song_id": self.key,
            "overrides": result["overrides"], "chart_snapshot": result["chart"],
            "active_difficulty": "oni",
        })
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertTrue((self.folder.parent/"saved_projects"/"rebuild-rolls.draft.tja").is_file())


del _Fixture
