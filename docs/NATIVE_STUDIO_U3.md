# U3 — Native audio audition

U3 adds an optional read-only transport to Chart Preview. In the existing venv:

```powershell
$qt = & .\.venv\Scripts\python.exe -c "import PySide6; print(PySide6.__version__)"
& .\.venv\Scripts\python.exe -m pip install "PySide6-Addons==$qt"
```

The version must match the installed Essentials. The Source Inspector and
Chart Preview still work if multimedia is absent. This optional dependency
does not affect the old launcher or introduce ML/GPU analysis.

Open an aligned workspace and build a candidate if desired. Play, pause, stop,
seek, click either comparison lane, or Play from bar. The amber playhead is
shared by both lanes. Follow playhead advances the visible measure window.
Audio uses the original analysis file and published chart offset, not exported
preroll. This is untrimmed source audition, not a render of chart hits or the
exported audio fade. Switching away, scanning, generating, or closing pauses
playback. No workspace, chart, or audio files are modified.
