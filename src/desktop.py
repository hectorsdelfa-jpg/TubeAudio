"""
desktop.py — Punto de entrada de escritorio (Windows y macOS).

Lo usa PyInstaller en GitHub Actions para generar SegoviaTubeMP3.exe
(Windows) y SegoviaTubeMP3.app (macOS). Lanza la misma app Flet de
main.py en modo escritorio; no duplica lógica ni interfaz.
"""

from __future__ import annotations

import multiprocessing
import sys
from pathlib import Path

# CRÍTICO en Windows con PyInstaller: Flet usa multiprocessing (spawn) para
# su servidor interno. Sin freeze_support(), el .exe hijo se ejecuta entero
# otra vez en bucle (cientos de procesos, ninguna ventana). Debe llamarse
# antes de importar flet y de lanzar la app.
multiprocessing.freeze_support()

# Permite ejecutar tanto desde la raíz del repo como desde src/.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import flet as ft  # noqa: E402

from main import main  # noqa: E402


def _launch() -> None:
    # flet 0.x usa ft.app(target=...); flet 1.x lo sustituyó por ft.run(...).
    app_fn = getattr(ft, "app", None)
    if app_fn is not None:
        app_fn(target=main)
    else:
        ft.run(main)


if __name__ == "__main__":
    _launch()
