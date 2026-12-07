"""Pytest session bootstrap."""

try:
    import torch  # noqa: F401  # Load before numpy/soundfile on Windows to avoid c10.dll init clashes
except Exception:
    pass

