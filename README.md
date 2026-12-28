# TubeAudio

[![Build](https://github.com/hectorsdelfa-jpg/TubeAudio/actions/workflows/build.yml/badge.svg)](https://github.com/hectorsdelfa-jpg/TubeAudio/actions/workflows/build.yml)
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

## ⬇️ Descargar la app (sin instalar nada)

1. Ve a la pestaña **[Releases](https://github.com/hectorsdelfa-jpg/TubeAudio/releases)**
   de este repositorio.
2. Descarga el archivo de tu plataforma:
   - 🪟 **Windows:** `TubeAudio-Windows.zip` → descomprimir y abrir
     `TubeAudio.exe`.
   - 🍎 **macOS:** `TubeAudio-macOS.zip` → descomprimir y abrir
     `TubeAudio.app` (si Gatekeeper lo frena por no estar firmado:
     clic derecho → Abrir).
   - 📱 **Android:** el archivo `.apk` → instalarlo en el móvil
     (puede pedir permitir «instalar apps desconocidas» para el navegador).
3. Listo: **no hay que instalar Python, ni yt-dlp, ni ffmpeg.**

> Las builds de **Windows y macOS llevan ffmpeg INCLUIDO** dentro del
> paquete: la app lo encuentra sola al arrancar y convierte a MP3 sin
> que instales nada.
>
> 📱 **Android, con honestidad:** el APK de Flet no incluye ffmpeg de
> serie. La app busca un ffmpeg empaquetado en `assets/ffmpeg/` dentro
> del paquete; si no lo hay (o Android impide ejecutarlo, algo que solo
> se puede confirmar en un móvil real), la app **no falla**: descarga el
> audio y lo guarda en su **formato original** (m4a/webm), avisándolo
> en pantalla con el mensaje «Sin ffmpeg en el móvil: guardado en
> formato original…». La conversión a MP3 garantizada hoy es la de las
> versiones de escritorio.
>
> En las ejecuciones normales de GitHub Actions (sin tag), los mismos
> archivos quedan como *artifacts* descargables en la pestaña *Actions*.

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
- Carpeta de salida configurable con selector de carpetas (por defecto,
  la carpeta de `Música` del sistema; en Android, `Music/TubeAudio`).
  La carpeta elegida se guarda y se mantiene entre arranques.
- Barra de progreso, estado en directo y registro de actividad en pantalla.
- MP3 con **miniatura incrustada y metadatos** (título, etc.) vía ffmpeg.
- Tema oscuro e interfaz en español.
- **Reproductor completo (v3.0)**: pestaña «Reproductor» con
  «Reproduciendo ahora» (carátula grande y fondo con el color de la
  portada), letras sincronizadas .lrc en modo karaoke, playlists
  locales, cola editable con «Reproducir siguiente», marcadores por
  canción, temporizador con fundido, mix local, estadísticas
  («Tu Wrapped») y explorador con filtros. Mini-barra de
  reproducción siempre visible mientras suena algo.
- Búsqueda automática de ffmpeg: primero el **empaquetado con la app**
  (las builds oficiales de Windows/macOS traen **ffmpeg y ffprobe**
  dentro, en `src/bin/`, y el workflow comprueba que ambos quedaron
  en el artefacto) y después el del sistema (PATH). Si algún día
  faltara ffprobe, la descarga no falla: se guarda sin incrustar
  con ffmpeg y las etiquetas se escriben con el respaldo interno
  (mutagen), con aviso en la Consola.
- En Android, si no hay ffmpeg utilizable, guarda el audio en su
  **formato original** (m4a/webm) y lo avisa en pantalla, en lugar de
  cerrarse o dar un error.

## 🧰 Requisitos

- Para **usar las descargas oficiales** (Releases): ninguno. Windows y
  macOS ya incluyen ffmpeg dentro del paquete.
- Solo para **ejecutar desde el código fuente** necesitas:
  - Python 3.10 o superior y `pip install -r requirements.txt`.
  - **ffmpeg** instalado y en el PATH (para convertir a MP3):
    - Windows: `winget install Gyan.FFmpeg`
    - macOS: `brew install ffmpeg`
    - Linux: `sudo apt install ffmpeg`
  - En Android desde el código: sin un ffmpeg en `assets/ffmpeg/`, la
    app usa el respaldo de formato original descrito arriba.

## ▶️ Ejecutar en desarrollo

```bash
git clone https://github.com/hectorsdelfa-jpg/TubeAudio.git
cd TubeAudio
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
pestaña *Actions* → *Build TubeAudio* → *Run workflow*), el workflow
`.github/workflows/build.yml` compila **las tres plataformas a la vez** y
sube cada resultado como *artifact* descargable. Los jobs de escritorio
descargan un ffmpeg estático (BtbN en Windows, evermeet.cx en macOS) y
lo **empaquetan dentro** de la app con PyInstaller. Al publicar un
**tag** (p. ej. `v1.1.0`), los mismos archivos se adjuntan además a la
**GitHub Release** de ese tag, que es la descarga fácil para cualquiera.

| Job | Sistema | Resultado |
| --- | --- | --- |
| `windows` | `windows-latest` (PyInstaller, ffmpeg de BtbN incluido) | `TubeAudio.exe` / `TubeAudio-Windows.zip` |
| `macos` | `macos-latest` (PyInstaller, ffmpeg de evermeet incluido) | `TubeAudio.app` en `TubeAudio-macOS.zip` |
| `android` | `ubuntu-latest` (`flet build apk`) | APK de Android |

### Manual

**Windows (PyInstaller, ejecutado en Windows):**

```bash
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --windowed --name TubeAudio src/desktop.py
# Resultado: dist\TubeAudio\TubeAudio.exe
```

**macOS (PyInstaller, ejecutado en macOS):**

```bash
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --windowed --name TubeAudio src/desktop.py
# Resultado: dist/TubeAudio.app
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
TubeAudio/
├── .github/workflows/build.yml   # Builds automáticas: Windows, macOS, Android
├── src/
│   ├── downloader.py             # Lógica de descarga (yt-dlp + ffmpeg), sin UI
│   ├── main.py                   # Interfaz Flet (la misma en las 3 plataformas)
│   └── desktop.py                # Entrada de escritorio para PyInstaller
├── assets/ffmpeg/                # (Opcional) ffmpeg estático Android arm64
├── requirements.txt              # flet, yt-dlp
├── pyproject.toml                # Config de flet build (com.segoviasoftworks)
├── CHANGELOG.md
├── LICENSE
└── README.md
```

## 👤 Autor

**Segovia Softworks** — Héctor Segovia Delfa.
