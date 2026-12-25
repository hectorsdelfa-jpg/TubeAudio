# SegoviaTubeMP3

[![Build](https://github.com/hectorsdelfa-jpg/tube-mp3/actions/workflows/build.yml/badge.svg)](https://github.com/hectorsdelfa-jpg/tube-mp3/actions/workflows/build.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Platforms](https://img.shields.io/badge/Platforms-Windows%20%7C%20macOS%20%7C%20Android-green)
![License](https://img.shields.io/badge/License-MIT-yellow)

App multiplataforma de **Segovia Softworks** para descargar el audio de
YouTube en **MP3** desde una sola base de código Python.

La interfaz está hecha con [Flet](https://flet.dev), así que **la misma app**
funciona en:

- 🪟 **Windows**
- 🍎 **macOS**
- 📱 **Android / iOS (móvil)**

La lógica de descarga está separada de la interfaz: `src/downloader.py`
(yt-dlp + ffmpeg) no sabe nada de la ventana, y `src/main.py` solo pinta
la interfaz y llama a esa lógica.

---

## ⚖️ Aviso legal

Usa esta aplicación **solo con contenido sobre el que tengas derechos**:
tus propios vídeos, obras con licencia **Creative Commons**, dominio
público o material que tengas permiso expreso para descargar.

Descargar material protegido por derechos de autor sin permiso puede
infringir la legislación de propiedad intelectual y las condiciones de
servicio de YouTube. Segovia Softworks no se hace responsable del uso que
cada persona haga de esta herramienta.

---

## ✨ Funciones

- Pegar la URL de un vídeo (o de una playlist) y descargar en MP3.
- Selector de calidad: **128 / 192 / 320 kbps**.
- Interruptor para descargar la **playlist completa** o solo el vídeo.
- Carpeta de salida configurable (por defecto, `Descargas/SegoviaTubeMP3`;
  en Android, la carpeta pública `Download/SegoviaTubeMP3`).
- Barra de progreso, estado en directo y registro de actividad en pantalla.
- MP3 con **miniatura incrustada y metadatos** (título, etc.) vía ffmpeg.
- Tema oscuro e interfaz en español.
- Si falta **ffmpeg** (típico en Android si la build no lo incluye), la app
  muestra un mensaje claro explicándolo, en lugar de cerrarse.

## 🧰 Requisitos

- Python 3.10 o superior.
- **ffmpeg** instalado y en el PATH (necesario para convertir a MP3):
  - Windows: `winget install Gyan.FFmpeg`
  - macOS: `brew install ffmpeg`
  - Linux: `sudo apt install ffmpeg`
  - Android: debe ir incluido en la build; si no está, la app lo avisa.

## ▶️ Ejecutar en desarrollo

```bash
git clone https://github.com/hectorsdelfa-jpg/tube-mp3.git
cd tube-mp3
python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
flet run src/main.py
# Alternativa sin Flet CLI:  python src/main.py
```

## 📦 Compilar cada plataforma

### Automático (recomendado): GitHub Actions

Al hacer **push a `main`** (o lanzar manualmente el workflow desde la
pestaña *Actions* → *Build SegoviaTubeMP3* → *Run workflow*), el workflow
`.github/workflows/build.yml` compila **las tres plataformas a la vez** y
sube cada resultado como *artifact* descargable:

| Job | Sistema | Resultado |
| --- | --- | --- |
| `windows` | `windows-latest` (PyInstaller) | `SegoviaTubeMP3.exe` |
| `macos` | `macos-latest` (PyInstaller) | `SegoviaTubeMP3.app` en un `.zip` |
| `android` | `ubuntu-latest` (`flet build apk`) | APK de Android |

### Manual

**Windows (PyInstaller, ejecutado en Windows):**

```bash
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --windowed --name SegoviaTubeMP3 src/desktop.py
# Resultado: dist\SegoviaTubeMP3\SegoviaTubeMP3.exe
```

**macOS (PyInstaller, ejecutado en macOS):**

```bash
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --windowed --name SegoviaTubeMP3 src/desktop.py
# Resultado: dist/SegoviaTubeMP3.app
```

**Android (Flet, requiere JDK 17 y Flutter, que instala el workflow):**

```bash
pip install -r requirements.txt
flet build apk
# Resultado: build/apk/*.apk
```

> Nota: `flet build windows` / `flet build macos` también existen, pero
> exigen instalar Flutter completo en local. Por eso el workflow usa
> PyInstaller para escritorio (más ligero y robusto) y `flet build apk`
> solo para Android.

## 🗂️ Estructura del proyecto

```text
tube-mp3/
├── .github/workflows/build.yml   # Builds automáticas: Windows, macOS, Android
├── src/
│   ├── downloader.py             # Lógica de descarga (yt-dlp + ffmpeg), sin UI
│   ├── main.py                   # Interfaz Flet (la misma en las 3 plataformas)
│   └── desktop.py                # Entrada de escritorio para PyInstaller
├── requirements.txt              # flet, yt-dlp
├── pyproject.toml                # Config de flet build (com.segoviasoftworks)
├── CHANGELOG.md
├── LICENSE
└── README.md
```

## 👤 Autor

**Segovia Softworks** — Héctor Segovia Delfa.
