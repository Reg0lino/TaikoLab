"""U1 native inspector contracts; Qt smoke tests run when native-ui is installed."""
import importlib.util
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from taikolab.ui.native.source_model import SourceData,SourceDraft,Track,BINS,load_source
from taikolab.source_arrangement import SourceArrangementSettings
from taikolab.schemas import SongOverrides
from taikolab.source_intent_resolver import SourceScopeRule
from test_sprint15h_section_routing import BASS,DRUMS,DIGEST,route
from test_source_intent_course import intent


def example():
    return SourceData(Path("synthetic.mid"),DIGEST,1,(
        Track(BASS,"Bass","bass",2,4,(1,)*4+(0,)*(BINS-4)),
        Track(DRUMS,"Drums","drums",10,8,(1,)*8+(0,)*(BINS-8))),
        "MIDI score position",480,overrides=SongOverrides(song_id="synthetic",midi_routing=route(BASS)))


class NativeSourceTests(unittest.TestCase):
    def test_draft_authorization_and_weights(self):
        d=SourceDraft(example());d.set_family("drums",False)
        d.role_weights["bass"]=75;d.track_weights[BASS]=50;d.fidelity="develop";d.strength=67
        s=d.build()
        self.assertEqual(s.song.authorization.roles,("bass",))
        self.assertEqual(s.song.authorization.midi.track_ids,(BASS,))
        self.assertAlmostEqual(s.song.nominal_inclusion("bass",track_id=BASS,source_sha256=DIGEST),.375)
        self.assertEqual(s.development_strength,67)
        d.set_selected(BASS,False)
        with self.assertRaisesRegex(ValueError,"Select at least"):d.build()

    def test_primary_fallback_normalizes_after_selection_changes(self):
        d=SourceDraft(example());d.primary={"drums"};d.fallback=True
        self.assertEqual(d.build().song.fallback,"when_primary_absent")
        d.set_family("bass",False)
        self.assertFalse(d.fallback)
        self.assertEqual(d.build().song.primary_roles,("drums",))

    def test_load_and_migration_do_not_change_saved_project(self):
        d=SourceDraft(example())
        prior=d.data.overrides.model_dump_json()
        d.migrate()
        self.assertEqual(d.selected,{BASS})
        self.assertEqual(d.data.overrides.model_dump_json(),prior)
        saved=d.build().model_copy(update={"course_rules":{"hard":SourceScopeRule(mode="replace",intent=intent(("drums",)))}})
        d.load(saved)
        self.assertEqual(d.build().course_rules,saved.course_rules)

    def test_format_two_scan_only(self):
        data=example()
        from dataclasses import replace
        with self.assertRaisesRegex(ValueError,"Format 2"):SourceDraft(replace(data,midi_type=2)).build()

    @unittest.skipUnless(importlib.util.find_spec("mido"),"mido not installed")
    def test_real_raw_midi_scan_and_histogram(self):
        import mido
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/"generated.mid"
            midi=mido.MidiFile(ticks_per_beat=480);track=mido.MidiTrack();midi.tracks.append(track)
            track.append(mido.MetaMessage("track_name",name="Bass"))
            for _ in range(4):
                track.append(mido.Message("note_on",channel=1,note=40,velocity=100,time=120))
                track.append(mido.Message("note_off",channel=1,note=40,velocity=0,time=120))
            midi.save(file)
            data=load_source(file)
            self.assertEqual(data.tracks[0].note_count,4)
            self.assertEqual(sum(data.tracks[0].activity),4)
            self.assertEqual(data.domain,"MIDI score position")
            self.assertEqual(data.tracks[0].role,"bass")


@unittest.skipUnless(importlib.util.find_spec("PySide6"),"native-ui extra not installed")
class NativeQtSmoke(unittest.TestCase):
    def test_window_models_and_controls(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt,QSettings
        from taikolab.ui.native.studio import StudioWindow
        app=QApplication.instance() or QApplication([])
        with TemporaryDirectory() as tmp:
            QSettings.setDefaultFormat(QSettings.Format.IniFormat)
            QSettings.setPath(QSettings.Format.IniFormat,QSettings.Scope.UserScope,tmp)
            win=StudioWindow()
            win._loaded(example());app.processEvents()
            self.assertEqual(win.track_model.rowCount(),2)
            self.assertEqual(win.family_model.rowCount(),7)
            self.assertTrue(win.save_button.isEnabled())
            win.track_model.setData(win.track_model.index(0,0),Qt.CheckState.Unchecked,Qt.ItemDataRole.CheckStateRole)
            self.assertEqual(win.draft.selected,{DRUMS})
            self.assertIn("1 / 2",win.summary.text())
            win.fidelity.setCurrentIndex(win.fidelity.findData("develop"))
            self.assertTrue(win.strength.isEnabled())
            win.dirty=False;win.close()
