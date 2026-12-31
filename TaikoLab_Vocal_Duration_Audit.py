"""Read-only vocal note-duration audit. No audio loading or ML. Run from TaikoLab root."""
import argparse, json
from datetime import datetime
from pathlib import Path
from statistics import median
from bisect import bisect_right
from collections import defaultdict
import math

def stats(values):
    d=[float(x) for x in values if math.isfinite(float(x)) and float(x)>0]
    return {"events":len(values),"positive":len(d),"at_least_350ms":sum(x>=.35 for x in d),
            "at_least_750ms":sum(x>=.75 for x in d),"at_least_1s":sum(x>=1 for x in d),
            "median_ms":round(1000*median(d)) if d else 0,"max_ms":round(1000*max(d)) if d else 0}

def scan_midi(path):
    import mido
    f=mido.MidiFile(path)
    if f.type==2: raise ValueError("Type-2 MIDI independent timelines not supported")
    tempos=[(0,500000)]
    for tr in f.tracks:
        tick=0
        for msg in tr:
            tick+=msg.time
            if msg.type=="set_tempo":tempos.append((tick,msg.tempo))
    ts=sorted(dict(tempos).items())
    ticks=[t for t,_ in ts]; seconds=[0.]
    for j in range(1,len(ts)):
        seconds.append(seconds[-1]+mido.tick2second(ticks[j]-ticks[j-1],f.ticks_per_beat,ts[j-1][1]))
    def sec(t):
        i=max(0,bisect_right(ticks,t)-1)
        return seconds[i]+mido.tick2second(t-ticks[i],f.ticks_per_beat,ts[i][1])
    rows=[]
    for n,tr in enumerate(f.tracks):
        name=tr.name or f"Track {n+1}"
        tick=0; active={}; programs=defaultdict(int); groups=defaultdict(list)
        missing=0
        for msg in tr:
            tick+=msg.time
            if msg.type=="program_change":programs[msg.channel]=msg.program
            elif msg.type=="note_on" and msg.velocity:
                k=msg.channel,msg.note
                if k in active:missing+=1
                active[k]=(tick,programs[msg.channel])
            elif msg.type=="note_off" or msg.type=="note_on":
                k=msg.channel,msg.note
                if k in active:
                    a,p=active.pop(k)
                    if msg.channel!=9:groups[(msg.channel,p)].append(sec(tick)-sec(a))
        for (ch,p),values in groups.items():
            named=any(k in name.casefold() for k in ("vocal","voice","vox","sing","melody","lyric"))
            named_guitar=any(k in name.casefold() for k in ("guitar","bass"))
            inferred=not named_guitar and (52<=p<=55 or 80<=p<=87)
            rows.append({"track":name,"channel":ch+1,"program":p,"vocal_hint":"named" if named else "program_heuristic" if inferred else "other",**stats(values)})
        if missing or active:rows.append({"track":name,"retrigger_or_unclosed":missing+len(active)})
    return rows

def main():
    p=argparse.ArgumentParser()
    p.add_argument("song",help="workspace folder name, workspace directory, analysis.json, or MIDI path")
    args=p.parse_args()
    path=Path(args.song)
    if not path.exists():path=Path("workspace")/path
    if not path.exists():p.error(f"Not found: {path}")
    report={"input":str(path.resolve())}
    if path.is_dir():
        a=path/"analysis.json"
        midi=next((x for x in sorted(path.glob("input.*")) if x.suffix.lower() in (".mid",".midi")),None)
    elif path.suffix.lower()==".json":a=path;midi=None
    else:a=None;midi=path
    if a and a.is_file():
        data=json.loads(a.read_text(encoding="utf-8-sig"));ev=data.get("vocal_events",[])
        report["analysis_vocal_events"]=stats([v.get("duration_sec",0) or 0 for v in ev])
        report["analysis_title"]=data.get("title")
    if midi:
        try:report["midi_tracks"]=scan_midi(midi)
        except Exception as exc:report["midi_error"]=str(exc)
    folder=Path("logs")/"vocal-duration-audit"/datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    folder.mkdir(parents=True)
    dest=folder/"report.json";dest.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2));print("Report:",dest)
if __name__=="__main__":main()
