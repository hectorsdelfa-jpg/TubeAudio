"""
desktop.py — Punto de entrada de escritorio (Windows y macOS).

Lo usa PyInstaller en GitHub Actions para generar SegoviaTubeMP3.exe
(Windows) y SegoviaTubeMP3.app (macOS). Lanza la misma app Flet de
main.py en modo escritorio; no duplica lógica ni interfaz.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Permite ejecutar tanto desde la raíz del repo como desde src/.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import flet as ft  # noqa: E402

from main import main  # noqa: E402


if __name__ == "__main__":
    ft.app(target=main)
