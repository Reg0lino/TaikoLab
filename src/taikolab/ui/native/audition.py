"""Optional QtMultimedia audition transport. No audio copies or processing."""
from PySide6.QtCore import Qt,Signal,QSignalBlocker,QUrl
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QSlider,QCheckBox,QComboBox
from .audition_model import audio_path


def clock(ms):
    seconds=max(0,ms)//1000
    return f"{seconds//60:02d}:{seconds%60:02d}"


class Audition(QWidget):
    positionChanged=Signal(int)
    fromBar=Signal()
    followChanged=Signal(bool)
    playbackChanged=Signal(bool)
    transportReset=Signal()

    def __init__(self,parent=None):
        super().__init__(parent)
        self.player=None;self.output=None;self.available=False;self.loaded=False
        root=QVBoxLayout(self);root.setContentsMargins(0,0,0,0);root.setSpacing(4)
        row=QHBoxLayout();self.transport_row=row
        self.play=QPushButton("Play [Space]");self.play.setToolTip("Play or pause the original workspace audio.")
        self.stop=QPushButton("Stop");self.stop.setToolTip("Stop playback and return to the beginning.")
        self.bar=QPushButton("Play from bar");self.bar.setToolTip("Start playback at the first visible measure using the chart audio offset.")
        self.follow=QCheckBox("Follow playhead");self.follow.setChecked(True)
        self.follow.setToolTip("Automatically advance the comparison window as the audio playhead leaves the visible bars.")
        self.loop=QCheckBox("Loop section");self.loop.setToolTip("Repeat the selected saved section while playing.")
        self.rate=QComboBox();self.rate.setToolTip("Audio audition playback speed only.")
        for name,value in (("0.50×",.5),("0.75×",.75),("1.00×",1.),("1.25×",1.25)):self.rate.addItem(name,value)
        self.rate.setCurrentIndex(2)
        self.volume=QSlider(Qt.Orientation.Horizontal);self.volume.setRange(0,100);self.volume.setValue(30);self.volume.setMaximumWidth(95)
        self.volume.setToolTip("Audition volume only. Does not change audio or exports.")
        for b in (self.play,self.stop,self.bar,self.loop,self.follow,self.rate):row.addWidget(b)
        row.addStretch();row.addWidget(QLabel("Music"));row.addWidget(self.volume);self.vol_label=QLabel("30%");row.addWidget(self.vol_label);root.addLayout(row)
        seekrow=QHBoxLayout()
        self.seek=QSlider(Qt.Orientation.Horizontal);self.seek.setRange(0,0);self.seek.setToolTip("Seek within the original audio; drag and release to audition another position.")
        self.time=QLabel("00:00 / 00:00")
        seekrow.addWidget(self.seek,1);seekrow.addWidget(self.time);root.addLayout(seekrow)
        self.message=QLabel("Open an aligned workspace to audition.");self.message.setWordWrap(True);self.message.setObjectName("muted");root.addWidget(self.message)
        try:
            from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
            self.player=QMediaPlayer(self);self.output=QAudioOutput(self)
            self.player.setAudioOutput(self.output);self.output.setVolume(.3)
            self.player.positionChanged.connect(self._position)
            self.player.durationChanged.connect(self._duration)
            self.player.playbackStateChanged.connect(self._state)
            self.player.seekableChanged.connect(self._refresh)
            self.player.errorOccurred.connect(self._error)
            self.available=True
        except (ImportError,OSError,RuntimeError):
            self.message.setText("Audio audition needs PySide6-Addons matching the installed PySide6 version. Chart preview still works.")
        self.play.clicked.connect(self._play_pause);self.stop.clicked.connect(self._stop);self.bar.clicked.connect(self.fromBar)
        self.follow.toggled.connect(self.followChanged)
        self.volume.valueChanged.connect(self._volume);self.rate.currentIndexChanged.connect(self._rate)
        self.seek.sliderMoved.connect(self._scrub);self.seek.sliderReleased.connect(self._seek_released)
        self.seek.valueChanged.connect(self._seek_value)
        self._refresh()

    def load(self,context):
        if not self.available:return
        self.loaded=False;self.player.stop();self.player.setSource(QUrl());self._duration(0);self._position(0);self.transportReset.emit()
        if context is None:self.message.setText("Open an aligned workspace to audition.")
        else:
            try:path=audio_path(context)
            except (ValueError,OSError) as exc:self.message.setText(str(exc))
            else:
                self.loaded=True;self.message.setText(f"Original audio · {path.name}")
                self.player.setSource(QUrl.fromLocalFile(str(path)))
        self._refresh()

    def pause(self):
        if self.available:self.player.pause()

    def _stop(self):
        if self.available:self.player.stop();self.transportReset.emit()

    def _play_pause(self):
        if not self.loaded:return
        if self.is_playing():self.player.pause()
        else:self.player.play()

    def is_playing(self):
        return bool(self.available and self.player.playbackState()==self.player.PlaybackState.PlayingState)

    def seek_ms(self,ms,play=False):
        if not self.loaded or not self.player.isSeekable():return
        value=max(0,min(self.player.duration(),int(ms)))
        self.player.setPosition(value);self._position(value);self.transportReset.emit()
        if play:self.player.play()

    def _rate(self,*_):
        if self.available:self.player.setPlaybackRate(self.rate.currentData());self.transportReset.emit()

    def _volume(self,value):
        self.vol_label.setText(f"{value}%")
        if self.available:self.output.setVolume(value/100)

    def _scrub(self,value):
        self.time.setText(f"{clock(value)} / {clock(self.seek.maximum())}")

    def _seek_released(self):self.seek_ms(self.seek.value())
    def _seek_value(self,value):
        if not self.seek.isSliderDown():self.seek_ms(value)

    def _position(self,ms):
        if not self.seek.isSliderDown():
            with QSignalBlocker(self.seek):self.seek.setValue(ms)
            self._scrub(ms)
            self.positionChanged.emit(ms)

    def _duration(self,ms):
        with QSignalBlocker(self.seek):self.seek.setRange(0,min(2147483647,max(0,ms)))
        self._scrub(self.seek.value());self._refresh()

    def _state(self,*_):
        self.play.setText("Pause [Space]" if self.is_playing() else "Play [Space]");self.playbackChanged.emit(self.is_playing())

    def _error(self,error,message):
        self.loaded=False;self.message.setText(f"Audio unavailable: {message or error}");self._refresh();self.playbackChanged.emit(False)

    def _refresh(self,*_):
        loaded=self.available and self.loaded
        seekable=bool(loaded and self.player.isSeekable())
        for b in (self.play,self.stop,self.volume,self.rate):b.setEnabled(loaded)
        for b in (self.seek,self.bar,self.follow,self.loop):b.setEnabled(seekable)
