"""Populate CPU fill evidence for one existing Studio workspace without realigning."""
import argparse
import datetime
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parent

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace",help="Existing Studio workspace folder name")
    args=parser.parse_args()
    workspace=(ROOT/"workspace").resolve()
    folder=(workspace/args.workspace).resolve()
    if folder.parent!=workspace or not (folder/"analysis.json").is_file():
        parser.error("Choose an existing folder in studio_next/workspace.")
    os.environ["CUDA_VISIBLE_DEVICES"]="-1"
    sys.path.insert(0,str(ROOT/"src"))
    from taikolab.schemas import SongAnalysis,StemPaths
    from taikolab.ingest.tab_sync import _transcribe_real_drums_for_alignment
    path=folder/"analysis.json"
    raw=path.read_bytes()
    data=json.loads(raw)
    analysis=SongAnalysis.model_validate(data)
    audio=(folder/analysis.audio_path).resolve()
    if not audio.is_file() or not audio.is_relative_to(folder):
        parser.error("The staged audio file is unavailable in that Studio workspace.")
    hits=_transcribe_real_drums_for_alignment(audio,StemPaths(),analysis.duration_sec)
    data["audio_drum_hits"]=[h.model_dump(mode="json") for h in hits if h.source!="tab" and 0<=h.time_sec<=analysis.duration_sec]
    SongAnalysis.model_validate(data)
    if path.read_bytes()!=raw:
        raise SystemExit("Analysis changed during capture. Close Studio and retry; no files changed.")
    stamp=datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup=folder/("analysis.before-audio-evidence-"+stamp+".bak")
    backup.write_bytes(raw)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=folder,delete=False) as f:
        tmp=Path(f.name)
        json.dump(data,f,indent=2)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    print(f"Saved {len(data['audio_drum_hits'])} CPU audio hits. Timing, MIDI and chart untouched.")

if __name__=="__main__":main()
