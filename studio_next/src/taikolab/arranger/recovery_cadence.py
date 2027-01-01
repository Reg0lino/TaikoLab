"""Cadence-aware recovery: phrase strength is independent of frequency."""
def choose_cadence(mode, phase, section_end, strength):
    if strength<=0:return None
    if mode=="sections":return "section" if section_end else None
    if mode in ("4","8","16"):
        n=int(mode)
        if phase%n==0:
            # Larger shared endpoints get stronger recovery even on a 4-bar setting.
            return "section" if section_end else "16" if phase%16==0 else "8" if phase%8==0 else "4"
        return None
    if section_end and strength>=.1:return "section"
    if phase%16==0 and strength>=.15:return "16"
    if phase%8==0 and strength>=.35:return "8"
    if phase%4==0 and strength>=.70:return "4"
    return None

def rest_duration(rank, difficulty, strength, pulse, bar_span, nps):
    course={"easy":2.4,"normal":2.0,"hard":1.5,"oni":1.,"ura":1.}.get(difficulty,1.5)
    scale={"4":.72,"8":1.10,"16":1.50,"section":1.60}[rank]
    limit={"4":.46,"8":.63,"16":.75,"section":.75}[rank]
    if difficulty in ("oni","ura"):limit=min(limit,.52)
    # Dense, fast passages gain time-based recovery without moving the
    # following downbeat or erasing the beginning of the measure.
    boost=min(.32,max(0.,nps-3)*.04)*strength
    floor={"4":.18,"8":.33,"16":.55,"section":.60}[rank]*strength
    if difficulty in ("oni","ura"):floor*=.65;boost*=.5
    return min(bar_span*limit,max(floor,pulse*course*scale*(.45+.55*strength)+boost))
