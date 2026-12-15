from pathlib import Path


def test_wizard_pipeline_log_survives_customizer_navigation():
    static_dir = Path("src/taikolab/ui/static")
    js = (static_dir / "wizard.js").read_text(encoding="utf-8")
    html = (static_dir / "wizard.html").read_text(encoding="utf-8")

    assert 'const BUILD_LOG_SESSION_KEY = "taikolab-build-monitor-log-v1";' in js
    assert "function persistBuildLog()" in js
    assert "function restoreBuildLog()" in js
    assert "sessionStorage.setItem(BUILD_LOG_SESSION_KEY" in js
    assert "sessionStorage.getItem(BUILD_LOG_SESSION_KEY" in js
    assert "restoreBuildLog();" in js
    assert "persistBuildLog();" in js
    assert 'id="consoleLog"' in html
    assert 'id="btnCopyLog"' in html