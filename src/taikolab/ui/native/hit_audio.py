"""Short synthetic clicks, independent gain with soft limiting."""
import math
import struct
import tempfile
import wave
from pathlib import Path

RATE=44100


def click_wave(code,gain=1.):
    low=code in (1,3);duration=.075 if low else .042
    start,end=(155.,52.) if low else (1370.,480.)
    volume=.72 if code in (3,4) else .55
    phase=0.;data=bytearray()
    for i in range(int(RATE*duration)):
        t=i/RATE;f=start*(end/start)**(t/duration);phase+=2*math.pi*f/RATE
        env=min(1.,t/.0015)*math.exp(-7*t/duration)
        tone=math.sin(phase) if low else (2/math.pi)*math.asin(math.sin(phase))
        sample=volume*env*tone*gain
        if abs(sample)>.85:sample=math.copysign(.85+.149*(1-math.exp(-(abs(sample)-.85)/.149)),sample)
        data.extend(struct.pack("<h",round(32767*sample)))
    return bytes(data)


class HitAudio:
    def __init__(self,parent):
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QSoundEffect
        self.url=QUrl
        self.temp=tempfile.TemporaryDirectory(prefix="taikolab-clicks-",ignore_cleanup_errors=True)
        self.effects={code:[QSoundEffect(parent) for _ in range(3)] for code in (1,2,3,4)}
        self.bank=None;self.set_volume(2.)

    def set_volume(self,value):
        value=max(0.,min(5.,value));bank=max(1,math.ceil(value))
        if bank!=self.bank:
            self.stop()
            for code,pool in self.effects.items():
                path=Path(self.temp.name)/f"hit-{code}-{bank}.wav"
                if not path.exists():
                    with wave.open(str(path),"wb") as stream:
                        stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(RATE)
                        stream.writeframes(click_wave(code,bank))
                for effect in pool:effect.setSource(self.url.fromLocalFile(str(path)))
            self.bank=bank
        for pool in self.effects.values():
            for effect in pool:effect.setVolume(value/bank)

    def play(self,code):
        pool=self.effects.get(code,[])
        effect=next((e for e in pool if e.isLoaded() and not e.isPlaying()),None)
        if effect is not None:effect.play()

    def stop(self):
        for pool in self.effects.values():
            for effect in pool:
                if effect.isPlaying():effect.stop()
