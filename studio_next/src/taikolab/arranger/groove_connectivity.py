"""Keep a generated burst attached to the surrounding musical pulse."""
HITS = {1, 2, 3, 4}


def fast_step(m, step_slots):
    # On a double-speed source grid a logical sixteenth may occupy two cells.
    # This is a local ceiling, not a tempo or meter correction.
    size = len(m.notes)
    dt = (m.end_sec - m.start_sec) / size
    return (0 < step_slots <= size / (8 if m.bpm >= 250 else 16)
            and step_slots * dt <= .14 + 1e-7)


def connected(notes, idx, step, ending=False):
    """An ordinary double needs a partner; longer bursts need a pulse exit."""
    hits = {j for j, n in enumerate(notes) if n in HITS}
    first, last = idx[0], idx[-1]
    if ending and last >= len(notes) * .75:
        return True
    if len(idx) == 2:
        # A neighboring pair may be part of a triple or longer group.
        return any({j, j + step} <= hits for j in
                   (first-3*step, first-2*step, last+step, last+2*step, last+3*step))
    return any(last + k*step in hits for k in (1, 2))


def connect_expansion(notes, idx, step, ending, can_add):
    """Try a single support strike, on the existing pulse or next pair.
    can_add checks source/synthetic budgets and protects actual accents.
    """
    if connected(notes, idx, step, ending):
        return notes
    last = idx[-1]
    if len(idx) == 2:
        pairs = [(last+k*step, last+(k+1)*step) for k in (2, 3, 1)]
        pairs += [(idx[0]-k*step, idx[0]-(k-1)*step) for k in (3, 2)]
        targets = []
        for a, b in pairs:
            if not (0 <= a < b < len(notes)):
                continue
            if bool(notes[a]) == bool(notes[b]):
                continue
            missing, anchor = (b, a) if notes[a] else (a, b)
            if notes[anchor] in HITS:
                targets.append((missing, anchor))
    else:
        targets = [(last+k*step, last) for k in (1, 2)
                   if (last+k*step) % max(1,len(notes)//8) == 0]
    for j, anchor in targets:
        if 0 <= j < len(notes) and not notes[j] and can_add(j):
            trial = list(notes)
            trial[j] = 2 if notes[anchor] in (2,4) else 1
            if connected(trial, idx, step, ending):
                return trial
    return None
