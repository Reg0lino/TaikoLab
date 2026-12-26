"""Simulator-only startup padding; never modify working audio or chart grids."""
from __future__ import annotations

import argparse
import os
import re
import shutil
import tempfile
import wave
from decimal import Decimal, InvalidOperation
from pathlib import Path

SECONDS = Decimal("2.000")
MARKER = "// TaikoLab audio preroll: 2.000 seconds"
AUDIO_SUFFIX = ".taikolab-preroll-2000ms.wav"
HEADER = re.compile(r"^(\s*)([A-Za-z][A-Za-z0-9_]*)\s*:\s*(.*)$")


def decode(raw: bytes):
    for enc in ("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8", "cp932"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            pass
    raise ValueError("Unsupported TJA text encoding.")


def headers(raw: bytes):
    text, _ = decode(raw)
    result = {}
    for line in text.splitlines():
        if line.strip().upper().startswith("#START"):
            break
        m = HEADER.match(line)
        if m:
            result.setdefault(m[2].upper(), []).append(m[3].split("//", 1)[0].strip())
    return result


def marked(raw: bytes) -> bool:
    return MARKER in decode(raw)[0].splitlines()


def inspect_preroll(tja: Path | None) -> int | None:
    """Return actual exported marker status, or None when there is no readable TJA."""
    if tja is None:
        return None
    try:
        if not tja.is_file():
            return None
        raw = tja.read_bytes()
        if not marked(raw):
            return 0
        h = headers(raw)
        if len(h.get("WAVE", [])) != 1:
            return None
        audio = tja.parent / h["WAVE"][0].replace("\\", "/")
        # A marker without its referenced audio must not appear as an applied repair.
        if not audio.is_file():
            return None
        with wave.open(str(audio), "rb") as wav:
            frames = 2 * wav.getframerate()
            if wav.getnframes() <= frames:
                return None
            width = wav.getsampwidth()
            silence = (b"\x80" if width == 1 else b"\x00" * width) * wav.getnchannels()
            if wav.readframes(frames) != silence * frames:
                return None
        return 2
    except (OSError, ValueError, wave.Error, EOFError):
        return None


def video_reference(raw: bytes):
    h = headers(raw)
    vals = [(key, val) for key in ("BGMOVIE", "BGVIDEO") for val in h.get(key, []) if val]
    return vals[0] if vals else None


def _number(value: str):
    try:
        x = Decimal(value.strip())
        if not x.is_finite():
            raise ValueError
        return x
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Unsupported timing header: {value!r}") from exc


def compensated_tja(raw: bytes, *, wave_name: str | None = None) -> bytes:
    """Change timing headers only. Preserve original encoding, lines and note body."""
    if marked(raw):
        raise ValueError("This TJA already contains the startup preroll marker.")
    text, enc = decode(raw)
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    found = {"OFFSET": 0, "DEMOSTART": 0, "WAVE": 0}
    for idx, line in enumerate(lines):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        m = HEADER.match(stripped)
        if not m:
            continue
        key = m[2].upper()
        if key not in found:
            continue
        value, sep, comment = m[3].partition("//")
        if key in found:
            found[key] += 1
        if key == "OFFSET":
            val = format(_number(value) - SECONDS, "f")
        elif key == "DEMOSTART":
            val = format(_number(value) + SECONDS, "f")
        elif key == "WAVE" and wave_name is not None:
            val = wave_name
        else:
            continue
        lines[idx] = f"{m[1]}{m[2]}:{val}" + (" //" + comment if sep else "") + ending
    if found["OFFSET"] != 1 or found["WAVE"] != 1 or found["DEMOSTART"] > 1:
        raise ValueError("Expected a single global OFFSET/WAVE and at most one DEMOSTART; nothing changed.")
    # Insert marker immediately after header OFFSET rather than before TITLE.
    index = next(i for i, line in enumerate(lines) if re.match(r"^\s*OFFSET\s*:", line, re.I))
    if not lines[index].endswith(("\r", "\n")):
        lines[index] += newline
    lines.insert(index + 1, MARKER + newline)
    if not found["DEMOSTART"]:
        lines.insert(index + 2, "DEMOSTART:2.000" + newline)
    return "".join(lines).encode(enc)


def pad_pcm_wav(source: Path, destination: Path) -> None:
    """Prepend exactly two seconds of silence, then copy original PCM bytes unchanged."""
    with wave.open(str(source), "rb") as src:
        width, channels, rate, count = src.getsampwidth(), src.getnchannels(), src.getframerate(), src.getnframes()
        if width not in (1, 2, 3, 4) or channels < 1 or rate < 1 or count < 1 or src.getcomptype() != "NONE":
            raise ValueError("Expected an uncompressed integer PCM WAV.")
        with wave.open(str(destination), "wb") as dst:
            dst.setparams(src.getparams())
            silence_frame = (b"\x80" if width == 1 else b"\0" * width) * channels
            dst.writeframesraw(silence_frame * (2 * rate))
            copied = 0
            while chunk := src.readframes(65536):
                dst.writeframesraw(chunk)
                copied += len(chunk)
            if copied != count * width * channels:
                raise ValueError("Truncated source WAV.")
    with wave.open(str(destination), "rb") as result:
        if result.getnframes() != count + 2 * rate:
            raise ValueError("Unexpected padded WAV duration.")


def export_preroll(tja: Path, audio: Path, *, strict: bool = False) -> bool:
    """Operate on staged fresh export only, never on a workspace or imported TJA."""
    raw = tja.read_bytes()
    if marked(raw):
        print("[TaikoLab Audio] Existing preroll marker; left unchanged.")
        return False
    if video_reference(raw):
        print("[TaikoLab Audio] Background video preserved unchanged; check sync after preroll.")
    transformed = compensated_tja(raw)
    padded = audio.with_name("preroll-stage.wav")
    try:
        try:
            pad_pcm_wav(audio, padded)
        except (wave.Error, EOFError, ValueError) as exc:
            # Existing float WAVs or unsupported WAV variants continue exporting unchanged.
            if strict:
                raise ValueError(f"Startup preroll requires a readable integer PCM WAV: {exc}") from exc
            print(f"[TaikoLab Audio] Preroll skipped for unsupported WAV: {exc}")
            return False
        os.replace(padded, audio)
        tja.write_bytes(transformed)
    finally:
        padded.unlink(missing_ok=True)
    print("[TaikoLab Audio] Simulator preroll: +2.000s silence; OFFSET -2.000s; DEMOSTART +2.000s.")
    return True


def repair(tja: Path, *, apply: bool) -> str:
    tja = tja.resolve()
    raw = tja.read_bytes()
    if marked(raw):
        return "Already padded; no changes."
    h = headers(raw)
    if len(h.get("WAVE", [])) != 1:
        raise ValueError("Expected one WAVE header.")
    source = (tja.parent / h["WAVE"][0].replace("\\", "/")).resolve()
    if source.suffix.lower() != ".wav" or not source.is_file():
        raise ValueError("Repair supports existing PCM WAV files only.")
    if source.name.lower().endswith(AUDIO_SUFFIX):
        raise ValueError("Audio appears padded but chart marker is missing; inspect manually.")
    output = tja.parent / (source.stem + AUDIO_SUFFIX)
    video = video_reference(raw)
    transformed = compensated_tja(raw, wave_name=output.name)
    video_warning = " Background video unchanged; it may lead by 2 seconds." if video else ""
    backup = tja.with_name(tja.name + ".before-preroll.bak")
    for path in (output, backup):
        if path and path.exists():
            raise ValueError(f"Refusing to overwrite {path.name}.")
    with wave.open(str(source), "rb") as wav:
        if wav.getnframes() < 1:
            raise ValueError("Empty WAV.")
    if not apply:
        return f"Would create {output.name}; adjust OFFSET/DEMOSTART; retain originals." + video_warning
    published = []
    with tempfile.TemporaryDirectory(prefix=".taikolab-preroll-", dir=tja.parent) as d:
        stage = Path(d)
        staged_audio = stage / output.name
        pad_pcm_wav(source, staged_audio)
        staged_tja = stage / tja.name
        staged_tja.write_bytes(transformed)
        if tja.read_bytes() != raw:
            raise ValueError("TJA changed during processing; close editing applications and retry.")
        try:
            # Exclusive creation to avoid replacing existing assets.
            for target in (output,):
                if target:
                    with target.open("xb") as dest:
                        published.append(target)
                        with (stage / target.name).open("rb") as src:
                            shutil.copyfileobj(src, dest)
            with backup.open("xb") as f:
                published.append(backup)
                f.write(raw)
            os.replace(staged_tja, tja)
        except BaseException:
            for path in reversed(published):
                path.unlink(missing_ok=True)
            raise
    return f"Repaired; originals retained; TJA backup: {backup.name}." + video_warning


def main():
    parser = argparse.ArgumentParser(description="Repair selected existing exported TaikoLab songs, without rebuilding.")
    parser.add_argument("charts", nargs="+", type=Path, help="Exact simulator .tja files, not workspace files")
    parser.add_argument("--apply", action="store_true", help="Actually write changes (default is inspection only)")
    args = parser.parse_args()
    failed = False
    for path in args.charts:
        try:
            if path.suffix.lower() != ".tja" or not path.is_file():
                raise ValueError("Give an exact existing simulator .tja path.")
            if any((p / "analysis.json").exists() for p in (path.parent, *path.parent.parents)):
                raise ValueError("Refusing to modify a TaikoLab analysis workspace; choose the simulator copy.")
            print(f"{path}: {repair(path, apply=args.apply)}")
        except (OSError, ValueError, wave.Error, EOFError) as exc:
            failed = True
            print(f"{path}: SKIPPED — {exc}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
