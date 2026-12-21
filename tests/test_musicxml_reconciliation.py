from dataclasses import replace
from fractions import Fraction as F
from types import SimpleNamespace as NS
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from taikolab.ingest.alignment.musicxml_score import XmlScore, XmlPart, XmlMeasure, XmlNote, read_musicxml
from taikolab.ingest.alignment.musicxml_reconciliation import performed_order, reconcile

REPEAT = ("repeat:forward:default", "repeat:backward:7")


def xml_score(meters=((9,8),(9,8),(5,4)), nav=(REPEAT,(),())):
    pos = F(0)
    bars = []
    for i,(n,d) in enumerate(meters):
        dur = F(4*n,d)
        note = XmlNote(F(0),F(1,4),"1","1",36+i%3,None,True,False,False,None,())
        bars.append(XmlMeasure(i,str(i+1),(n,d),((n,d),),pos,dur,False,(note,),(),(),nav[i],(),()))
        pos += dur
    return XmlScore("xml","fixture",(XmlPart("P1","Drums",tuple(bars)),),())


def midi_for(score, order, tail=False):
    bars = []
    events = []
    tick = F(0)
    for i,k in enumerate(order):
        x = score.parts[0].measures[k]
        length = x.duration*480
        bars.append(NS(bar_id=i,start_tick=tick,end_tick=tick+length,
                       numerator=x.meter[0],denominator=x.meter[1]))
        for n in x.notes:
            events.append(NS(bar_id=i,tick=tick+n.offset*480,pitch=n.pitch,channel=9))
        tick += length
    if tail:
        bars.append(NS(bar_id=len(bars),start_tick=tick,end_tick=tick+240,numerator=4,denominator=4))
    return NS(bars=bars,events=events,ticks_per_quarter=480,source_sha256="midi")


class MusicXmlReconciliationTests(unittest.TestCase):
    def test_question_shape_repeated_opening(self):
        x = xml_score(((9,8),)*2+((5,4),)*146,(REPEAT,)+((),)*147)
        order = (0,)*7+tuple(range(1,148))
        m = midi_for(x,order,tail=True)
        r = reconcile(x,m,{i:b.meter for i,b in enumerate(x.parts[0].measures)})
        self.assertEqual((r["written_count"],r["performed_count"],r["midi_count"]),(148,154,155))
        self.assertEqual(r["status"],"expanded_geometry_match")
        self.assertEqual(r["midi_to_xml"][:9],[1]*7+[2,3])
        self.assertEqual(r["midi_to_xml"][-1],None)
        self.assertEqual(r["unmapped_midi_tail"],[155])
        self.assertTrue(r["gp_written_meter_match"])
        self.assertEqual(r["drums"]["xml_coverage"],1)
        self.assertEqual(r["drums"]["midi_coverage"],1)

    def test_parsed_repeat_tokens(self):
        with TemporaryDirectory() as d:
            p = Path(d)/"input.musicxml"
            p.write_text("""<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Drums</part-name></score-part></part-list><part id="P1">
            <measure number="1"><attributes><divisions>2</divisions><time><beats>9</beats><beat-type>8</beat-type></time></attributes><barline location="left"><repeat direction="forward"/></barline>
            <note><rest/><duration>9</duration></note><barline location="right"><repeat direction="backward" times="7"/></barline></measure></part></score-partwise>""", encoding="utf-8")
            self.assertEqual(performed_order(read_musicxml(p))[0], (0,)*7)

    def test_sequential_repeat_spans_default_and_explicit(self):
        x = xml_score(((4,4),)*5,(("repeat:forward:default",),("repeat:backward:default",),
                  (),("repeat:forward:default",),("repeat:backward:3",)))
        self.assertEqual(performed_order(x)[0],(0,1,0,1,2,3,4,3,4,3,4))

    def test_unsupported_navigation(self):
        for tokens in [("repeat:backward:7",),("ending:1:start",),
                       ("repeat:forward:default","repeat:forward:default"),
                       ("repeat:forward:default","repeat:backward:999"),
                       ("repeat:forward:default",),("dacapo=yes",)]:
            with self.subTest(tokens=tokens):
                x = xml_score(nav=(tokens,(),()))
                self.assertEqual(reconcile(x,midi_for(x,(0,1,2)))["status"],
                                 "unresolved_navigation_or_geometry")

    def test_conflicting_parts(self):
        x = xml_score()
        other = replace(x.parts[0], id="P2",
                        measures=(replace(x.parts[0].measures[0],navigation=("repeat:forward:default","repeat:backward:2")),
                                  *x.parts[0].measures[1:]))
        self.assertEqual(reconcile(replace(x,parts=(x.parts[0],other)),midi_for(x,(0,1,2)))["midi_to_xml"],[])

    def test_meter_mismatch_and_nonempty_tail_never_map(self):
        x = xml_score()
        order = performed_order(x)[0]
        m = midi_for(x,order,tail=True)
        m.events.append(NS(bar_id=len(order),channel=0,pitch=60,tick=m.bars[-1].start_tick))
        self.assertEqual(reconcile(x,m)["midi_to_xml"],[])
        m = midi_for(x,order)
        m.bars[2].numerator = 4
        self.assertEqual(reconcile(x,m)["midi_to_xml"],[])

    def test_one_to_one_and_loose_tolerance(self):
        x = xml_score(nav=((),(),()))
        m = midi_for(x,(0,1,2))
        m.events[1].tick += 5
        m.events.append(NS(bar_id=0,tick=0,pitch=36,channel=9)) # duplicate
        r = reconcile(x,m)
        self.assertEqual(r["status"],"literal_geometry_match")
        self.assertEqual(r["drums"]["matched"],2)
        self.assertEqual(r["drums"]["xml_hits"],3)
        self.assertEqual(r["drums"]["midi_hits"],3)
        self.assertEqual(r["drums"]["near_xml_coverage"],1)
        self.assertEqual(r["drums"]["low_agreement_bar_count"],1)

    def test_no_guess_on_split_or_short_midi(self):
        x = xml_score()
        order = performed_order(x)[0]
        m = midi_for(x,order[:-1])
        self.assertEqual(reconcile(x,m)["midi_to_xml"],[])
        m = midi_for(x,order)
        m.bars[3].end_tick -= 240
        self.assertEqual(reconcile(x,m)["midi_to_xml"],[])

if __name__ == "__main__":
    unittest.main()
