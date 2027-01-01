"""Opt-in PySide6 launcher. The existing desktop remains unchanged."""
import sys

def main():
    try:
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QPalette,QColor
    except ImportError:
        raise SystemExit('Native Studio requires the native-ui extra. Install with: uv pip install -e ".[native-ui]"')
    from taikolab.ui.native.studio import StudioWindow,STYLE
    app=QApplication(sys.argv)
    app.setApplicationName("TaikoLab Native Studio")
    app.setStyle("Fusion")
    palette=QPalette()
    for role,color in ((QPalette.ColorRole.Window,"#101114"),(QPalette.ColorRole.WindowText,"#e5e7eb"),
                       (QPalette.ColorRole.Base,"#14171b"),(QPalette.ColorRole.AlternateBase,"#202329"),
                       (QPalette.ColorRole.Text,"#e5e7eb"),(QPalette.ColorRole.Button,"#1b1e23"),
                       (QPalette.ColorRole.ButtonText,"#e5e7eb"),(QPalette.ColorRole.Highlight,"#266d99"),
                       (QPalette.ColorRole.HighlightedText,"#ffffff")):
        palette.setColor(role,QColor(color))
    app.setPalette(palette);app.setStyleSheet(STYLE)
    window=StudioWindow();window.show()
    return app.exec()

if __name__=="__main__":
    raise SystemExit(main())
