"""Source-only evidence for distinguishing real fills from repeating grooves.
Time signatures and accepted bar geometry are read, never changed.
"""
from bisect import bisect_left
from statistics import median
from collections import Counter

HAND={"snare","tom"}
VOICES=HAND|{"kick"}

def pulse(m):
    group=3 if m.denominator==8 and m.numerator>=6 and m.numerator%3==0 else 1
    return (m.end_sec-m.start_sec)*group/max(1,m.numerator)

def _similar(a,b):
    if not a or not b:return 0.
    def cover(x,y):
        return sum(any((v,k+d) in y for d in (-1,0,1)) for v,k in x)/len(x)
    return min(cover(a,b),cover(b,a))

class RollEvidence:
    def __init__(self, bars, analysis):
        self.bars=bars
        hits=sorted((h for h in getattr(analysis,"drum_hits",[]) if h.drum_class in VOICES),key=lambda h:h.time_sec)
        times=[h.time_sec for h in hits]
        self.events=[];self.fingerprints=[];self.kinds=[];self.counts=[]
        for m in bars:
            ev=hits[bisect_left(times,m.start_sec):bisect_left(times,m.end_sec)]
            self.events.append(ev)
            span=max(.001,m.end_sec-m.start_sec)
            fp={(h.drum_class,min(47,max(0,round((h.time_sec-m.start_sec)/span*48)))) for h in ev}
            self.fingerprints.append(fp)
            self.counts.append(Counter(h.drum_class for h in ev))
        for i,m in enumerate(bars):
            n=self.counts[i]; tot=sum(n.values()); hands=n["snare"]+n["tom"]
            if not tot:self.kinds.append("no_percussion");continue
            # Sustained hand-dominant material is not a kick/snare groove,
            # even when repeated across many measures.
            if hands>=5 and hands/tot>=.82:
                self.kinds.append("hand_dominant");continue
            mixed=n["kick"]>=2 and hands>=2
            nearby=[j for j in range(max(0,i-4),min(len(bars),i+5)) if j!=i and
                    (bars[j].numerator,bars[j].denominator)==(m.numerator,m.denominator)]
            match=any(_similar(self.fingerprints[i],self.fingerprints[j])>=.78 for j in nearby)
            if mixed and match:
                self.kinds.append("repeating_groove");continue
            if mixed and n["tom"]<3 and tot/max(.05,m.end_sec-m.start_sec)>=13 and hands/tot<.72:
                self.kinds.append("mixed_blast");continue
            self.kinds.append("unclassified")
    def window(self,i,a,b):
        """Require an actual local hand-percussion strand, not chart density."""
        if self.kinds[i] in ("repeating_groove","mixed_blast"):
            return False,self.kinds[i]
        m=self.bars[i];p=max(.04,pulse(m))
        ev=[h for h in self.events[i] if a-.035<=h.time_sec<=b+.035]
        hand=[h for h in ev if h.drum_class in HAND]
        if len(hand)<4:return False,"too_few_hand_hits"
        span=hand[-1].time_sec-hand[0].time_sec
        if span<=0:return False,"no_hand_span"
        ratio=len(hand)/max(1,len(ev)); rate=(len(hand)-1)*p/span
        streak=peak=0
        for h in ev:
            streak=streak+1 if h.drum_class in HAND else 0
            peak=max(peak,streak)
        tom=sum(h.drum_class=="tom" for h in hand)
        # Isolated fast snare/tom runs or true multi-tom transitions.
        if (ratio>=.72 and rate>=1.55 and peak>=4) or (ratio>=.60 and tom>=3 and rate>=1.8):
            return True,"hand_fill"
        return False,"ordinary_groove"
