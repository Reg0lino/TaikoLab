"""Per-build motif identity for recognized fast grooves.

Memorize arrangements, not note timestamps. Every reused motif must be
proposed again by the current bar's normal safety-checked pattern engine.
No project mutation, persistent cache, randomized choices, or cross-course state.
"""
from dataclasses import dataclass
from bisect import bisect_right
from .musical_tempo_audit import _gp_markers, _section_key

# Generic repeated markers do not establish musical identity.
GENERIC={"","unknown","unlabelled","unlabeled","section","part","marker"}
FINAL_CHORUS={"final chorus","last chorus","end chorus","chorus (final)","chorus (last)"}

@dataclass(frozen=True)
class Motif:
    occurrence:int
    length:int
    before:tuple
    after:tuple


def _label(label):
    # Shared vocabulary; native expansion still requires its existing
    # authored-grid signature, phase, settings and freshly validated proposal.
    from .section_motifs import section_identity
    return section_identity(label)


def _source_signature(rows,size):
    """Require the same authored core/structural accents on the actual grid."""
    signature=set()
    for frac,h in rows:
        if h.get("source")!="tab" or h["drum_class"] not in ("kick","snare","tom","crash"):
            continue
        j=round(frac*size)
        # A materially off-grid authored accent cannot establish memory.
        if not 0<=j<size or abs(frac*size-j)>.30:return None
        signature.add((j,h["drum_class"]))
    return tuple(sorted(signature)) if signature else None


def settings_key(p):
    """Do not share memories across different styles, limits or densities."""
    fields=("difficulty","follow_mode","groove_triple_style",
            "groove_double_density","groove_triple_density","groove_quad_density",
            "groove_stream_density","groove_triple_complexity","groove_phrase_cadence",
            "groove_triple_max_hits","groove_triple_max_bpm","min_gap_ms","max_nps",
            "density_scale","ride_cymbal_mode","cymbal_sensitivity","drum_sensitivity",
            "groove_don_kat_balance","groove_syncopation_variety","snare_upbeat_triple_chance",
            "course_source_mode","blend_style","phrasing_lead","enable_big_notes","invert_colors",
            "fold_blasts_to_rolls")
    return tuple(getattr(p,f,None) for f in fields)


class MotifMemory:
    def __init__(self,data,bars):
        markers,_=_gp_markers(data,bars)
        self.markers=markers
        self.starts=[m["bar"]-1 for m in markers]
        self.records={}
        self.bar_count=len(bars)
        self.logical={}
        if self.starts and any(b.bpm>=250 for b in bars):
            from .arrangement_pace import plan as plan_pace
            units=plan_pace(data,bars,gp_present=True)["units"]
            previous=None
            phase=0
            for unit in units:
                first,end=unit["first_bar"]-1,unit["last_bar"]
                _,origin=self.position(first)
                if origin!=previous:phase=0;previous=origin
                for i in range(first,end):
                    self.logical[i]=(phase,i-first,end-first)
                phase+=1

    def phase(self,i):
        # Pairing only governs phrase placement, never the speed of notes.
        return self.logical.get(i,(i-self.position(i)[1],0,1))[0]

    def position(self,i):
        k=bisect_right(self.starts,i)-1
        if k<0:return None,i
        return _label(self.markers[k]["label"]),self.starts[k]

    def final_response(self,i,p):
        """Only an explicitly marked final chorus with escalation requested."""
        k=bisect_right(self.starts,i)-1
        if k<0 or p.groove_phrase_cadence!="escalate_4bar":return False
        if _section_key(self.markers[k]["label"]) not in FINAL_CHORUS:return False
        end=self.starts[k+1] if k+1<len(self.starts) else self.bar_count
        return self.phase(i)>=max(0,self.phase(end-1)-3)

    def key(self,i,m,p,rows,family):
        label,start=self.position(i)
        sig=_source_signature(rows,len(m.notes))
        if label is None or sig is None:return None
        # Physical timing can drift. Do not encode exact BPM: the normal
        # candidate engine must revalidate spacing and density at reuse time.
        return (label,i-start,family,len(m.notes),sig,settings_key(p),
                self.logical.get(i,(i-start,0,1)),getattr(p,"gp_accent",False),getattr(p,"gp_tremolo",False))

    def recall(self,key,occurrence,before):
        entry=self.records.get(key) if key is not None else None
        if entry is None or entry.occurrence==occurrence:return None
        # A remembered rest is only authoritative if its baseline is still
        # equivalent. Different density/source decisions may need a new choice.
        if entry.length==0 and tuple(before)!=entry.before:return None
        return entry

    def remember(self,key,occurrence,length,before,after):
        if key is not None and key not in self.records:
            self.records[key]=Motif(occurrence,length,tuple(before),tuple(after))


def match_score(preferred,before,after):
    """Compare freshly validated edits with a previous motif.

    Exact output wins; then the same edited targets; finally the same
    added/removed rhythm with changed colors. Unrelated edits score zero.
    """
    if preferred is None or len(before)!=len(preferred.before) or len(after)!=len(before):
        return 0
    after=tuple(after)
    if after==preferred.after:return 3
    def edits(a,b):
        return tuple((j,y) for j,(x,y) in enumerate(zip(a,b)) if x!=y)
    if edits(before,after)==edits(preferred.before,preferred.after):return 2
    def rhythm(a,b):
        return tuple((j,bool(y)) for j,(x,y) in enumerate(zip(a,b)) if bool(x)!=bool(y))
    r=rhythm(preferred.before,preferred.after)
    return 1 if r and r==rhythm(before,after) else 0
