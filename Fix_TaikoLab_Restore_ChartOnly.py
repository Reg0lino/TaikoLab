"""Restore chart-only trim in the shared editor audio helper."""
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import sys

path = Path("src/taikolab/ui/server.py")
old = """        return source_path
    try:
        return render_tail_audio("""
new = """        return source_path
    # A shared chart endpoint alone must leave the recording intact.
    if fade_duration_sec is None:
        return source_path
    try:
        return render_tail_audio("""

def repair():
    if subprocess.check_output(["git", "branch", "--show-current"], text=True).strip() != "fix/unified-tail-trim":
        sys.exit("Expected branch fix/unified-tail-trim. No changes made.")
    data = path.read_bytes()
    prefix, found, tail = data.partition(b"def _render_trimmed_audio(")
    body, end, rest = tail.partition(b"except AudioEditError")
    if not found or not end or b"\ndef " in body:
        sys.exit("Cannot identify the audio helper. No changes made.")
    newline = b"\r\n" if b"\r\n" in body else b"\n"
    before, after = [s.encode().replace(b"\n", newline) for s in (old, new)]
    if after in body:
        print("Chart-only guard already present.", flush=True)
        return
    if body.count(before) != 1:
        sys.exit("Unexpected audio helper. No changes made.")
    result = prefix + found + body.replace(before, after, 1) + end + rest
    compile(result, str(path), "exec")
    folder = Path(".taikolab_patch_backup") / datetime.now().strftime("restore-audio-%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    shutil.copy2(path, folder / path.name)
    if path.read_bytes() != data:
        sys.exit("Source changed during patch. No changes made.")
    temp = folder / "server.tmp"
    temp.write_bytes(result)
    temp.replace(path)
    print("Restored chart-only trim. Backup:", folder, flush=True)

if __name__ == "__main__":
    repair()
    for args in [["tests/test_tail_trim.py", "tests/test_editor_naming_safety.py"], []]:
        if subprocess.call([sys.executable, "-m", "pytest", "-q", *args]):
            sys.exit("Test failure. Keep changes for review and do not merge.")
    subprocess.run(["git", "diff", "--check"],check=True)
    subprocess.run(["git", "status", "--short"],check=True)
