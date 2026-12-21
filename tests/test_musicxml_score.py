from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
import zipfile

from taikolab.ingest.alignment.musicxml_score import read_musicxml
from taikolab.ingest.alignment.musicxml_audit import compare_musicxml, main


def score(body, extra="", second=""):
    return f'''<?xml version="1.0" encoding="UTF-8"?>
    <score-partwise xmlns="http://www.musicxml.org/ns/musicxml" version="4.0">
    <work><work-title>Fixture</work-title></work>{extra}
    <part-list><score-part id="P1"><part-name>Drums</part-name>
    <midi-instrument id="D1"><midi-channel>10</midi-channel><midi-unpitched>37</midi-unpitched></midi-instrument>
    <midi-instrument id="D2"><midi-channel>10</midi-channel><midi-unpitched>39</midi-unpitched></midi-instrument>
    </score-part></part-list><part id="P1">{body}</part>{second}</score-partwise>'''


def hit(dur, inst="D1", extra="", voice=1):
    return f"<note>{extra}<unpitched><display-step>C</display-step><display-octave>4</display-octave></unpitched><instrument id='{inst}'/><duration>{dur}</duration><voice>{voice}</voice></note>"


ATTR = "<attributes><divisions>12</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
REST = "<note><rest/><duration>48</duration></note>"


class MusicXmlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def parse(self, body, **kwargs):
        p = self.root / "input.musicxml"
        p.write_text(score(body, **kwargs), encoding="utf-8")
        return read_musicxml(p)

    def test_triplets_and_independent_voices(self):
        b = self.parse(f"<measure>{ATTR}{hit(4, extra='')}"+
            hit(4, extra="<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>")+
            hit(4) + "<forward><duration>36</duration></forward><backup><duration>48</duration></backup>"+
            hit(12, "D2", voice=2) + hit(12, "D1", "<chord/>", 2) +
            "<forward><duration>36</duration></forward></measure>").parts[0].measures[0]
        self.assertEqual(b.duration, F(4))
        self.assertEqual([n.offset for n in b.notes], [F(0), F(1,3), F(2,3), F(0), F(0)])
        self.assertEqual(b.notes[1].tuplet, (3,2))
        self.assertEqual(b.notes[3].pitch, 38)
        self.assertEqual(b.notes[0].pitch, 36)

    def test_pickup_meter_changes_and_tempo(self):
        x = self.parse(f"<measure number='0' implicit='yes'>{ATTR}{hit(12)}</measure>"
          "<measure number='1'><attributes><divisions>24</divisions><time><beats>2+3</beats><beat-type>8</beat-type></time></attributes>"
          "<direction><offset>12</offset><sound tempo='180'/></direction>"
          "<note><rest/><duration>60</duration><notations><fermata/></notations></note>"
          "<barline><repeat direction='backward' times='2'/></barline></measure>")
        a,b = x.parts[0].measures
        self.assertTrue(a.implicit)
        self.assertEqual(a.duration, 1)
        self.assertEqual(b.start, 1)
        self.assertEqual(b.meter, (5,8))
        self.assertEqual(b.beat_groups, ((2,8),(3,8)))
        self.assertEqual(b.duration, F(5,2))
        self.assertEqual(b.tempos, ((F(1,2), F(180)),))
        self.assertTrue(b.navigation and b.fermatas)

    def test_mxl_and_external_doctype(self):
        p = self.root / "test.mxl"
        data = score(f"<measure>{ATTR}{REST}</measure>").replace("<score-partwise",
            '<!DOCTYPE score-partwise SYSTEM "https://example.invalid/score.dtd"><score-partwise',1)
        with zipfile.ZipFile(p,"w") as z:
            z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="score.xml"/></rootfiles></container>')
            z.writestr("score.xml",data)
        self.assertEqual(read_musicxml(p).parts[0].measures[0].duration,4)

    def test_reject_entities_and_negative_cursor(self):
        p = self.root / "bad.xml"
        p.write_text('<!DOCTYPE x [<!ENTITY a "x">]><score-partwise/>',encoding="utf-8")
        with self.assertRaises(ValueError):
            read_musicxml(p)
        with self.assertRaises(ValueError):
            self.parse(f"<measure>{ATTR}<backup><duration>12</duration></backup></measure>")

    def test_literal_comparison_and_drum_overlap(self):
        x = self.parse(f"<measure>{ATTR}{hit(12)}{hit(12,'D2')}<forward><duration>24</duration></forward></measure>")
        midi = NS(ticks_per_quarter=480, source_sha256="fixture", end_tick=1920,
                  bars=[NS(bar_id=0,start_tick=0,end_tick=1920,numerator=4,denominator=4,is_partial=False)],
                  events=[NS(channel=9,tick=0,pitch=36,bar_id=0),NS(channel=9,tick=481,pitch=38,bar_id=0)])
        r = compare_musicxml(x,midi,{0:(4,4)})
        self.assertEqual(r["status"],"literal_geometry_match")
        self.assertEqual(r["drums"]["matched_hits"],2)
        self.assertEqual(r["gp"]["positional_meter_conflicts"]["count"],0)
        midi.bars[0].denominator = 8
        self.assertEqual(compare_musicxml(x,midi)["status"],"literal_geometry_mismatch")

    def test_navigation_and_part_disagreement_refuse_match(self):
        x = self.parse(f"<measure>{ATTR}{REST}<barline><repeat direction='backward'/></barline></measure>",
                       second=f"<part id='P2'><measure>{ATTR}{hit(12)}</measure></part>")
        midi = NS(ticks_per_quarter=480,source_sha256=None,end_tick=1920,
                  bars=[NS(bar_id=0,start_tick=0,end_tick=1920,numerator=4,denominator=4,is_partial=False)],events=[])
        r = compare_musicxml(x,midi)
        self.assertEqual(r["status"],"geometry_uncertain")
        self.assertEqual(r["navigation_bars"]["count"],1)
        self.assertEqual(r["part_geometry_conflicts"]["count"],1)

    def test_unknown_pitch_and_tie(self):
        x = self.parse(f"<measure>{ATTR}{hit(12, 'missing')}{hit(12, extra='<tie type="stop"/>')}"+
                       "<forward><duration>24</duration></forward></measure>")
        midi = NS(ticks_per_quarter=480,source_sha256=None,end_tick=1920,
                  bars=[],events=[])
        r=compare_musicxml(x,midi)
        self.assertEqual(r["drums"]["unknown_xml_drum_pitch"],1)
        self.assertEqual(r["drums"]["xml_tie_continuations"],1)

    def test_duplicate_input_files_rejected(self):
        (self.root/"one.xml").touch()
        (self.root/"two.musicxml").touch()
        self.assertEqual(main([str(self.root)]),1)


class ActualMidiTests(unittest.TestCase):
    def test_real_midi_roundtrip(self):
        try:
            import mido
        except ImportError:
            self.skipTest("mido not installed")
        from taikolab.ingest.alignment.musicxml_audit import audit_files
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            x, m = root/"input.musicxml", root/"input.mid"
            x.write_text(score(f"<measure>{ATTR}{hit(12)}{hit(12,'D2')}<forward><duration>24</duration></forward></measure>"),encoding="utf-8")
            midi = mido.MidiFile(ticks_per_beat=480)
            track = midi.add_track()
            track.append(mido.MetaMessage("time_signature", numerator=4,denominator=4))
            track.append(mido.Message("note_on",channel=9,note=36,velocity=80,time=0))
            track.append(mido.Message("note_off",channel=9,note=36,time=120))
            track.append(mido.Message("note_on",channel=9,note=38,velocity=80,time=360))
            track.append(mido.Message("note_off",channel=9,note=38,time=120))
            track.append(mido.MetaMessage("end_of_track",time=1320))
            midi.save(m)
            r = audit_files(x,m)
            self.assertEqual(r["status"],"literal_geometry_match")
            self.assertEqual(r["drums"]["matched_hits"],2)


if __name__ == "__main__":
    unittest.main()
