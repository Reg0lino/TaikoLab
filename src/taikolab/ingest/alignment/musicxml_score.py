"""Read-only MusicXML written-score capture. All positions are rational quarters.

No audio time inference, repeat expansion or score repair occurs here.
Supports score-partwise XML and compressed MXL; unknown geometry is flagged.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import xml.etree.ElementTree as ET
import zipfile

MAX_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class XmlNote:
    offset: F
    duration: F
    voice: str
    staff: str
    pitch: int | None
    instrument: str | None
    percussion: bool
    grace: bool
    tie_stop: bool
    tuplet: tuple[int, int] | None
    articulations: tuple[str, ...]


@dataclass(frozen=True)
class XmlMeasure:
    index: int
    number: str
    meter: tuple[int, int] | None
    beat_groups: tuple[tuple[int, int], ...]
    start: F
    duration: F
    implicit: bool
    notes: tuple[XmlNote, ...]
    tempos: tuple[tuple[F, F], ...]  # offset, quarter notes per minute
    markers: tuple[str, ...]
    navigation: tuple[str, ...]
    fermatas: tuple[F, ...]
    warnings: tuple[str, ...]

    @property
    def nominal_duration(self) -> F | None:
        return F(4 * self.meter[0], self.meter[1]) if self.meter else None


@dataclass(frozen=True)
class XmlPart:
    id: str
    name: str
    measures: tuple[XmlMeasure, ...]


@dataclass(frozen=True)
class XmlScore:
    source_sha256: str
    title: str
    parts: tuple[XmlPart, ...]
    warnings: tuple[str, ...]


def _xml(data: bytes) -> ET.Element:
    if len(data) > MAX_BYTES:
        raise ValueError("MusicXML exceeds 64 MiB limit")
    # Songsterr emits UTF-8. Permit an ordinary external MusicXML DOCTYPE,
    # but reject internal subsets/entity declarations before parsing.
    source = data.decode("utf-8-sig")
    if re.search(r"<!ENTITY\b|<!DOCTYPE[^>]*\[", source, re.I):
        raise ValueError("XML entity declarations/internal DTD subsets are unsupported")
    root = ET.fromstring(source)
    for node in root.iter():
        node.tag = node.tag.rsplit("}", 1)[-1]
    return root


def _member(z: zipfile.ZipFile, name: str) -> bytes:
    if z.namelist().count(name) != 1:
        raise ValueError("Missing or duplicate MXL member: " + name)
    info = z.getinfo(name)
    if info.file_size > MAX_BYTES:
        raise ValueError("MXL member exceeds 64 MiB limit")
    return z.read(info)


def _root(data: bytes) -> ET.Element:
    if data.startswith(b"PK"):
        from io import BytesIO
        with zipfile.ZipFile(BytesIO(data)) as z:
            container = _xml(_member(z, "META-INF/container.xml"))
            paths = container.findall("./rootfiles/rootfile")
            scores = [p for p in paths if p.get("media-type") ==
                      "application/vnd.recordare.musicxml+xml"]
            selected = scores[0] if len(scores) == 1 else (
                paths[0] if len(paths) == 1 else None)
            if selected is None:
                raise ValueError("MXL does not identify a unique score")
            name = selected.get("full-path", "")
            path = PurePosixPath(name)
            if not name or path.is_absolute() or ".." in path.parts or "\\" in name:
                raise ValueError("Unsafe MXL score path")
            return _xml(_member(z, name))
    return _xml(data)


def _number(value: str | None, label: str) -> F:
    try:
        return F(value or "")
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError("Invalid MusicXML " + label) from exc


def _meter(time: ET.Element) -> tuple[tuple[int, int] | None, tuple[tuple[int, int], ...]]:
    beats = time.findall("beats")
    types = time.findall("beat-type")
    if not beats or len(beats) != len(types):
        return None, ()
    groups = tuple((int(n), int(d.text or "")) for b, d in zip(beats, types)
                   for n in (b.text or "").split("+"))
    if any(n <= 0 or d <= 0 for n, d in groups):
        raise ValueError("Invalid MusicXML meter")
    # Different denominators are not collapsed into a guessed time signature.
    if len({d for _, d in groups}) != 1:
        return None, groups
    return (sum(n for n, _ in groups), groups[0][1]), groups


def _pitch(note: ET.Element) -> int | None:
    p = note.find("pitch")
    if p is None:
        return None
    semitones = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
    step = semitones.get(p.findtext("step", ""))
    if step is None:
        return None
    n = 12 * (int(p.findtext("octave", "0")) + 1) + step + F(p.findtext("alter", "0"))
    return int(n) if n.denominator == 1 and 0 <= n <= 127 else None


def _part(part: ET.Element, definition: ET.Element | None) -> XmlPart:
    name = definition.findtext("part-name", "") if definition is not None else ""
    drums = {}
    drum_channels = set()
    if definition is not None:
        for inst in definition.findall("midi-instrument"):
            iid = inst.get("id")
            if inst.findtext("midi-channel") == "10":
                drum_channels.add(iid)
            if inst.find("midi-unpitched") is not None:
                value = int(inst.findtext("midi-unpitched", "0"))
                if not 1 <= value <= 128:
                    raise ValueError("Invalid MIDI-unpitched (expected 1..128)")
                drums[iid] = value - 1
    measures = []
    divisions = None
    meter = None
    groups = ()
    start = F(0)
    for index, bar in enumerate(part.findall("measure")):
        cursor = extent = F(0)
        prev = None
        notes, tempos, markers, navigation, fermatas, warnings = [], [], [], [], [], []
        def duration(element):
            if divisions is None:
                raise ValueError("MusicXML duration before divisions")
            result = _number(element.findtext("duration"), "duration") / divisions
            if result < 0:
                raise ValueError("Negative MusicXML duration")
            return result
        for e in bar:
            tag = e.tag
            if tag == "attributes":
                if e.find("divisions") is not None:
                    divisions = _number(e.findtext("divisions"), "divisions")
                    if divisions <= 0:
                        raise ValueError("Nonpositive MusicXML divisions")
                times = e.findall("time")
                if times:
                    found = [_meter(t) for t in times]
                    if cursor != 0:
                        warnings.append("mid_measure_meter_change")
                    if any(t != found[0] for t in found):
                        warnings.append("conflicting_staff_meters")
                    meter, groups = found[0]
                    if meter is None:
                        warnings.append("unsupported_meter")
                if e.find(".//measure-repeat") is not None:
                    navigation.append("measure-repeat")
            elif tag in ("backup", "forward"):
                cursor += duration(e) * (-1 if tag == "backup" else 1)
                if cursor < 0:
                    raise ValueError("MusicXML backup before measure start")
                extent = max(extent, cursor)
                prev = None
            elif tag == "note":
                grace = e.find("grace") is not None
                chord = e.find("chord") is not None
                dur = F(0) if grace else duration(e)
                voice = e.findtext("voice", "1")
                staff = e.findtext("staff", "1")
                if chord:
                    if prev is None or prev[1:] != (voice, staff):
                        raise ValueError("MusicXML chord without same-voice preceding note")
                    offset = prev[0]
                else:
                    offset = cursor
                    cursor += dur
                    prev = (offset, voice, staff)
                extent = max(extent, offset + dur, cursor)
                if e.find(".//fermata") is not None:
                    fermatas.append(offset)
                if e.find("rest") is not None:
                    continue
                inst = e.find("instrument")
                iid = inst.get("id") if inst is not None else None
                if iid is None and len(drums) == 1:
                    iid = next(iter(drums))
                percussion = (e.find("unpitched") is not None or iid in drums
                              or iid in drum_channels)
                pitch = drums.get(iid) if percussion else _pitch(e)
                if percussion and pitch is None and iid in drum_channels:
                    pitch = _pitch(e)
                tm = e.find("time-modification")
                tuplet = None
                if tm is not None:
                    tuplet = (int(tm.findtext("actual-notes", "0")),
                              int(tm.findtext("normal-notes", "0")))
                    if min(tuplet) <= 0:
                        raise ValueError("Invalid MusicXML tuplet")
                tie_stop = any(t.get("type") == "stop" for t in
                               [*e.findall("tie"), *e.findall("./notations/tied")])
                arts = tuple(a.tag for a in e.findall("./notations/articulations/*"))
                notes.append(XmlNote(offset, dur, voice, staff, pitch, iid, percussion,
                                     grace, tie_stop, tuplet, arts))
            elif tag in ("direction", "sound"):
                sound = e if tag == "sound" else e.find("sound")
                offset = e.findtext("offset")
                direction_offset = e.find("offset")
                if sound is not None and direction_offset is not None and direction_offset.get("sound") == "no":
                    offset = None
                if sound is not None and sound.find("offset") is not None:
                    offset = sound.findtext("offset")
                if offset is not None and divisions is None:
                    raise ValueError("MusicXML offset before divisions")
                pos = cursor + (_number(offset, "offset") / divisions if offset is not None else 0)
                if sound is not None:
                    if "tempo" in sound.attrib:
                        bpm = _number(sound.get("tempo"), "tempo")
                        if bpm > 0:
                            tempos.append((pos, bpm))
                        else:
                            warnings.append("nonpositive_tempo")
                    for key in ("dacapo", "dalsegno", "tocoda", "fine", "segno", "coda", "forward-repeat"):
                        if key in sound.attrib:
                            navigation.append(key + "=" + sound.attrib[key])
                markers.extend(t.text.strip() for t in e.findall("./direction-type/rehearsal")
                               if t.text and t.text.strip())
                met = e.find("./direction-type/metronome")
                if met is not None and (sound is None or "tempo" not in sound.attrib):
                    # Only simple beat-unit + numeric per-minute markings.
                    units = {"whole": F(4), "half": F(2), "quarter": F(1),
                             "eighth": F(1,2), "16th": F(1,4), "32nd": F(1,8)}
                    unit = units.get(met.findtext("beat-unit", ""))
                    try:
                        bpm = F(met.findtext("per-minute", ""))
                    except (ValueError, ZeroDivisionError):
                        bpm = F(0)
                    if unit is not None and bpm > 0 and len(met.findall("beat-unit")) == 1:
                        dots = len(met.findall("beat-unit-dot"))
                        tempos.append((pos, bpm * unit * sum(F(1, 2**i) for i in range(dots+1))))
                    else:
                        warnings.append("visual_metronome_not_converted")
                if e.find("./direction-type/segno") is not None or e.find("./direction-type/coda") is not None:
                    navigation.append("visual_navigation")
            elif tag == "barline":
                for sub in e:
                    if sub.tag == "repeat":
                        navigation.append("repeat:" + sub.get("direction", "?") +
                                          ":" + sub.get("times", "default"))
                    elif sub.tag == "ending":
                        navigation.append("ending:" + sub.get("number", "?") +
                                          ":" + sub.get("type", "?"))
                    elif sub.tag == "fermata":
                        fermatas.append(extent)
        nominal = F(4 * meter[0], meter[1]) if meter else None
        if meter is None:
            warnings.append("missing_or_unsupported_meter")
        if extent <= 0:
            warnings.append("empty_geometry")
        if nominal is not None and extent != nominal:
            warnings.append("partial_measure" if extent < nominal else "overfull_measure")
        if any(p < 0 or p > extent for p, _ in tempos):
            warnings.append("tempo_outside_measure")
        measures.append(XmlMeasure(index, bar.get("number", str(index+1)), meter, groups,
                                   start, extent, bar.get("implicit") == "yes", tuple(notes),
                                   tuple(tempos), tuple(markers), tuple(navigation),
                                   tuple(fermatas), tuple(dict.fromkeys(warnings))))
        start += extent
    return XmlPart(part.get("id", ""), name, tuple(measures))


def read_musicxml(path: str | Path) -> XmlScore:
    path = Path(path)
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("MusicXML file exceeds 64 MiB limit")
    try:
        root = _root(data)
    except (ET.ParseError, UnicodeError, zipfile.BadZipFile, KeyError, RuntimeError) as exc:
        raise ValueError("Unreadable MusicXML: " + str(exc)) from exc
    if root.tag != "score-partwise":
        raise ValueError("Expected score-partwise MusicXML; timewise is not supported")
    defs = {p.get("id"): p for p in root.findall("./part-list/score-part")}
    parts = tuple(_part(p, defs.get(p.get("id"))) for p in root.findall("part"))
    if not parts or not all(p.measures and p.id for p in parts):
        raise ValueError("MusicXML requires nonempty score parts and IDs")
    if len({p.id for p in parts}) != len(parts):
        raise ValueError("Duplicate MusicXML part IDs")
    warnings = []
    if root.find(".//miscellaneous-field[@name='songsterr-directions-v1']") is not None:
        warnings.append("songsterr_private_directions_present_not_interpreted")
    return XmlScore(sha256(data).hexdigest(), root.findtext("./work/work-title",
                    root.findtext("movement-title", "")), parts, tuple(warnings))
