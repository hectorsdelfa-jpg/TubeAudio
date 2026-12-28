"""
downloader.py — Lógica de descarga de TubeAudio (sin interfaz gráfica).

Este módulo es independiente de la UI: puede usarse desde la app Flet,
desde la versión de escritorio o desde un script/consola.

Usa yt-dlp para extraer el audio y ffmpeg para convertirlo a MP3,
incrustar la miniatura y escribir los metadatos (título, artista, etc.).

AVISO LEGAL: usa esta herramienta solo con contenido sobre el que tengas
derechos (tus propios vídeos, obras con licencia Creative Commons,
dominio público, etc.). Descargar material protegido sin permiso puede
infringir los derechos de autor y las condiciones de servicio de YouTube.

Nota de diseño: yt_dlp se importa de forma diferida (dentro de download())
para que este módulo pueda importarse —y probarse— aunque yt-dlp todavía
no esté instalado. La construcción de opciones no necesita red ni yt-dlp.
"""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

# Calidades de audio permitidas (kbps). La UI ofrece exactamente estas
# tres, en este orden (la mejor primero). Desde v1.5.0 la calidad por
# defecto es SIEMPRE la máxima (320): es lo que pidió Héctor para que
# nadie tenga que tocar nada.
QUALITIES: dict[str, str] = {
    "320": "320",
    "192": "192",
    "128": "128",
}
DEFAULT_QUALITY = "320"

# Calidades en Android: sin ffmpeg no hay conversión a MP3, así que se
# guarda el audio ORIGINAL de YouTube tal cual. Dos opciones: la máxima
# calidad real que entregue YouTube (M4A u Opus, sin pérdida por
# reconversión) o una versión ligera que ocupa menos espacio.
ANDROID_QUALITY_MAX = "max"
ANDROID_QUALITY_LIGHT = "light"
ANDROID_QUALITIES: list[str] = [ANDROID_QUALITY_MAX, ANDROID_QUALITY_LIGHT]
ANDROID_FORMATS: dict[str, str] = {
    ANDROID_QUALITY_MAX: "bestaudio[ext=m4a]/bestaudio",
    ANDROID_QUALITY_LIGHT: (
        "worstaudio[ext=m4a]/bestaudio[abr<=96]/worstaudio/bestaudio"
    ),
}
DEFAULT_ANDROID_QUALITY = ANDROID_QUALITY_MAX


def normalize_android_quality(quality: str | None) -> str:
    """'max' o 'light'; cualquier otra cosa cae en la máxima."""
    return quality if quality in ANDROID_FORMATS else ANDROID_QUALITY_MAX


# Formato y modo de calidad en escritorio (v1.6.3): MP3 convertido con
# ffmpeg (192 kbps en máxima, 128 en ahorro), o el audio nativo M4A /
# WebM de YouTube sin recodificar, con su selector según el modo.
AUDIO_FORMATS = ("mp3", "m4a", "webm")
QUALITY_MODES = ("max", "save")
DEFAULT_AUDIO_FORMAT = "mp3"
DEFAULT_QUALITY_MODE = "max"
MP3_BITRATES = {"max": "192", "save": "128"}
NATIVE_SELECTORS = {
    ("m4a", "max"): "bestaudio[ext=m4a]/bestaudio",
    ("m4a", "save"): (
        "bestaudio[ext=m4a][abr<=96]/worstaudio[ext=m4a]"
        "/bestaudio[abr<=96]/bestaudio"
    ),
    ("webm", "max"): "bestaudio[ext=webm]/bestaudio",
    ("webm", "save"): (
        "bestaudio[ext=webm][abr<=96]/worstaudio[ext=webm]"
        "/bestaudio[abr<=96]/bestaudio"
    ),
}


def normalize_audio_format(value) -> str:
    """'mp3', 'm4a' o 'webm'; cualquier otra cosa cae en 'mp3'."""
    fmt = str(value or "").strip().lower()
    return fmt if fmt in AUDIO_FORMATS else DEFAULT_AUDIO_FORMAT


def normalize_quality_mode(value) -> str:
    """'max' o 'save'; cualquier otra cosa cae en 'max'."""
    mode = str(value or "").strip().lower()
    return mode if mode in QUALITY_MODES else DEFAULT_QUALITY_MODE

# Callback de progreso: recibe (estado, porcentaje | None, texto)
# estado: "downloading" | "processing" | "finished" | "error"
ProgressCallback = Callable[[str, Optional[float], str], None]


class DownloadError(Exception):
    """Error controlado de descarga (mensaje listo para mostrar al usuario)."""


@dataclass
class DownloadResult:
    """Resultado de una descarga completada."""

    title: str = ""
    files: list[str] = field(default_factory=list)
    output_dir: str = ""
    playlist_count: Optional[int] = None
    # False cuando no había ffmpeg (Android sin ffmpeg empaquetado) y el
    # audio se guardó en su formato original (m4a/webm) sin convertir.
    converted_to_mp3: bool = True
    # Nota lista para mostrar en la UI cuando algo no fue lo estándar
    # (p. ej. el aviso del formato original en Android).
    format_note: str = ""


# ---------------------------------------------------------------------------
# Utilidades de entorno
# ---------------------------------------------------------------------------

def is_android() -> bool:
    """
    Detección pragmática de Android.

    Cubre los indicios que dejan los runtimes habituales de Python en
    Android (Flet/Flutter, Kivy/python-for-android, Chaquopy…): variables
    de entorno ANDROID_*, sys.platform == "android" y, en builds recientes
    de CPython para Android, sys.getandroidapilevel().
    """
    if sys.platform == "android":
        return True
    if hasattr(sys, "getandroidapilevel"):
        return True
    for var in ("ANDROID_ARGUMENT", "ANDROID_PRIVATE", "ANDROID_APP_PATH",
                "ANDROID_STORAGE", "KIVY_BUILD"):
        if os.environ.get(var):
            return True
    return False


# Nombres del binario según la plataforma (se buscan ambos por seguridad).
_FFMPEG_NAMES = ("ffmpeg.exe", "ffmpeg") if os.name == "nt" else ("ffmpeg", "ffmpeg.exe")


def _ffmpeg_base_dirs() -> list[Path]:
    """
    Directorios base donde puede vivir un ffmpeg EMPAQUETADO con la app,
    en orden de prioridad:

    - sys._MEIPASS (PyInstaller desempaqueta ahí los --add-binary/--add-data)
    - la carpeta del ejecutable (PyInstaller onedir / app de escritorio)
    - la carpeta de este módulo y la raíz del proyecto (ejecución desde
      el código fuente, p. ej. el APK de Flet, donde los assets del
      proyecto quedan junto al código)
    - la carpeta de trabajo actual
    """
    bases: list[Path] = []

    def _add(p: Optional[Path]) -> None:
        if p is not None and p not in bases:
            bases.append(p)

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        _add(Path(meipass))
    if getattr(sys, "frozen", False) and sys.executable:
        _add(Path(sys.executable).resolve().parent)
    here = Path(__file__).resolve().parent
    _add(here)
    _add(here.parent)
    _add(Path.cwd())
    return bases


def _find_bundled_ffmpeg() -> Optional[str]:
    """
    Busca un ffmpeg empaquetado junto a la app.

    En cada directorio base se comprueba:
      <base>/ffmpeg[.exe]
      <base>/ffmpeg/ffmpeg[.exe]          (carpeta ffmpeg/ del proyecto)
      <base>/assets/ffmpeg/ffmpeg[.exe]   (assets de la app, caso Flet)
    """
    for base in _ffmpeg_base_dirs():
        candidates: list[Path] = []
        for name in _FFMPEG_NAMES:
            candidates.append(base / name)
            candidates.append(base / "ffmpeg" / name)
            candidates.append(base / "assets" / "ffmpeg" / name)
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
    return None


def find_ffmpeg(ffmpeg_location: Optional[str] = None) -> Optional[str]:
    """
    Localiza ffmpeg siguiendo este orden:

    1. La ruta explícita recibida (parámetro o variable FFMPEG_LOCATION).
    2. Un ffmpeg empaquetado junto a la app (ver _find_bundled_ffmpeg).
    3. `ffmpeg` en el PATH del sistema (shutil.which).

    Devuelve la ruta/nombre utilizable, o None si no hay ninguno.
    """
    explicit = ffmpeg_location or os.environ.get("FFMPEG_LOCATION")
    if explicit:
        if Path(explicit).is_file():
            return str(explicit)
        found = shutil.which(explicit)
        if found:
            return found
    bundled = _find_bundled_ffmpeg()
    if bundled:
        return bundled
    return shutil.which("ffmpeg")


def is_ffmpeg_available(ffmpeg_location: Optional[str] = None) -> bool:
    """Devuelve True si ffmpeg está accesible (empaquetado o en el PATH)."""
    return find_ffmpeg(ffmpeg_location) is not None


# ---------------------------------------------------------------------------
# ffmpeg auto-descargado (respaldo de escritorio, v1.2.0)
#
# Las builds oficiales ya no dependen de que el empaquetado incluya bien
# el binario: si en Windows/macOS no se encuentra ningún ffmpeg, la app
# lo descarga UNA vez (build estático oficial) a una carpeta propia del
# usuario y lo reutiliza en los siguientes arranques. En Android no se
# intenta (los binarios externos no se pueden ejecutar de forma fiable).
# ---------------------------------------------------------------------------

_FFMPEG_CACHE_DIR = Path.home() / ".tubeaudio" / "ffmpeg"
_ensure_ffmpeg_attempted = False


def _ffmpeg_download_url() -> Optional[str]:
    """URL del build estático de ffmpeg para esta plataforma de escritorio."""
    if os.name == "nt":
        return (
            "https://github.com/BtbN/FFmpeg-Builds/releases/download/"
            "latest/ffmpeg-master-latest-win64-gpl.zip"
        )
    if sys.platform == "darwin":
        return "https://evermeet.cx/ffmpeg/getrelease/zip"
    return None


def ensure_ffmpeg(
    on_progress: Optional[ProgressCallback] = None,
) -> Optional[str]:
    """
    Devuelve una ruta a ffmpeg, descargándolo una vez si hace falta.

    - Si ya hay ffmpeg (empaquetado o en el PATH), lo devuelve tal cual.
    - En Android devuelve None sin intentarlo.
    - En Windows/macOS sin ffmpeg: lo descarga a ~/.tubeaudio/ffmpeg
      (con aviso por el callback de progreso) y devuelve la ruta. Si la
      descarga falla (sin red, URL caída…), devuelve None.
    - Solo se intenta descargar una vez por proceso.
    """
    global _ensure_ffmpeg_attempted

    found = find_ffmpeg()
    if found:
        return found
    if is_android():
        return None

    binary_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    cached = _FFMPEG_CACHE_DIR / binary_name
    if cached.is_file():
        return str(cached)
    if _ensure_ffmpeg_attempted:
        return None
    _ensure_ffmpeg_attempted = True

    url = _ffmpeg_download_url()
    if url is None:
        return None

    try:
        import urllib.request
        import zipfile

        if on_progress is not None:
            on_progress(
                "processing",
                None,
                "Descargando ffmpeg (solo la primera vez)…",
            )
        _FFMPEG_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        zip_path = _FFMPEG_CACHE_DIR / "ffmpeg-download.zip"
        urllib.request.urlretrieve(url, zip_path)
        with zipfile.ZipFile(zip_path) as archive:
            members = [
                name
                for name in archive.namelist()
                if Path(name).name == binary_name
            ]
            if not members:
                return None
            with archive.open(members[0]) as src, open(cached, "wb") as dst:
                shutil.copyfileobj(src, dst)
        zip_path.unlink(missing_ok=True)
        if os.name != "nt":
            cached.chmod(0o755)
        return str(cached) if cached.is_file() else None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Limpieza de enlaces de YouTube (v1.4.0)
# ---------------------------------------------------------------------------

import re as _re
from urllib.parse import urlparse as _urlparse, parse_qs as _parse_qs

_VIDEO_ID_RE = _re.compile(r"^[A-Za-z0-9_-]{11}$")


def _extract_video_id(parsed, query) -> str | None:
    """Saca el ID del vídeo de las formas habituales de enlace de YouTube."""
    candidate = (query.get("v") or [None])[0]
    if candidate and _VIDEO_ID_RE.match(candidate):
        return candidate
    host = (parsed.netloc or "").lower()
    parts = [seg for seg in (parsed.path or "").split("/") if seg]
    if host.endswith("youtu.be") and parts and _VIDEO_ID_RE.match(parts[0]):
        return parts[0]
    if len(parts) >= 2 and parts[0] in ("shorts", "live", "embed", "v"):
        if _VIDEO_ID_RE.match(parts[1]):
            return parts[1]
    return None


def clean_youtube_url(url: str, download_playlist: bool = False):
    """
    Deja el enlace listo para yt-dlp y explica qué se ha tocado.

    - Si el enlace es de un vídeo pero trae pegada una lista (parámetro
      list=..., típico de radios/mixes o al copiar desde una playlist) y
      NO se pidió la lista, se quita la lista: se descarga SOLO la
      canción. Si se pidió la lista, se deja vídeo + lista limpios.
    - Acepta youtu.be, /shorts/, /live/, music.youtube.com, etc.
    - Si el enlace es SOLO de una lista y no se pidió descargarla,
      lanza DownloadError con un mensaje que cualquiera entiende.

    Devuelve (url_limpia, nota_o_None).
    """
    raw = (url or "").strip()
    try:
        parsed = _urlparse(raw)
        query = _parse_qs(parsed.query)
    except Exception:
        return raw, None

    # Solo se reescriben enlaces de YouTube (youtube.com y sus
    # subdominios como music. o m., youtu.be, youtube-nocookie.com):
    # cualquier otro dominio se deja tal cual para yt-dlp.
    host = (parsed.netloc or "").lower().split(":")[0]
    if host and not any(
        host == suffix or host.endswith("." + suffix)
        for suffix in ("youtube.com", "youtu.be", "youtube-nocookie.com")
    ):
        return raw, None

    video_id = _extract_video_id(parsed, query)
    list_id = (query.get("list") or [None])[0]
    if not list_id and (parsed.path or "").startswith("/playlist"):
        list_id = (query.get("list") or [None])[0]

    if video_id:
        base = f"https://www.youtube.com/watch?v={video_id}"
        if list_id and download_playlist:
            return f"{base}&list={list_id}", None
        if list_id and not download_playlist:
            return base, (
                "El enlace traía una lista pegada: descargo solo la "
                "canción. Si querías la lista entera, enciende la opción "
                "de la lista y vuelve a darle."
            )
        return base, None

    if list_id:
        if download_playlist:
            return f"https://www.youtube.com/playlist?list={list_id}", None
        raise DownloadError(
            "Ese enlace es de una lista de reproducción, no de una "
            "canción suelta. Enciende la opción «Descargar la lista "
            "entera» o pega el enlace de una canción."
        )

    return raw, None


def open_output_folder(folder) -> bool:
    """
    Abre la carpeta de salida en el explorador del sistema (escritorio).
    En Android no hay explorador accesible así: devuelve False y la UI
    enseña la ruta. Nunca lanza: cualquier fallo devuelve False.
    """
    try:
        target = Path(folder).expanduser()
        target.mkdir(parents=True, exist_ok=True)
        if is_android():
            return False
        if os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]
            return True
        import subprocess

        if sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return True
    except Exception:
        return False


def ffmpeg_missing_message() -> str:
    """Mensaje claro (no un crash) cuando falta ffmpeg en escritorio."""
    return (
        "No se ha encontrado ffmpeg, que es necesario para convertir el "
        "audio a MP3. Las versiones oficiales de TubeAudio para "
        "Windows y macOS ya lo traen incluido; si ejecutas la app desde "
        "el código fuente, instala ffmpeg en tu sistema y reinicia la app."
    )


# Nota que se muestra cuando en Android no hay ffmpeg y se guarda el
# audio en su formato original en vez de convertirlo a MP3.
ANDROID_FALLBACK_NOTE = (
    "Sin ffmpeg en el móvil: guardado en formato original (m4a/webm), "
    "sin convertir a MP3."
)


def default_output_dir() -> Path:
    """
    Carpeta de salida por defecto según la plataforma (v1.5.0).

    Desde v1.5.0 la carpeta por defecto es la carpeta de MÚSICA del
    sistema (antes era Descargas y nadie la encontraba):

    - Escritorio (Windows/macOS/Linux): ~/Music, tal cual.
    - Android: la carpeta pública Music/TubeAudio si existe la ruta
      típica de almacenamiento compartido; si no, Download/TubeAudio.
    """
    # Android expone estas variables / rutas en la mayoría de runtimes.
    android_storage = os.environ.get("ANDROID_STORAGE") or os.environ.get(
        "EXTERNAL_STORAGE"
    )
    shared_music = Path("/storage/emulated/0/Music")
    shared_download = Path("/storage/emulated/0/Download")
    if android_storage or shared_download.is_dir() or shared_music.is_dir():
        if shared_music.is_dir():
            return shared_music / "TubeAudio"
        base = shared_download if shared_download.is_dir() else Path(android_storage) / "Download"  # type: ignore[arg-type]
        return base / "TubeAudio"

    return Path.home() / "Music"


# ---------------------------------------------------------------------------
# Carpeta elegida por el usuario (persistente, v1.5.0)
#
# Hasta la v1.4.0 la carpeta se escribía en un campo de texto y NO se
# guardaba: al cerrar y reabrir la app volvía la de por defecto (el fallo
# que vio el tío de Héctor). Ahora la elección se guarda en un JSON en
# ~/.tubeaudio/settings.json y se lee en cada arranque.
# ---------------------------------------------------------------------------

_SETTINGS_PATH = Path.home() / ".tubeaudio" / "settings.json"


def _load_settings() -> dict:
    """Todo el settings.json como dict ({} si no existe o está roto)."""
    try:
        import json

        data = json.loads(_SETTINGS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_settings(data: dict) -> None:
    try:
        import json

        _SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        _SETTINGS_PATH.write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        # Si no se puede guardar, la app sigue funcionando con los
        # valores actuales durante esta sesión.
        pass


def load_saved_output_dir() -> Optional[Path]:
    """Carpeta guardada por el usuario, o None si nunca eligió una."""
    value = _load_settings().get("output_dir")
    if isinstance(value, str) and value.strip():
        return Path(value.strip()).expanduser()
    return None


def save_output_dir(folder) -> None:
    """Guarda la carpeta elegida para los próximos arranques."""
    data = _load_settings()
    data["output_dir"] = str(folder)
    _save_settings(data)


# Actualizaciones automáticas (v1.6.0): activadas por defecto, para que
# quien no sabe de informática no tenga que hacer nada cuando salga una
# versión nueva. Se puede desactivar con el interruptor de la interfaz.
DEFAULT_AUTO_UPDATE = True


def load_auto_update() -> bool:
    """¿Actualizaciones automáticas? (clave auto_update de settings)."""
    value = _load_settings().get("auto_update")
    return value if isinstance(value, bool) else DEFAULT_AUTO_UPDATE


def save_auto_update(enabled: bool) -> None:
    """Guarda el ajuste de actualizaciones automáticas."""
    data = _load_settings()
    data["auto_update"] = bool(enabled)
    _save_settings(data)


def load_audio_format() -> str:
    """Formato de escritorio guardado (clave audio_format)."""
    return normalize_audio_format(_load_settings().get("audio_format"))


def save_audio_format(value) -> None:
    """Guarda el formato elegido (mp3/m4a/webm)."""
    data = _load_settings()
    data["audio_format"] = normalize_audio_format(value)
    _save_settings(data)


def load_quality_mode() -> str:
    """Modo de calidad guardado (clave quality_mode)."""
    return normalize_quality_mode(_load_settings().get("quality_mode"))


def save_quality_mode(value) -> None:
    """Guarda el modo de calidad elegido (max/save)."""
    data = _load_settings()
    data["quality_mode"] = normalize_quality_mode(value)
    _save_settings(data)


def get_output_dir() -> Path:
    """La carpeta a usar: la guardada por el usuario o la de por defecto."""
    return load_saved_output_dir() or default_output_dir()


def normalize_quality(quality: str | int | None) -> str:
    """Normaliza la calidad pedida a una de las permitidas."""
    value = str(quality or DEFAULT_QUALITY).strip()
    return value if value in QUALITIES else DEFAULT_QUALITY


def is_probably_url(text: str) -> bool:
    """Comprobación ligera (sin red) de que el texto parece una URL http(s)."""
    value = (text or "").strip()
    return value.startswith("http://") or value.startswith("https://")


# ---------------------------------------------------------------------------
# Construcción de opciones de yt-dlp (función pura, testeable sin red)
# ---------------------------------------------------------------------------

def build_ydl_opts(
    output_dir: str | Path,
    quality: str | int | None = DEFAULT_QUALITY,
    download_playlist: bool = False,
    progress_hook: Optional[Callable[[dict], None]] = None,
    ffmpeg_location: Optional[str] = None,
    convert_to_mp3: bool = True,
    android_quality: str | None = None,
    audio_format: str | None = None,
    quality_mode: str | None = None,
) -> dict:
    """
    Construye el diccionario de opciones de yt-dlp.

    - Extrae solo el mejor audio y, si convert_to_mp3 es True, lo convierte
      a MP3 con la calidad dada, incrustando miniatura y metadatos.
    - Si convert_to_mp3 es False (respaldo de Android sin ffmpeg), guarda
      el mejor audio en su formato original, sin postprocesado alguno.
    - La ubicación de ffmpeg se resuelve con find_ffmpeg() (empaquetado
      junto a la app o en el PATH) salvo que se pase explícitamente.
    - Si download_playlist es False, descarga solo el vídeo indicado
      aunque la URL pertenezca a una lista (noplaylist=True).
    """
    out_dir = Path(output_dir).expanduser()
    fmt = normalize_audio_format(audio_format) if audio_format else None
    mode = normalize_quality_mode(quality_mode)

    opts: dict = {
        "format": "bestaudio/best",
        "outtmpl": str(out_dir / "%(title)s.%(ext)s"),
        "noplaylist": not download_playlist,
        "quiet": True,
        "no_warnings": True,
    }
    if fmt in ("m4a", "webm"):
        # Audio nativo sin recodificar: selector según formato y modo.
        # Con ffmpeg se añaden metadatos (y miniatura solo en M4A: en
        # WebM no se incrusta de forma fiable).
        opts["format"] = NATIVE_SELECTORS[(fmt, mode)]
        resolved_ffmpeg = find_ffmpeg(ffmpeg_location)
        if resolved_ffmpeg:
            opts["ffmpeg_location"] = resolved_ffmpeg
            opts["postprocessors"] = [
                {"key": "FFmpegMetadata", "add_metadata": True},
            ]
            if fmt == "m4a":
                opts["writethumbnail"] = True
                opts["postprocessors"].append(
                    {
                        "key": "EmbedThumbnail",
                        "already_have_thumbnail": False,
                    }
                )
    elif convert_to_mp3:
        # MP3 con ffmpeg: 192 kbps en máxima y 128 en ahorro cuando el
        # formato viene elegido; las llamadas antiguas sin formato
        # siguen usando la calidad clásica (320/192/128).
        if audio_format:
            bitrate = MP3_BITRATES[mode]
        else:
            bitrate = QUALITIES[normalize_quality(quality)]
        opts["writethumbnail"] = True
        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": bitrate,
            },
            {
                "key": "FFmpegMetadata",
                "add_metadata": True,
            },
            {
                "key": "EmbedThumbnail",
                "already_have_thumbnail": False,
            },
        ]
        resolved_ffmpeg = find_ffmpeg(ffmpeg_location)
        if resolved_ffmpeg:
            opts["ffmpeg_location"] = resolved_ffmpeg
    else:
        # Android sin ffmpeg: audio original con el selector de la
        # calidad elegida (máxima o ligera), sin postprocesado.
        opts["format"] = ANDROID_FORMATS[
            normalize_android_quality(android_quality)
        ]
    if progress_hook is not None:
        opts["progress_hooks"] = [progress_hook]
    return opts


def make_progress_hook(
    on_progress: Optional[ProgressCallback],
    converting: bool = True,
) -> Callable[[dict], None]:
    """Adapta los eventos internos de yt-dlp al callback simple de la UI."""

    def _hook(info: dict) -> None:
        if on_progress is None:
            return
        status = info.get("status")
        filename = Path(str(info.get("filename", ""))).name
        if status == "downloading":
            total = info.get("total_bytes") or info.get("total_bytes_estimate")
            downloaded = info.get("downloaded_bytes") or 0
            percent: Optional[float] = None
            if total:
                percent = min(100.0, downloaded * 100.0 / float(total))
            on_progress("downloading", percent, f"Descargando {filename}…")
        elif status == "finished":
            if converting:
                on_progress("processing", None, f"Convirtiendo a MP3: {filename}…")
            else:
                on_progress("processing", None, f"Guardando {filename}…")
        elif status == "error":
            on_progress("error", None, f"Error al descargar {filename}")

    return _hook


# ---------------------------------------------------------------------------
# Descarga
# ---------------------------------------------------------------------------

def download(
    url: str,
    output_dir: str | Path | None = None,
    quality: str | int | None = DEFAULT_QUALITY,
    download_playlist: bool = False,
    on_progress: Optional[ProgressCallback] = None,
    ffmpeg_location: Optional[str] = None,
    android_quality: str | None = None,
    audio_format: str | None = None,
    quality_mode: str | None = None,
) -> DownloadResult:
    """
    Descarga el audio de `url` como MP3 en `output_dir`.

    Si hay ffmpeg (empaquetado con la app o en el PATH), convierte a MP3.
    Si NO hay ffmpeg:
    - En Android: guarda el mejor audio en su formato original (m4a/webm)
      y avisa con claridad en el resultado y en el callback de progreso;
      no es un error ni un cierre.
    - En escritorio: lanza DownloadError con un mensaje comprensible.

    También lanza DownloadError si la URL no parece válida, si yt-dlp no
    está instalado o si yt-dlp no puede completar la descarga.
    """
    raw_url = (url or "").strip()
    if not is_probably_url(raw_url):
        raise DownloadError(
            "Eso no parece un enlace de YouTube. Copia el enlace del "
            "vídeo desde YouTube y pégalo tal cual."
        )
    # v1.4.0: limpia el enlace (quita listas pegadas si no se pidieron,
    # acepta enlaces cortos, de Shorts, etc.) y avisa de lo que ha hecho.
    clean_url, clean_note = clean_youtube_url(raw_url, download_playlist)
    if clean_note and on_progress is not None:
        on_progress("processing", None, clean_note)

    fmt = normalize_audio_format(audio_format)
    resolved_ffmpeg = find_ffmpeg(ffmpeg_location)
    if resolved_ffmpeg is None and not is_android():
        # Respaldo v1.2.0: en escritorio, si el paquete no traía ffmpeg,
        # se descarga una vez y se reutiliza (ver ensure_ffmpeg).
        resolved_ffmpeg = ensure_ffmpeg(on_progress)
    # En Android se ignora el formato de escritorio: sin ffmpeg no hay
    # MP3 que valga, se guarda el audio original como hasta ahora.
    convert_to_mp3 = (
        resolved_ffmpeg is not None and not is_android() and fmt == "mp3"
    )
    format_note = ""
    if is_android():
        if normalize_android_quality(android_quality) == ANDROID_QUALITY_LIGHT:
            format_note = (
                "En el móvil se guarda el audio original de "
                "YouTube en su versión ligera, para que ocupe "
                "menos espacio."
            )
        else:
            format_note = ANDROID_FALLBACK_NOTE
        if on_progress is not None:
            on_progress("processing", None, format_note)
    elif fmt == "mp3" and resolved_ffmpeg is None:
        raise DownloadError(ffmpeg_missing_message())
    elif fmt in ("m4a", "webm"):
        format_note = (
            f"Guardado en {fmt.upper()} original de YouTube, "
            "sin recodificar."
        )

    try:
        import yt_dlp  # importación diferida a propósito
    except ImportError as exc:
        raise DownloadError(
            "Falta la dependencia yt-dlp. Instala los requisitos con: "
            "pip install -r requirements.txt"
        ) from exc

    out_dir = Path(output_dir).expanduser() if output_dir else default_output_dir()
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise DownloadError(
            f"No se pudo crear la carpeta de salida {out_dir}: {exc}"
        ) from exc

    collected_files: list[str] = []
    titles: list[str] = []

    def _collect_hook(info: dict) -> None:
        # Reenvía el progreso y, al terminar cada pieza, anota el archivo
        # final: el MP3 convertido, o el original si no hubo conversión.
        make_progress_hook(on_progress, converting=convert_to_mp3)(info)
        if info.get("status") == "finished":
            filename = info.get("filename")
            if filename:
                final_path = (
                    str(Path(filename).with_suffix(".mp3"))
                    if convert_to_mp3
                    else str(filename)
                )
                if final_path not in collected_files:
                    collected_files.append(final_path)

    opts = build_ydl_opts(
        output_dir=out_dir,
        quality=quality,
        download_playlist=download_playlist,
        progress_hook=_collect_hook,
        ffmpeg_location=resolved_ffmpeg,
        convert_to_mp3=convert_to_mp3,
        android_quality=android_quality,
        audio_format=None if is_android() else fmt,
        quality_mode=quality_mode,
    )

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(clean_url, download=True)
    except Exception as exc:  # yt-dlp lanza varios tipos; se normaliza aquí
        raise DownloadError(f"No se pudo completar la descarga: {exc}") from exc

    if isinstance(info, dict):
        entries = info.get("entries")
        if isinstance(entries, list):
            titles.extend(
                str(e.get("title", "")) for e in entries if isinstance(e, dict)
            )
            playlist_count: Optional[int] = len(entries)
        else:
            titles.append(str(info.get("title", "")))
            playlist_count = None
    else:
        playlist_count = None

    # Respaldo: si el hook no anotó archivos, busca audios en la carpeta.
    if not collected_files and out_dir.is_dir():
        if convert_to_mp3:
            patterns = ["*.mp3"]
        elif not is_android() and fmt == "m4a":
            patterns = ["*.m4a"]
        elif not is_android() and fmt == "webm":
            patterns = ["*.webm", "*.opus"]
        else:
            patterns = ["*.m4a", "*.webm", "*.opus", "*.mp3"]
        for pattern in patterns:
            collected_files.extend(str(p) for p in sorted(out_dir.glob(pattern)))

    if on_progress is not None:
        if convert_to_mp3:
            on_progress("finished", 100.0, "Descarga completada.")
        else:
            # La UI debe dejar claro que NO es un MP3.
            on_progress("finished", 100.0, format_note)

    return DownloadResult(
        title=titles[0] if titles else "",
        files=collected_files,
        output_dir=str(out_dir),
        playlist_count=playlist_count,
        converted_to_mp3=convert_to_mp3,
        format_note=format_note,
    )
