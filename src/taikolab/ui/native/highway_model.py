"""Cached highway distance map and transport-safe hit scheduling."""
from bisect import bisect_right,bisect_left
from dataclasses import dataclass


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    speed: float
    distance: float
    measure: object


class HighwayTrack:
    def __init__(self,course,offset,target=101.343,normalize=True):
        self.segments=[];self.notes=[];self.rolls=[];active=None
        distance=0.;previous=None
        for m in course.measures:
            start=m.start_sec+offset;end=m.end_sec+offset
            scroll=target*m.scroll/m.bpm if normalize else .5*m.scroll
            speed=m.bpm*round(max(.05,min(10.,scroll)),3)/101.343
            if previous:
                distance=previous.distance+(start-previous.start)*previous.speed
            segment=Segment(start,end,speed,distance,m)
            self.segments.append(segment);previous=segment
            for j,code in enumerate(m.notes):
                if not code:continue
                t=start+(end-start)*j/len(m.notes);d=distance+(t-start)*speed
                if code in (1,2,3,4):self.notes.append((t,d,code))
                elif code in (5,6,7,9):active=(d,code)
                elif code==8 and active is not None:
                    self.rolls.append((active[0],d,active[1]));active=None
        self.starts=[s.start for s in self.segments]
        self.distances=[s.distance for s in self.segments]
        self.note_distances=[n[1] for n in self.notes]
        self.note_times=[n[0] for n in self.notes]
        self.roll_ends=[r[1] for r in self.rolls]

    def segment(self,time):
        if not self.segments:return None
        return self.segments[max(0,bisect_right(self.starts,time)-1)]

    def distance_at(self,time):
        s=self.segment(time)
        return s.distance+(time-s.start)*s.speed if s else 0.

    def time_at_distance(self,distance):
        if not self.segments:return 0.
        segment=self.segments[max(0,bisect_right(self.distances,distance)-1)]
        return segment.start+(distance-segment.distance)/segment.speed

    def visible_notes(self,lo,hi):
        return self.notes[bisect_left(self.note_distances,lo):bisect_right(self.note_distances,hi)]

    def visible_rolls(self,lo,hi):
        start=bisect_left(self.roll_ends,lo);out=[]
        for i in range(start,len(self.rolls)):
            roll=self.rolls[i]
            if roll[0]>hi:break
            out.append(roll)
        return out

    def visible_bars(self,lo,hi):
        a=max(0,bisect_right(self.distances,lo)-1)
        return self.segments[a:bisect_right(self.distances,hi)]


class PlaybackClock:
    """Continuous visual clock with bounded phase correction for coarse Qt samples."""
    def reset(self,raw,now):
        self.raw=raw;self.anchor=now;self.last_now=now;self.visual=raw
        return raw

    def sample(self,raw,now,rate=1.):
        dt=now-self.last_now
        if dt<0 or raw<self.raw-.02 or raw-self.raw>.50 or dt>.30:
            return self.reset(raw,now)
        if raw!=self.raw:
            self.raw=raw;self.anchor=now
        self.last_now=now
        predicted=self.visual+dt*rate
        # Avoid correcting against unchanged samples on every frame.
        projected=raw+min(.32,max(0.,now-self.anchor)*rate)
        error=projected-predicted
        limit=min(.0015,dt*.12)
        correction=max(-limit,min(limit,error*.10))
        self.visual=max(self.visual,min(raw+.32,max(raw-.035,predicted+correction)))
        return self.visual


class AudioClock:
    """Short interpolation for hit crossing; independent of the visual clock."""
    def reset(self,raw,now):
        self.raw=raw;self.anchor=now;self.last=raw
        return raw
    def sample(self,raw,now,rate=1.):
        if raw<self.raw-.02 or raw-self.raw>.50:return self.reset(raw,now)
        if raw!=self.raw:self.raw=raw;self.anchor=now
        self.last=max(self.last,raw+min(.32,max(0.,now-self.anchor)*rate))
        return self.last


class HitCursor:
    """Emit crossed events once; never replay a backlog after a seek/stall."""
    def __init__(self,track):
        self.track=track;self.last=None;self.index=0

    def reset(self,time):
        self.last=time;self.index=bisect_right(self.track.note_times,time)

    def advance(self,time):
        if self.last is None or time<self.last or time-self.last>.15:
            self.reset(time);return []
        end=bisect_right(self.track.note_times,time)
        hits=self.track.notes[self.index:end]
        self.index=end;self.last=time
        return hits
