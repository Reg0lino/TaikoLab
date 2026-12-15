from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_standard_requirements_use_cpu_torch_and_omit_demucs_cuda():
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    constraints = (ROOT / "deployment" / "cpu-constraints.txt").read_text(encoding="utf-8")

    assert "download.pytorch.org/whl/cpu" in requirements
    assert "cu126" not in requirements
    assert "demucs" not in requirements
    assert "torch==2.10.0+cpu" in constraints
    assert "torchaudio==2.10.0+cpu" in constraints
    assert "-e .[audio,analysis,ui,desktop,tab]" in requirements


def test_ml_requirements_keep_cuda_and_demucs():
    requirements = (ROOT / "requirements-ml.txt").read_text(encoding="utf-8")
    constraints = (ROOT / "deployment" / "gpu-constraints.txt").read_text(encoding="utf-8")

    assert "download.pytorch.org/whl/cu126" in requirements
    assert "demucs" in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "-e .[audio,analysis,ml,ui,desktop,tab]" in requirements
    assert "torch==2.10.0+cu126" in constraints


def test_standard_is_the_installer_default_and_hides_gpu_picker():
    setup = (ROOT / "scripts" / "setup_deployment.ps1").read_text(encoding="utf-8")
    wizard = (ROOT / "src" / "taikolab" / "ui" / "wizard.py").read_text(encoding="utf-8")

    assert '[string]$Edition = "Standard"' in setup
    assert 'if not self.ml_features_enabled:' in wizard
    assert 'text="Analysis Mode"' in wizard
    assert 'text="Alignment / GPU Mode"' in wizard

def test_deployment_zip_preselects_requested_edition_and_installer_reads_marker():
    builder = (ROOT / "scripts" / "create_deployment_zip.ps1").read_text(encoding="utf-8-sig")
    setup = (ROOT / "scripts" / "setup_deployment.ps1").read_text(encoding="utf-8")

    assert '[string]$Edition = "Standard"' in builder
    assert 'TaikoLab-$Edition-Deployment-$Stamp.zip' in builder
    assert 'Set-Content -LiteralPath (Join-Path $Stage ".taikolab-edition") -Value $Edition' in builder
    assert '".taikolab-edition"' in builder
    assert '"run_app.bat"' in builder
    assert 'if (-not $EditionWasExplicit -and (Test-Path -LiteralPath $EditionMarker -PathType Leaf))' in setup
    assert '$Edition = $SavedEdition' in setup
