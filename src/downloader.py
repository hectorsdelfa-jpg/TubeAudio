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

import json
import os
import random
import re
import shutil
import struct
import sys
import time
import unicodedata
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
AUDIO_FORMATS = ("mp3", "m4a", "opus", "flac", "wav")
# Formatos que se obtienen convirtiendo con ffmpeg (Bloque 2, v2.0).
EXTRACT_FORMATS = ("mp3", "opus", "flac", "wav")
MP3_BITRATE_CHOICES = ("128", "192", "256", "320")
DEFAULT_MP3_BITRATE = "320"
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
    """Formato de escritorio; el antiguo 'webm' pasa a 'opus'."""
    fmt = str(value or "").strip().lower()
    if fmt == "webm":
        return "opus"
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
    # Canciones que fallaron en una playlist (descarga por canción):
    # [{"title": ..., "url": ..., "error": ...}] con el error exacto.
    failures: list[dict] = field(default_factory=list)


# Clientes de reproducción alternativos ante bloqueos de YouTube
# («Sign in to confirm you're not a bot», HTTP 403/429): tras el
# intento por defecto se prueban estos, en este orden.
PLAYER_CLIENT_FALLBACKS: list[list[str]] = [
    ["android", "web"],
    ["ios", "mweb"],
    ["tv_embedded"],
]

_BLOCK_MARKERS = (
    "sign in to confirm",
    "not a bot",
    "http error 403",
    "http error 429",
    "error 403",
    "error 429",
    "too many requests",
)


def _is_block_error(exc: BaseException) -> bool:
    """True si el error huele a bloqueo de YouTube (bot, 403, 429)."""
    message = str(exc).lower()
    return any(marker in message for marker in _BLOCK_MARKERS)


# Cadena de formatos de respaldo (v3.0.4): algunas pistas
# (Topic, con restricción de firma o según el cliente que
# responda) no ofrecen el formato pedido y yt-dlp corta con
# «Requested format is not available». Como ffmpeg convierte
# después a MP3/M4A/FLAC, el contenedor de origen da igual:
# se reintenta relajando el formato antes de dar la canción
# por perdida.
FORMAT_RELAX_CHAIN: tuple[str, ...] = ("bestaudio*/best*", "best")

_FORMAT_ERROR_MARKERS = ("requested format is not available",)

# Disparadores del rescate por otra versión (v3.0.6): más
# amplios que los marcadores de bloqueo de la escalera,
# porque aquí decide si merece la pena buscar otra subida.
_RESCUE_MARKERS = (
    "403",
    "forbidden",
    "unable to download video data",
    "requested format is not available",
)


def _is_rescue_error(exc: BaseException) -> bool:
    """True si el error final admite buscar otra subida."""
    message = str(exc).lower()
    return any(marker in message for marker in _RESCUE_MARKERS)


def _is_format_error(exc: BaseException) -> bool:
    """True si yt-dlp no encontró el formato pedido."""
    message = str(exc).lower()
    return any(marker in message for marker in _FORMAT_ERROR_MARKERS)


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


def _find_bundled_binary(names) -> Optional[str]:
    """
    Busca un binario empaquetado junto a la app.

    En cada directorio base se comprueba:
      <base>/ffmpeg[.exe]
      <base>/bin/ffmpeg[.exe]             (carpeta bin/ del bundle:
                                           así lo empaqueta el
                                           workflow desde la v3.0.0)
      <base>/ffmpeg/ffmpeg[.exe]          (carpeta ffmpeg/ del proyecto)
      <base>/assets/ffmpeg/ffmpeg[.exe]   (assets de la app, caso Flet)
    """
    for base in _ffmpeg_base_dirs():
        candidates: list[Path] = []
        for name in names:
            candidates.append(base / name)
            candidates.append(base / "bin" / name)
            candidates.append(base / "ffmpeg" / name)
            candidates.append(base / "assets" / "ffmpeg" / name)
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
    return None


def _find_bundled_ffmpeg() -> Optional[str]:
    return _find_bundled_binary(_FFMPEG_NAMES)


def _ffmpeg_cache_dir() -> Path:
    """Caché de los binarios auto-descargados, dentro del
    directorio persistente de configuración (en PC, el
    ~/.tubeaudio/ffmpeg de siempre)."""
    return config_dir() / "ffmpeg"


def find_ffmpeg(ffmpeg_location: Optional[str] = None) -> Optional[str]:
    """
    Localiza ffmpeg siguiendo este orden:

    1. La ruta explícita recibida (parámetro o variable FFMPEG_LOCATION).
    2. Un ffmpeg empaquetado junto a la app (ver _find_bundled_binary).
    3. El auto-descargado en la caché de la app.
    4. `ffmpeg` en el PATH del sistema (shutil.which).

    Devuelve la ruta/nombre utilizable, o None si no hay ninguno.
    """
    explicit = ffmpeg_location or os.environ.get("FFMPEG_LOCATION")
    if explicit:
        if Path(explicit).is_file():
            return str(explicit)
        if Path(explicit).is_dir():
            for name in _FFMPEG_NAMES:
                candidate = Path(explicit) / name
                if candidate.is_file():
                    return str(candidate)
        found = shutil.which(explicit)
        if found:
            return found
    bundled = _find_bundled_ffmpeg()
    if bundled:
        return bundled
    cache_dir = _ffmpeg_cache_dir()
    for name in _FFMPEG_NAMES:
        candidate = cache_dir / name
        if candidate.is_file():
            return str(candidate)
    return shutil.which("ffmpeg")


def is_ffmpeg_available(ffmpeg_location: Optional[str] = None) -> bool:
    """Devuelve True si ffmpeg está accesible (empaquetado o en el PATH)."""
    return find_ffmpeg(ffmpeg_location) is not None


# ---------------------------------------------------------------------------
# ffprobe y la cadena completa de binarios (blindaje v3.0.0)
#
# El error que lo destapó, probando la app en Windows: «ERROR:
# Postprocessing: Unable to embed using ffprobe & ffmpeg; ffprobe
# not found». yt-dlp incrusta carátula y metadatos con ffprobe, y
# hasta la v2.0.3 NADA en la app buscaba ffprobe: el zip que la app
# auto-descargaba en Windows traía ffprobe.exe dentro y la
# extracción lo tiraba; en macOS la fuente (evermeet) ni siquiera
# lo incluía en el mismo zip. Resultado: la descarga .m4a se daba
# por fallida en la fase de postprocesado.
#
# Desde la v3.0.0:
# - Los builds de Windows y macOS EMPAQUETAN ffmpeg y ffprobe en
#   src/bin/ (lo hace el workflow, y otro paso del workflow
#   comprueba que ambos quedaron dentro del artefacto).
# - get_ffmpeg_dir() es el helper único que localiza la carpeta
#   con los binarios y se pasa como ffmpeg_location a yt-dlp y a
#   todo el postprocesado propio.
# - Si falta ffprobe, la descarga NO se da por fallida: se apaga
#   el incrustado de ffmpeg, se escriben las etiquetas con el
#   respaldo interno (mutagen) y se avisa en la Consola.
# ---------------------------------------------------------------------------

_FFPROBE_NAMES = (
    ("ffprobe.exe", "ffprobe")
    if os.name == "nt"
    else ("ffprobe", "ffprobe.exe")
)


def find_ffprobe(ffmpeg_location: Optional[str] = None) -> Optional[str]:
    """
    Localiza ffprobe: primero junto al ffmpeg resuelto (el caso
    normal: vienen en pareja), luego empaquetado, luego en la
    caché de la app y por último en el PATH.
    """
    ffmpeg = find_ffmpeg(ffmpeg_location)
    if ffmpeg:
        folder = Path(ffmpeg).parent
        for name in _FFPROBE_NAMES:
            candidate = folder / name
            if candidate.is_file():
                return str(candidate)
    bundled = _find_bundled_binary(_FFPROBE_NAMES)
    if bundled:
        return bundled
    cache_dir = _ffmpeg_cache_dir()
    for name in _FFPROBE_NAMES:
        candidate = cache_dir / name
        if candidate.is_file():
            return str(candidate)
    return shutil.which("ffprobe")


def get_ffmpeg_dir(
    ffmpeg_location: Optional[str] = None,
) -> Optional[str]:
    """
    La carpeta que contiene los binarios de ffmpeg (y ffprobe
    cuando está), lista para pasar como ffmpeg_location.

    Orden de búsqueda (el de find_ffmpeg): ruta interna
    empaquetada de la app (sys._MEIPASS, carpeta bin/ del bundle,
    junto al ejecutable), caché de la app y PATH del sistema.
    Devuelve None si no hay ffmpeg en ningún sitio.
    """
    ffmpeg = find_ffmpeg(ffmpeg_location)
    if not ffmpeg:
        return None
    path = Path(ffmpeg)
    return str(path.parent) if path.is_file() else str(path)


def ffmpeg_toolchain(
    ffmpeg_location: Optional[str] = None,
) -> dict:
    """Estado de la pareja de binarios: {dir, ffmpeg, ffprobe,
    complete}. complete=False con ffmpeg presente significa
    «se puede convertir pero no incrustar con ffmpeg»."""
    ffmpeg = find_ffmpeg(ffmpeg_location)
    ffprobe = find_ffprobe(ffmpeg_location) if ffmpeg else None
    return {
        "dir": get_ffmpeg_dir(ffmpeg_location) if ffmpeg else None,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "complete": bool(ffmpeg and ffprobe),
    }


def _fetch_cover_bytes(info: Optional[dict]) -> Optional[bytes]:
    """Descarga la miniatura de un resultado de yt-dlp (máx. ~3 MB)."""
    if not isinstance(info, dict):
        return None
    url = info.get("thumbnail")
    if not url:
        thumbs = info.get("thumbnails") or []
        if thumbs and isinstance(thumbs[-1], dict):
            url = thumbs[-1].get("url")
    if not url:
        return None
    try:
        import urllib.request

        request = urllib.request.Request(
            str(url), headers={"User-Agent": "TubeAudio"}
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            data = response.read(3 * 1024 * 1024)
        return data or None
    except Exception:
        return None


def _fallback_metadata(
    info, file_path, playlist_title: str = ""
) -> dict:
    """Metadatos para el respaldo de etiquetas de un archivo:
    busca la entrada de yt-dlp que corresponde al archivo por su
    título normalizado y devuelve {title, artist, album, cover}."""
    entries: list[dict] = []
    single: dict = {}
    if isinstance(info, dict):
        raw_entries = info.get("entries")
        if isinstance(raw_entries, list):
            entries = [
                e for e in raw_entries if isinstance(e, dict)
            ]
        else:
            single = info
    stem_key = normalize_match_key(Path(file_path).stem)
    match: dict = {}
    for entry in entries:
        entry_key = normalize_match_key(entry.get("title"))
        if entry_key and (
            entry_key in stem_key or stem_key in entry_key
        ):
            match = entry
            break
    if not match and len(entries) == 1:
        match = entries[0]
    source = match or single
    title = (
        str(source.get("title") or "")
        or clean_title(Path(file_path).stem)
    )
    artist = str(
        source.get("artist")
        or source.get("uploader")
        or source.get("channel")
        or ""
    )
    album = str(source.get("album") or playlist_title or "")
    cover = _fetch_cover_bytes(source) if source else None
    return {
        "title": title, "artist": artist, "album": album,
        "cover": cover,
    }


def _apply_mutagen_tags(
    file_path,
    title: str = "",
    artist: str = "",
    album: str = "",
    cover_bytes: Optional[bytes] = None,
) -> bool:
    """
    Respaldo de etiquetas sin ffprobe (v3.0.0): escribe título,
    artista, álbum y carátula con mutagen (Python puro, sin
    binarios) en .mp3, .m4a, .flac y .opus.

    Se usa cuando el incrustado de ffmpeg no pudo hacerse por
    falta de ffprobe: la canción se conserva igualmente con sus
    etiquetas. Cualquier fallo devuelve False, jamás lanza.
    """
    try:
        import mutagen

        target = Path(file_path)
        suffix = target.suffix.lower()
        if suffix == ".mp3":
            from mutagen.id3 import (
                APIC,
                ID3,
                TALB,
                TIT2,
                TPE1,
            )

            try:
                tags = ID3(str(target))
            except Exception:
                tags = ID3()
            if title:
                tags.delall("TIT2")
                tags.add(TIT2(encoding=3, text=title))
            if artist:
                tags.delall("TPE1")
                tags.add(TPE1(encoding=3, text=artist))
            if album:
                tags.delall("TALB")
                tags.add(TALB(encoding=3, text=album))
            if cover_bytes:
                mime = (
                    "image/png"
                    if cover_bytes[:8] == b"\x89PNG\r\n\x1a\n"
                    else "image/jpeg"
                )
                tags.delall("APIC")
                tags.add(APIC(
                    encoding=3, mime=mime, type=3, desc="",
                    data=cover_bytes,
                ))
            tags.save(str(target))
            return True
        if suffix == ".m4a":
            from mutagen.mp4 import MP4, MP4Cover

            audio = MP4(str(target))
            if audio.tags is None:
                audio.add_tags()
            if title:
                audio.tags["\xa9nam"] = [title]
            if artist:
                audio.tags["\xa9ART"] = [artist]
            if album:
                audio.tags["\xa9alb"] = [album]
            if cover_bytes:
                fmt = (
                    MP4Cover.FORMAT_PNG
                    if cover_bytes[:8] == b"\x89PNG\r\n\x1a\n"
                    else MP4Cover.FORMAT_JPEG
                )
                audio.tags["covr"] = [MP4Cover(cover_bytes, fmt)]
            audio.save()
            return True
        if suffix == ".flac":
            from mutagen.flac import FLAC, Picture

            audio = FLAC(str(target))
            if title:
                audio["title"] = title
            if artist:
                audio["artist"] = artist
            if album:
                audio["album"] = album
            if cover_bytes:
                picture = Picture()
                picture.data = cover_bytes
                picture.type = 3
                picture.mime = (
                    "image/png"
                    if cover_bytes[:8] == b"\x89PNG\r\n\x1a\n"
                    else "image/jpeg"
                )
                audio.clear_pictures()
                audio.add_picture(picture)
            audio.save()
            return True
        if suffix == ".opus":
            import base64

            from mutagen.flac import Picture
            from mutagen.oggopus import OggOpus

            audio = OggOpus(str(target))
            if title:
                audio["title"] = title
            if artist:
                audio["artist"] = artist
            if album:
                audio["album"] = album
            if cover_bytes:
                picture = Picture()
                picture.data = cover_bytes
                picture.type = 3
                picture.mime = (
                    "image/png"
                    if cover_bytes[:8] == b"\x89PNG\r\n\x1a\n"
                    else "image/jpeg"
                )
                audio["METADATA_BLOCK_PICTURE"] = [
                    base64.b64encode(picture.write()).decode("ascii")
                ]
            audio.save()
            return True
    except Exception:
        return False
    return False


# ---------------------------------------------------------------------------
# ffmpeg auto-descargado (respaldo de escritorio, v1.2.0)
#
# Las builds oficiales ya no dependen de que el empaquetado incluya bien
# el binario: si en Windows/macOS no se encuentra ningún ffmpeg, la app
# lo descarga UNA vez (build estático oficial) a una carpeta propia del
# usuario y lo reutiliza en los siguientes arranques. En Android no se
# intenta (los binarios externos no se pueden ejecutar de forma fiable).
# ---------------------------------------------------------------------------

_ensure_ffmpeg_attempted = False


def _ffmpeg_download_sources() -> list[tuple[str, str]]:
    """
    (url_del_zip, binario_a_extraer) para completar la pareja
    ffmpeg + ffprobe en la caché, por plataforma de escritorio.

    Windows: un solo zip de BtbN que trae los dos .exe en bin/.
    macOS: evermeet publica ffmpeg y ffprobe en zips separados
    (su endpoint «getrelease» murió con un 410: se usan las URLs
    versionadas, verificadas).
    """
    if os.name == "nt":
        url = (
            "https://github.com/BtbN/FFmpeg-Builds/releases/download/"
            "latest/ffmpeg-master-latest-win64-gpl.zip"
        )
        return [(url, "ffmpeg.exe"), (url, "ffprobe.exe")]
    if sys.platform == "darwin":
        return [
            ("https://evermeet.cx/ffmpeg/ffmpeg-7.1.zip", "ffmpeg"),
            ("https://evermeet.cx/ffmpeg/ffprobe-7.1.zip", "ffprobe"),
        ]
    return []


def ensure_ffmpeg(
    on_progress: Optional[ProgressCallback] = None,
) -> Optional[str]:
    """
    Devuelve una ruta a ffmpeg, descargándolo una vez si hace falta.

    - Si ya hay ffmpeg (empaquetado o en el PATH), lo devuelve tal cual.
    - En Android devuelve None sin intentarlo.
    - En Windows/macOS sin la pareja completa: descarga a la caché
      de la app TANTO ffmpeg COMO ffprobe (antes solo se extraía
      ffmpeg y el ffprobe del zip se tiraba: de ahí el error
      «ffprobe not found» al incrustar en .m4a) y devuelve la ruta
      de ffmpeg. Si la descarga falla, devuelve lo que haya.
    - Solo se intenta descargar una vez por proceso.
    """
    global _ensure_ffmpeg_attempted

    found = find_ffmpeg()
    if found and find_ffprobe():
        return found
    if is_android():
        return found

    cache_dir = _ffmpeg_cache_dir()
    ffmpeg_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    cached = cache_dir / ffmpeg_name
    if found:
        # Hay ffmpeg pero falta ffprobe: se intenta completar la
        # pareja en la caché sin tocar el ffmpeg que ya funciona.
        if _ensure_ffmpeg_attempted:
            return found
    elif cached.is_file():
        return str(cached)
    if _ensure_ffmpeg_attempted:
        return found
    _ensure_ffmpeg_attempted = True

    sources = _ffmpeg_download_sources()
    if not sources:
        return found

    try:
        import urllib.request
        import zipfile

        if on_progress is not None:
            on_progress(
                "processing",
                None,
                "Descargando ffmpeg y ffprobe "
                "(solo la primera vez)…",
            )
        cache_dir.mkdir(parents=True, exist_ok=True)
        downloaded_zips: dict[str, Path] = {}
        for url, binary_name in sources:
            target = cache_dir / binary_name
            if target.is_file():
                continue
            zip_path = downloaded_zips.get(url)
            if zip_path is None:
                zip_path = cache_dir / (
                    "ffmpeg-download-"
                    + str(abs(hash(url)) % 99999) + ".zip"
                )
                urllib.request.urlretrieve(url, zip_path)
                downloaded_zips[url] = zip_path
            with zipfile.ZipFile(zip_path) as archive:
                members = [
                    name
                    for name in archive.namelist()
                    if Path(name).name == binary_name
                ]
                if not members:
                    continue
                with archive.open(members[0]) as src, \
                        open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            if os.name != "nt" and target.is_file():
                target.chmod(0o755)
        for zip_path in downloaded_zips.values():
            zip_path.unlink(missing_ok=True)
    except Exception:
        pass
    if cached.is_file():
        return str(cached)
    return found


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
            "canción suelta. Pega el enlace de una canción o descarga "
            "la lista entera."
        )

    return raw, None


def classify_youtube_url(url: str) -> str:
    """
    Clasifica un enlace sin tocarlo: "playlist" (lista pura),
    "song_with_list" (canción con lista pegada) o "song" (canción
    suelta, y también cualquier cosa no reconocida).
    """
    raw = (url or "").strip()
    try:
        parsed = _urlparse(raw)
        query = _parse_qs(parsed.query)
    except Exception:
        return "song"
    host = (parsed.netloc or "").lower().split(":")[0]
    if host and not any(
        host == suffix or host.endswith("." + suffix)
        for suffix in ("youtube.com", "youtu.be", "youtube-nocookie.com")
    ):
        return "song"
    video_id = _extract_video_id(parsed, query)
    list_id = (query.get("list") or [None])[0]
    if video_id and list_id:
        return "song_with_list"
    if list_id:
        return "playlist"
    return "song"


# ---------------------------------------------------------------------------
# Limpieza de títulos y búsqueda (v1.6.3)
# ---------------------------------------------------------------------------

_JUNK_IN_BRACKETS = (
    "official", "oficial", "video", "vídeo", "videoclip", "lyrics",
    "letra", "lyric", "audio", "hd", "4k", "8k", "en vivo", "live",
    "remaster", "visualizer", "clip",
)
_BRACKET_RE = _re.compile(r"[\(\[\{]([^\)\]\}]*)[\)\]\}]")


_FEAT_BRACKET_RE = _re.compile(
    r"\s*[\(\[]\s*(?:feat\.?|ft\.?|featuring)\b[^\)\]]*[\)\]]",
    _re.IGNORECASE,
)
_FEAT_TAIL_RE = _re.compile(
    r"\s+(?:feat\.?|ft\.?|featuring)\s+.+$", _re.IGNORECASE
)


def clean_title(title: str, remove_feat: bool = False) -> str:
    """Quita la basura típica de YouTube: (Official Video), [HD]…"""
    def _repl(match) -> str:
        inner = match.group(1).lower()
        return "" if any(p in inner for p in _JUNK_IN_BRACKETS) else match.group(0)

    cleaned = _BRACKET_RE.sub(_repl, title or "")
    if remove_feat:
        # Regla configurable (Bloque 3): fuera los «feat.» y «ft.»
        # inconsistentes, vengan entre paréntesis o sueltos al final.
        cleaned = _FEAT_BRACKET_RE.sub("", cleaned)
        cleaned = _FEAT_TAIL_RE.sub("", cleaned)
    cleaned = _re.sub(r"\s+", " ", cleaned).strip(" -–—|·")
    return cleaned or (title or "").strip()


def load_clean_remove_feat() -> bool:
    return _load_bool_setting("clean_remove_feat", False)


def save_clean_remove_feat(enabled: bool) -> None:
    _save_bool_setting("clean_remove_feat", enabled)


_EMOJI_RE = _re.compile(
    "[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]"
)
_UNSAFE_FILENAME_RE = _re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_filename(name: str, max_len: int = 120,
                      remove_feat: bool = False) -> str:
    """
    Nombre de archivo seguro en cualquier sistema (y en radios de
    coche): título limpio, sin emojis ni caracteres conflictivos.
    """
    cleaned = _EMOJI_RE.sub(
        "", clean_title(name or "", remove_feat=remove_feat)
    )
    cleaned = _UNSAFE_FILENAME_RE.sub("", cleaned)
    cleaned = _re.sub(r"\s+", " ", cleaned).strip(" .")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].strip(" .")
    return cleaned or "audio"


def format_duration(seconds) -> str:
    """Segundos a m:ss (o h:mm:ss); cadena vacía si no se sabe."""
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return ""
    if total < 0:
        return ""
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def search_videos(query: str, limit: int = 5) -> list[dict]:
    """
    Busca en YouTube sin salir de la app (ytsearch de yt-dlp).
    Devuelve [{title, channel, duration, thumbnail, url}].
    """
    text = (query or "").strip()
    if not text:
        raise DownloadError("Escribe algo para buscar.")
    try:
        import yt_dlp  # importación diferida a propósito
    except ImportError as exc:
        raise DownloadError(
            "Falta la dependencia yt-dlp. Instala los requisitos con: "
            "pip install -r requirements.txt"
        ) from exc
    opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "noplaylist": True,
    }
    # Se piden más candidatos de los que se enseñan para poder
    # ordenar por relevancia (v3.0.1): la pista oficial primero,
    # no el primer directo de tres horas que pase.
    fetch = max(limit * 3, limit)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"ytsearch{fetch}:{text}", download=False)
    except Exception as exc:
        raise DownloadError(f"La búsqueda falló: {exc}") from exc
    results: list[dict] = []
    for entry in (info or {}).get("entries") or []:
        if not isinstance(entry, dict):
            continue
        video_id = entry.get("id")
        video_url = entry.get("url") or (
            f"https://www.youtube.com/watch?v={video_id}" if video_id else None
        )
        if not video_url:
            continue
        thumbs = entry.get("thumbnails") or []
        thumbnail = entry.get("thumbnail") or (
            thumbs[-1].get("url")
            if thumbs and isinstance(thumbs[-1], dict)
            else None
        )
        results.append(
            {
                "title": entry.get("title") or "Sin título",
                "channel": entry.get("uploader") or entry.get("channel") or "",
                "duration": entry.get("duration"),
                "thumbnail": thumbnail,
                "url": video_url,
            }
        )
    return rank_song_results(results, text)[:limit]


def _normalize_text(value) -> str:
    """Minúsculas y sin acentos, para comparar títulos."""
    import unicodedata

    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.lower().split())


_LIVE_MARKERS = (
    "en vivo", "en directo", "live", "concierto", "concert",
    "festival", "sessions en directo",
)


def rank_song_results(results: list[dict], query: str) -> list[dict]:
    """
    Ordena resultados de canciones (v3.0.1): primero las
    coincidencias de verdad (título/artista, audio oficial,
    duración de canción) y al fondo la basura típica (directos
    de horas, shorts, conciertos) salvo que la búsqueda los
    pida expresamente.
    """
    query_norm = _normalize_text(query)
    tokens = [t for t in query_norm.split() if len(t) >= 3]
    wants_live = any(m in query_norm for m in _LIVE_MARKERS)

    def score(item: dict) -> float:
        title = _normalize_text(item.get("title"))
        channel = _normalize_text(item.get("channel"))
        points = 0.0
        if query_norm and query_norm in title:
            points += 6
        for token in tokens:
            if token in title:
                points += 3
            if token in channel:
                points += 2
        if channel.endswith("topic") or " - topic" in channel:
            points += 5  # canal oficial de artista (audio)
        if "official audio" in title or "audio oficial" in title:
            points += 4
        if "official video" in title or "video oficial" in title:
            points += 1
        duration = item.get("duration")
        if isinstance(duration, (int, float)) and duration:
            if 120 <= duration <= 600:
                points += 2
            elif duration < 45:
                points -= 6  # pinta de Short
            elif duration < 120:
                points -= 1
            elif duration > 900:
                points -= 8  # directos / mixes de horas
            else:
                points -= 2
        if "#shorts" in title or "shorts" in title.split():
            points -= 6
        if not wants_live and any(
            m in title for m in _LIVE_MARKERS
        ):
            points -= 5
        return points

    return sorted(results, key=score, reverse=True)


def _flat_search_opts() -> dict:
    return {"quiet": True, "no_warnings": True, "extract_flat": True}


def _entry_thumbnail(entry: dict):
    thumbs = entry.get("thumbnails") or []
    thumb = entry.get("thumbnail")
    if not thumb and thumbs and isinstance(thumbs[-1], dict):
        thumb = thumbs[-1].get("url")
    return thumb


# Filtro oficial de YouTube «tipo: playlist» para la página
# de resultados. OJO: con EgIQAQ (o con el parámetro doblemente
# codificado %253D) YouTube IGNORA el filtro y devuelve vídeos
# sueltos: esa fue la causa de que la pestaña de Álbumes no
# encontrara nunca nada en la v3.0.1 (comprobado en vivo el
# 2026-12-30: EgIQAw devuelve playlists de verdad; EgIQAQ,
# solo vídeos).
PLAYLIST_SEARCH_SP = "EgIQAw%3D%3D"

_PLAYLIST_ID_PREFIXES = (
    "OLAK", "PL", "RDCLAK", "RD", "UU", "LL", "FL", "OL",
)


def _looks_like_playlist_id(value) -> bool:
    """¿Parece un ID de playlist/álbum y no uno de vídeo?

    Los IDs de vídeo tienen siempre 11 caracteres; los de
    playlist (PL..., OLAK5uy_..., RDCLAK..., RD...) son más
    largos y empiezan por prefijos conocidos.
    """
    if not isinstance(value, str):
        return False
    text = value.strip()
    if len(text) < 13 or len(text) == 11:
        return False
    return text.startswith(_PLAYLIST_ID_PREFIXES)


def _playlist_id_from_url(url) -> str | None:
    """Extrae el parámetro list= de una URL, si lo lleva."""
    if not url:
        return None
    from urllib.parse import parse_qs, urlparse

    try:
        query = parse_qs(urlparse(str(url)).query)
    except ValueError:
        return None
    values = query.get("list") or []
    return values[0] if values else None


def _collection_search_opts() -> dict:
    return {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "skip_download": True,
    }


def _parse_collection_entries(entries) -> list[dict]:
    """
    Convierte las entradas planas de la página de resultados
    en colecciones [{id, title, channel, count, thumbnail,
    url}].

    YouTube en 2026 sirve las playlists de los resultados con
    dos formas (playlistRenderer clásico y lockupViewModel
    nuevo) y yt-dlp las normaliza a entradas con _type "url",
    SIN playlist_count y con la URL playlist?list=...: se
    acepta cualquier entrada cuyo ID huela a playlist (PL,
    OLAK5uy_, RDCLAK, RD...) o cuya URL lleve list=, y la
    falta de contador NUNCA descarta un resultado (la tarjeta
    enseñará «Ver canciones»).
    """
    results: list[dict] = []
    seen: set[str] = set()
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        entry_url = str(entry.get("url") or "")
        raw_id = entry.get("id")
        playlist_id = (
            str(raw_id) if _looks_like_playlist_id(raw_id)
            else _playlist_id_from_url(entry_url)
        )
        is_playlist = (
            entry.get("_type") == "playlist"
            or entry.get("playlist_count") is not None
            or (playlist_id is not None and "list=" in entry_url)
            or _looks_like_playlist_id(raw_id)
        )
        if not playlist_id or not is_playlist:
            continue
        if playlist_id in seen:
            continue
        title = (entry.get("title") or "").strip()
        if not title or title in (
            "[Private video]", "[Deleted video]"
        ):
            continue
        seen.add(playlist_id)
        count = entry.get("playlist_count")
        results.append({
            "id": playlist_id,
            "title": title,
            "channel": (
                entry.get("channel")
                or entry.get("uploader") or ""
            ),
            "count": (
                count if isinstance(count, int) else None
            ),
            "thumbnail": _entry_thumbnail(entry),
            "url": (
                "https://www.youtube.com/playlist?list="
                + playlist_id
            ),
        })
    return results


def _rank_collections(
    items: list[dict], query: str
) -> list[dict]:
    """
    Ordena las colecciones: primero los álbumes oficiales
    (OLAK5uy_ de YouTube Music, canales «- Topic» y el canal
    del propio artista), las coincidencias fuertes con la
    búsqueda y, al fondo, las listas con menos de 3 canciones
    cuando el contador se conoce.
    """
    tokens = [
        t for t in re.findall(r"\w+", (query or "").lower())
        if len(t) > 2
    ]

    def score(item: dict) -> float:
        points = 0.0
        pid = str(item.get("id") or "")
        if pid.startswith("OLAK"):
            points += 6.0
        channel = str(item.get("channel") or "").lower()
        if channel.endswith("- topic") or " topic" in channel:
            points += 4.0
        title = str(item.get("title") or "").lower()
        hits = sum(1 for t in tokens if t in title)
        points += 1.5 * hits
        if tokens and all(t in title for t in tokens[:3]):
            points += 2.0
        # El canal del artista buscado (p. ej. «Omar Courtz»)
        # es señal fuerte de álbum oficial.
        channel_hits = sum(1 for t in tokens if t in channel)
        if channel_hits:
            points += 1.5 * channel_hits
        if "full album" in title or "(album)" in title:
            points += 1.0
        count = item.get("count")
        if isinstance(count, int):
            if count >= 8:
                points += 2.0
            elif count >= 3:
                points += 1.0
            else:
                points -= 3.0
        return points

    return sorted(items, key=score, reverse=True)


def search_collections(
    query: str, limit: int = 8, log=None
) -> list[dict]:
    """
    Busca álbumes oficiales y playlists (v3.0.3) en la página
    de resultados de YouTube con el filtro de playlists
    (sp=EgIQAw) y extracción plana. Si la búsqueda directa no
    devuelve ninguna colección válida, reintenta añadiendo
    «album» y «full album». Todo lo que pasa (URL consultada,
    entradas brutas, errores exactos) se cuenta por `log` si
    se pasa: nada de fallos silenciosos.
    """
    text = (query or "").strip()
    if not text:
        raise DownloadError("Escribe algo para buscar.")
    try:
        import yt_dlp
    except ImportError as exc:
        raise DownloadError(
            "Falta la dependencia yt-dlp."
        ) from exc
    from urllib.parse import quote_plus

    attempts = [text]
    if "album" not in text.lower():
        attempts.append(text + " album")
        attempts.append(text + " full album")
    raw_total = 0
    last_error: Exception | None = None
    for attempt in attempts:
        url = (
            "https://www.youtube.com/results?search_query="
            + quote_plus(attempt)
            + "&sp=" + PLAYLIST_SEARCH_SP
        )
        try:
            with yt_dlp.YoutubeDL(
                _collection_search_opts()
            ) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:
            last_error = exc
            if log:
                log(
                    f"🔎 Álbumes: el intento «{attempt}» falló. "
                    f"URL: {url}. Error exacto: {exc}"
                )
            continue
        entries = (info or {}).get("entries") or []
        raw_total += len(entries)
        items = _parse_collection_entries(entries)
        if items:
            ranked = _rank_collections(items, text)
            if log and attempt != text:
                log(
                    f"🔎 Álbumes: «{text}» salió con el "
                    f"reintento «{attempt}»: {len(ranked)} "
                    "colecciones."
                )
            return ranked[:limit]
        if log:
            log(
                f"🔎 Álbumes: «{attempt}» devolvió "
                f"{len(entries)} entradas brutas y 0 "
                f"colecciones válidas. URL: {url}"
            )
    if log:
        log(
            f"🔎 Álbumes: sin resultados para «{text}» tras "
            f"{len(attempts)} intentos. Entradas brutas "
            f"totales: {raw_total}."
            + (
                f" Último error: {last_error}"
                if last_error else ""
            )
        )
    return []


def get_playlist_title(collection_url: str) -> tuple[str, str]:
    """(título, canal) de una playlist por su URL (plano)."""
    try:
        import yt_dlp
    except ImportError:
        return "", ""
    try:
        with yt_dlp.YoutubeDL(_flat_search_opts()) as ydl:
            info = ydl.extract_info(
                collection_url, download=False
            )
    except Exception:
        return "", ""
    info = info or {}
    return (
        str(info.get("title") or ""),
        str(info.get("channel") or info.get("uploader") or ""),
    )


def fetch_collection_tracks(
    collection_url: str, limit: int = 100
) -> list[dict]:
    """
    Lista las canciones de un álbum/playlist (búsqueda plana):
    [{title, channel, duration, url}]. Salta los vídeos
    borrados o privados.
    """
    try:
        import yt_dlp
    except ImportError as exc:
        raise DownloadError(
            "Falta la dependencia yt-dlp."
        ) from exc
    playlist_id = _playlist_id_from_url(
        collection_url
    ) or (
        collection_url
        if _looks_like_playlist_id(collection_url) else None
    )
    target = (
        "https://www.youtube.com/playlist?list=" + playlist_id
        if playlist_id else collection_url
    )
    try:
        with yt_dlp.YoutubeDL(_flat_search_opts()) as ydl:
            info = ydl.extract_info(target, download=False)
    except Exception as exc:
        raise DownloadError(
            f"No se pudo abrir la lista: {exc}"
        ) from exc
    tracks: list[dict] = []
    for entry in (info or {}).get("entries") or []:
        if not isinstance(entry, dict):
            continue
        title = entry.get("title") or ""
        if title in ("[Private video]", "[Deleted video]"):
            continue
        video_id = entry.get("id")
        track_url = entry.get("url") or (
            f"https://www.youtube.com/watch?v={video_id}"
            if video_id else None
        )
        if not track_url:
            continue
        tracks.append({
            "title": title or "Sin título",
            "channel": (
                entry.get("uploader") or entry.get("channel") or ""
            ),
            "duration": entry.get("duration"),
            "url": track_url,
        })
        if len(tracks) >= limit:
            break
    return tracks


def current_mode_label() -> str:
    """Etiqueta del modo de descarga según el formato guardado.

    De fábrica (sin ajustes previos) la app sale en MP3, el
    formato que leen todas las radios de coche: «Coche (MP3)».
    """
    fmt = load_audio_format()
    if fmt == "mp3":
        return "🚗 Coche (MP3)"
    return {
        "m4a": "M4A (audio original)",
        "opus": "Opus",
        "flac": "FLAC (sin pérdida)",
        "wav": "WAV (sin pérdida)",
    }.get(fmt, fmt)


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
    - Android: la carpeta pública Música/TubeAudio si se puede
      escribir en ella (con el permiso de acceso a todos los
      archivos concedido); si no, la carpeta interna de la app,
      que nunca falla (ver _android_internal_dir).
    """
    if is_android():
        public = _android_public_music_dir()
        if _is_writable_dir(public):
            return public
        return _android_internal_dir()
    return Path.home() / "Music"


def _android_public_music_dir() -> Path:
    """La carpeta pública de música del sistema (la visible)."""
    return Path("/storage/emulated/0/Music") / "TubeAudio"


def is_android_internal_folder(folder) -> bool:
    """True si la carpeta es la interna de refugio de Android."""
    return is_android() and Path(folder) == _android_internal_dir()


def _is_writable_dir(folder: Path) -> bool:
    """True si se puede crear y borrar un archivo de prueba dentro."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".tubeaudio_write_test"
        probe.write_bytes(b"ok")
        probe.unlink()
        return True
    except OSError:
        return False


def _android_internal_dir() -> Path:
    """
    Carpeta de datos propia de la app en Android.

    El almacenamiento compartido (/storage/emulated/0/Music/...) está
    bloqueado por Scoped Storage y la escritura falla con [Errno 1]
    Operation not permitted; la carpeta de datos de la app, en cambio,
    siempre acepta escritura.
    """
    storage = os.environ.get("FLET_APP_STORAGE_DATA")
    if storage:
        return Path(storage) / "TubeAudio"
    return Path.home() / "TubeAudio"


ANDROID_WRITE_ERROR_MESSAGE = (
    "Android no permite escribir en esa carpeta (permisos del "
    "sistema). Pulsa «Cambiar carpeta» y elige otra carpeta, o "
    "activa el acceso completo en Ajustes → Aplicaciones → "
    "TubeAudio → Permisos → «Acceso a todos los archivos»."
)


def _is_write_permission_error(exc: BaseException) -> bool:
    """¿Es un error de permisos de escritura (Errno 1 / EACCES)?"""
    if isinstance(exc, PermissionError):
        return True
    text = str(exc)
    return (
        "Errno 1" in text
        or "Errno 13" in text
        or "Operation not permitted" in text
        or "Permission denied" in text
    )


# ---------------------------------------------------------------------------
# Carpeta elegida por el usuario (persistente, v1.5.0)
#
# Hasta la v1.4.0 la carpeta se escribía en un campo de texto y NO se
# guardaba: al cerrar y reabrir la app volvía la de por defecto (el fallo
# que vio el tío de Héctor). Ahora la elección se guarda en un JSON en
# ~/.tubeaudio/settings.json y se lee en cada arranque.
# ---------------------------------------------------------------------------

def _resolve_config_dir() -> Path:
    """Carpeta de configuración con escritura garantizada.

    En Android, Path.home() cae en la zona de trabajo de la app
    empaquetada, que no es un sitio fiable para guardar datos
    entre arranques: los ajustes se «guardaban» pero al reabrir
    la app volvían los de por defecto (el fallo de la v2.0.2 con
    el tema, que volvía solo al oscuro). Flet expone
    FLET_APP_STORAGE_DATA, el directorio de datos propio y
    persistente de la app: ahí van settings.json y sus archivos
    hermanos (cola, archivo de descargadas e historial, que se
    derivan de la misma carpeta). En PC se mantiene la ruta de
    siempre, ~/.tubeaudio.
    """
    storage = os.environ.get("FLET_APP_STORAGE_DATA")
    if storage:
        return Path(storage) / ".tubeaudio"
    return Path.home() / ".tubeaudio"


def config_dir() -> Path:
    """Directorio persistente de configuración, resuelto en el
    momento de la llamada (lo usan también los módulos nuevos
    de la v3.0.0: playlists, marcadores y estadísticas)."""
    return _resolve_config_dir()


_SETTINGS_PATH = _resolve_config_dir() / "settings.json"
_LEGACY_SETTINGS_PATH = Path.home() / ".tubeaudio" / "settings.json"
_CONFIG_MIGRATED = False


def _migrate_legacy_config() -> None:
    """Copia la configuración antigua a la nueva ruta si hace falta.

    Solo en el primer arranque tras el cambio de ruta: si la
    carpeta nueva aún no tiene settings.json pero la antigua
    (~/.tubeaudio) sí, se copian settings.json y sus hermanos
    para que nadie pierda sus ajustes al actualizar.
    """
    global _CONFIG_MIGRATED
    if _CONFIG_MIGRATED:
        return
    _CONFIG_MIGRATED = True
    try:
        if _SETTINGS_PATH == _LEGACY_SETTINGS_PATH:
            return
        if _SETTINGS_PATH.exists():
            return
        legacy_dir = _LEGACY_SETTINGS_PATH.parent
        if not legacy_dir.is_dir():
            return
        _SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        for name in ("settings.json", "queue.json", "archive.txt",
                     "history.json"):
            source = legacy_dir / name
            target = _SETTINGS_PATH.parent / name
            if source.is_file() and not target.exists():
                target.write_bytes(source.read_bytes())
    except Exception:
        pass


def _load_settings() -> dict:
    """Todo el settings.json como dict ({} si no existe o está roto)."""
    _migrate_legacy_config()
    try:
        import json

        data = json.loads(_SETTINGS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_settings(data: dict) -> None:
    """Guardado inmediato y atómico: cada cambio de ajuste se
    escribe en disco en el momento (archivo temporal + renombrar),
    para que un cierre brusco no deje un settings.json a medias."""
    _migrate_legacy_config()
    try:
        import json

        _SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = _SETTINGS_PATH.parent / (
            _SETTINGS_PATH.name + ".tmp"
        )
        tmp_path.write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(tmp_path, _SETTINGS_PATH)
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


def _load_bool_setting(key: str, default: bool) -> bool:
    value = _load_settings().get(key)
    return value if isinstance(value, bool) else default


def _save_bool_setting(key: str, enabled: bool) -> None:
    data = _load_settings()
    data[key] = bool(enabled)
    _save_settings(data)


# Igualar volumen (solo escritorio: necesita ffmpeg). Activado por
# defecto para que todas las canciones suenen al mismo nivel.
DEFAULT_NORMALIZE_AUDIO = True


def load_normalize_audio() -> bool:
    """¿Igualar volumen? (clave normalize_audio de settings)."""
    return _load_bool_setting("normalize_audio", DEFAULT_NORMALIZE_AUDIO)


def save_normalize_audio(enabled: bool) -> None:
    _save_bool_setting("normalize_audio", enabled)


# Recortar partes sin música con SponsorBlock. Activado por defecto;
# en Android se desactiva solo porque allí no hay ffmpeg para cortar.
DEFAULT_REMOVE_NON_MUSIC = True


def load_remove_non_music() -> bool:
    """¿Recortar intros/outros? (clave remove_non_music)."""
    return _load_bool_setting("remove_non_music", DEFAULT_REMOVE_NON_MUSIC)


def save_remove_non_music(enabled: bool) -> None:
    _save_bool_setting("remove_non_music", enabled)


# Saltar canciones ya descargadas (archivo de control de yt-dlp al
# sincronizar playlists). Activado por defecto.
DEFAULT_SKIP_DOWNLOADED = True


def load_skip_downloaded() -> bool:
    """¿Saltar ya descargadas? (clave skip_downloaded)."""
    return _load_bool_setting("skip_downloaded", DEFAULT_SKIP_DOWNLOADED)


def save_skip_downloaded(enabled: bool) -> None:
    _save_bool_setting("skip_downloaded", enabled)


def load_cookies_path() -> str:
    """Ruta del cookies.txt elegido por el usuario (o cadena vacía)."""
    value = _load_settings().get("cookies_path")
    return value if isinstance(value, str) else ""


def save_cookies_path(path: str) -> None:
    data = _load_settings()
    data["cookies_path"] = (path or "").strip()
    _save_settings(data)


# Opciones del desplegable «Límite de velocidad» de la interfaz.
RATE_LIMIT_CHOICES = (0, 256, 512, 1024, 2048, 4096)


def load_rate_limit_kbps() -> int:
    """Límite de velocidad de descarga en KB/s (0 = sin límite).

    El valor guardado se ajusta siempre a una de las opciones del
    desplegable: un Dropdown de Flet cuyo value no coincide con
    ninguna opción es un error latente en Flutter (podía pasar al
    restaurar una copia de seguridad con otro valor).
    """
    value = _load_settings().get("rate_limit_kbps")
    if isinstance(value, int) and value >= 0:
        if value in RATE_LIMIT_CHOICES:
            return value
        return min(
            RATE_LIMIT_CHOICES, key=lambda c: abs(c - value)
        )
    return 0


def save_rate_limit_kbps(kbps: int) -> None:
    data = _load_settings()
    data["rate_limit_kbps"] = max(0, int(kbps))
    _save_settings(data)


def load_parallel_downloads() -> int:
    """Descargas simultáneas de la cola: 1, 2 o 3."""
    value = _load_settings().get("parallel_downloads")
    return value if value in (1, 2, 3) else 1


def save_parallel_downloads(count: int) -> None:
    data = _load_settings()
    data["parallel_downloads"] = count if count in (1, 2, 3) else 1
    _save_settings(data)


def load_finish_action() -> str:
    """Acción al terminar la cola (PC): '', 'sound' o 'folder'."""
    value = _load_settings().get("finish_action")
    return value if value in ("sound", "folder") else ""


def save_finish_action(value: str) -> None:
    data = _load_settings()
    data["finish_action"] = value if value in ("sound", "folder") else ""
    _save_settings(data)


def load_mp3_bitrate() -> str:
    """Bitrate del MP3 en escritorio: 128, 192, 256 o 320 kbps."""
    value = _load_settings().get("mp3_bitrate")
    return value if value in MP3_BITRATE_CHOICES else DEFAULT_MP3_BITRATE


def save_mp3_bitrate(value) -> None:
    data = _load_settings()
    data["mp3_bitrate"] = (
        value if value in MP3_BITRATE_CHOICES else DEFAULT_MP3_BITRATE
    )
    _save_settings(data)


def load_trim_silence() -> bool:
    return _load_bool_setting("trim_silence", False)


def save_trim_silence(enabled: bool) -> None:
    _save_bool_setting("trim_silence", enabled)


def load_fade_seconds() -> int:
    """Fundido suave al principio y al final: 0, 1 o 2 segundos."""
    value = _load_settings().get("fade_seconds")
    return value if value in (0, 1, 2) else 0


def save_fade_seconds(seconds: int) -> None:
    data = _load_settings()
    data["fade_seconds"] = seconds if seconds in (0, 1, 2) else 0
    _save_settings(data)


def load_wifi_only() -> bool:
    return _load_bool_setting("wifi_only", False)


def save_wifi_only(enabled: bool) -> None:
    _save_bool_setting("wifi_only", enabled)


def queue_file_path() -> Path:
    """La cola pendiente se guarda junto a los ajustes."""
    return _SETTINGS_PATH.parent / "queue.json"


def load_saved_queue() -> list[dict]:
    """Elementos que quedaron sin descargar la vez anterior."""
    try:
        data = json.loads(queue_file_path().read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    result = []
    for item in data:
        if isinstance(item, dict) and isinstance(item.get("url"), str):
            saved_range = item.get("range")
            if (
                isinstance(saved_range, list)
                and len(saved_range) == 2
                and all(
                    isinstance(v, (int, float)) for v in saved_range
                )
            ):
                saved_range = (float(saved_range[0]),
                               float(saved_range[1]))
            else:
                saved_range = None
            result.append({
                "url": item["url"],
                "playlist": bool(item.get("playlist")),
                "usb": item.get("usb") if isinstance(
                    item.get("usb"), str
                ) else None,
                "range": saved_range,
                "subfolder": (
                    item.get("subfolder")
                    if isinstance(item.get("subfolder"), str)
                    else None
                ),
            })
    return result


def save_queue(items: list[dict]) -> None:
    """Guarda los elementos pendientes de la cola (al cerrar, quedan)."""
    try:
        queue_file_path().parent.mkdir(parents=True, exist_ok=True)
        queue_file_path().write_text(
            json.dumps(items, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
    except OSError:
        pass


def archive_path() -> Path:
    """Ruta del archivo de control de descargas (junto a settings)."""
    return _SETTINGS_PATH.parent / "archive.txt"


# ---------------------------------------------------------------------------
# Organización automática en subcarpetas (todas las plataformas)
#
# Ajuste con memoria «organize_mode»: las descargas nuevas se mueven
# al terminar a la subcarpeta que toque según los metadatos de
# yt-dlp, y reorganize_folder() hace lo mismo con los audios que ya
# estén en la carpeta, leyendo sus etiquetas (ID3 en MP3, átomos de
# iTunes en M4A; WebM rara vez trae artista/álbum y se queda como
# «Desconocido»). Nunca se sobrescribe: si el destino existe, el
# archivo se queda donde está.
# ---------------------------------------------------------------------------

ORGANIZE_MODES = ("none", "playlist", "artist", "artist_album")
DEFAULT_ORGANIZE_MODE = "none"
AUDIO_EXTENSIONS = {".mp3", ".m4a", ".webm"}
UNKNOWN_LABEL = "Desconocido"


def normalize_organize_mode(value) -> str:
    """Normaliza el modo de organización a uno de los permitidos."""
    text = str(value or "").strip()
    return text if text in ORGANIZE_MODES else DEFAULT_ORGANIZE_MODE


def load_organize_mode() -> str:
    """Modo de organización guardado (clave organize_mode)."""
    return normalize_organize_mode(_load_settings().get("organize_mode"))


def save_organize_mode(mode: str) -> None:
    """Guarda el modo de organización elegido."""
    data = _load_settings()
    data["organize_mode"] = normalize_organize_mode(mode)
    _save_settings(data)


def _organize_target_dir(base: Path, mode: str, artist: str,
                         album: str, playlist_title: str):
    """Subcarpeta destino según el modo, o None si no hay que mover."""
    if mode == "playlist":
        if playlist_title:
            return base / sanitize_filename(playlist_title)
        return None
    if mode == "artist":
        return base / sanitize_filename(artist or UNKNOWN_LABEL)
    if mode == "artist_album":
        return (
            base
            / sanitize_filename(artist or UNKNOWN_LABEL)
            / sanitize_filename(album or UNKNOWN_LABEL)
        )
    return None


def _move_no_overwrite(src: Path, dest_dir: Path) -> Path:
    """Mueve src dentro de dest_dir; si el nombre ya existe, no toca nada."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    if dest == src or dest.exists():
        return src
    shutil.move(str(src), str(dest))
    return dest


def _entry_artist_album(entry) -> tuple[str, str]:
    """(artista, álbum) de una entrada de yt-dlp, con relevos."""
    if not isinstance(entry, dict):
        return "", ""
    artist = (
        entry.get("artist")
        or entry.get("uploader")
        or entry.get("channel")
        or ""
    )
    album = entry.get("album") or ""
    return str(artist).strip(), str(album).strip()


def _organize_downloaded(files, info, out_dir: Path, mode: str,
                         download_playlist: bool) -> list[str]:
    """Mueve las descargas nuevas a su subcarpeta según el modo."""
    entries: list[dict] = []
    playlist_title = ""
    if isinstance(info, dict):
        raw = info.get("entries")
        if isinstance(raw, list):
            entries = [e for e in raw if isinstance(e, dict)]
            playlist_title = str(info.get("title", "")) if download_playlist else ""
        else:
            entries = [info]

    def _match_entry(file_name: str, index: int):
        stem = Path(file_name).stem
        for entry in entries:
            title = str(entry.get("title", ""))
            if title and sanitize_filename(clean_title(title)) == stem:
                return entry
        if index < len(entries):
            return entries[index]
        return entries[0] if entries else {}

    result = []
    for index, file_path in enumerate(files):
        src = Path(file_path)
        artist, album = _entry_artist_album(_match_entry(src.name, index))
        target = _organize_target_dir(
            out_dir, mode, artist, album, playlist_title
        )
        if target is None or not src.exists():
            result.append(file_path)
            continue
        try:
            result.append(str(_move_no_overwrite(src, target)))
        except OSError:
            result.append(file_path)
    return result


def _decode_id3_text(raw: bytes) -> str:
    """Decodifica un marco de texto ID3 según su byte de codificación."""
    if not raw:
        return ""
    encoding, payload = raw[0], raw[1:]
    try:
        if encoding == 0:
            text = payload.decode("latin-1")
        elif encoding == 1:
            text = payload.decode("utf-16")
        elif encoding == 2:
            text = payload.decode("utf-16-be")
        else:
            text = payload.decode("utf-8", "replace")
    except Exception:
        return ""
    return text.strip("\x00").strip()


def _read_id3_tags(path: Path) -> dict:
    """Artista y álbum de un MP3: ID3v2 (TPE1/TALB) o ID3v1."""
    data = path.read_bytes()
    tags: dict = {}
    if data[:3] == b"ID3" and len(data) > 10:
        version = data[3]
        size = 0
        for byte in data[6:10]:
            size = (size << 7) | (byte & 0x7F)
        pos, end = 10, min(len(data), 10 + size)
        while pos + 10 <= end:
            frame_id = data[pos:pos + 4].decode("latin-1")
            if any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
                   for c in frame_id):
                break
            if version == 4:
                frame_size = 0
                for byte in data[pos + 4:pos + 8]:
                    frame_size = (frame_size << 7) | (byte & 0x7F)
            else:
                frame_size = int.from_bytes(data[pos + 4:pos + 8], "big")
            frame = data[pos + 10:pos + 10 + frame_size]
            if frame_id == "TPE1":
                tags["artist"] = _decode_id3_text(frame)
            elif frame_id == "TALB":
                tags["album"] = _decode_id3_text(frame)
            elif frame_id == "TIT2":
                tags["title"] = _decode_id3_text(frame)
            elif frame_id in ("TYER", "TDRC"):
                tags.setdefault(
                    "year", _decode_id3_text(frame)[:4]
                )
            elif frame_id == "TCON":
                tags["genre"] = _decode_id3_text(frame)
            elif frame_id == "TBPM":
                try:
                    tags["bpm"] = int(
                        float(_decode_id3_text(frame))
                    )
                except ValueError:
                    pass
            pos += 10 + frame_size
    if not tags.get("artist") and len(data) > 128 and data[-128:-125] == b"TAG":
        tail = data[-128:]
        tags["artist"] = tail[33:63].decode("latin-1").strip("\x00").strip()
        tags["album"] = tail[63:93].decode("latin-1").strip("\x00").strip()
    return {k: v for k, v in tags.items() if v}


def _m4a_atoms(data: bytes, start: int, end: int):
    """Itera los átomos de un MP4/M4A: (tipo, inicio_datos, fin)."""
    pos = start
    while pos + 8 <= end:
        size = int.from_bytes(data[pos:pos + 4], "big")
        kind = data[pos + 4:pos + 8]
        header = 8
        if size == 1:
            size = int.from_bytes(data[pos + 8:pos + 16], "big")
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            break
        yield kind, pos + header, pos + size
        pos += size


def _find_atom(data: bytes, start: int, end: int, wanted: bytes):
    for kind, s, e in _m4a_atoms(data, start, end):
        if kind == wanted:
            return s, e
    return None


def _read_m4a_tags(path: Path) -> dict:
    """Artista y álbum de un M4A (átomos de iTunes ©ART/aART/©alb)."""
    data = path.read_bytes()
    moov = _find_atom(data, 0, len(data), b"moov")
    if not moov:
        return {}
    udta = _find_atom(data, moov[0], moov[1], b"udta")
    if not udta:
        return {}
    meta = _find_atom(data, udta[0], udta[1], b"meta")
    if not meta:
        return {}
    ilst = _find_atom(data, meta[0] + 4, meta[1], b"ilst")
    if not ilst:
        return {}
    names = {
        b"\xa9ART": "artist", b"aART": "artist", b"\xa9alb": "album",
        b"\xa9nam": "title", b"\xa9day": "year", b"\xa9gen": "genre",
    }
    tags: dict = {}
    for kind, s, e in _m4a_atoms(data, ilst[0], ilst[1]):
        data_atom = _find_atom(data, s, e, b"data")
        if not data_atom or data_atom[1] - data_atom[0] <= 8:
            continue
        payload = data[data_atom[0] + 8:data_atom[1]]
        if kind == b"tmpo":
            # El tempo de iTunes va como entero, no como texto.
            if payload:
                tags["bpm"] = int.from_bytes(payload, "big")
            continue
        if kind not in names:
            continue
        text = payload.decode("utf-8", "replace").strip()
        if text:
            tags[names[kind]] = text[:4] if kind == b"\xa9day" else text
    return tags


def read_audio_tags(path) -> dict:
    """Etiquetas {title, artist, album, ...} de un audio, si las
    tiene. MP3 y M4A se leen con los lectores propios; FLAC y
    Opus, con mutagen (v3.0.0: el respaldo de etiquetas escribe
    en esos formatos y la biblioteca debe poder leerlos)."""
    target = Path(path)
    try:
        suffix = target.suffix.lower()
        if suffix == ".mp3":
            return _read_id3_tags(target)
        if suffix == ".m4a":
            return _read_m4a_tags(target)
        if suffix in (".flac", ".opus"):
            import mutagen

            audio = mutagen.File(str(target))
            if audio is not None and getattr(audio, "tags", None):
                tags = audio.tags
                def _first(key):
                    values = tags.get(key) or tags.get(key.upper())
                    return str(values[0]) if values else ""

                return {
                    "title": _first("title"),
                    "artist": _first("artist"),
                    "album": _first("album"),
                    "year": _first("date"),
                    "genre": _first("genre"),
                    "bpm": None,
                }
    except Exception:
        pass
    return {}


def reorganize_folder(folder, mode: str) -> tuple[int, int]:
    """
    Mueve los audios que ya están en la carpeta a la estructura del
    modo elegido según sus etiquetas. Devuelve (movidos, sin mover).
    En modo playlist no se toca nada: un archivo suelto no guarda de
    qué playlist vino.
    """
    base = Path(folder).expanduser()
    mode = normalize_organize_mode(mode)
    if mode in ("none", "playlist") or not base.is_dir():
        return (0, 0)
    moved = skipped = 0
    for path in sorted(base.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        tags = read_audio_tags(path)
        target = _organize_target_dir(
            base, mode, tags.get("artist", ""), tags.get("album", ""), ""
        )
        if target is None or path.parent == target:
            skipped += 1
            continue
        try:
            dest = _move_no_overwrite(path, target)
            if dest != path:
                moved += 1
            else:
                skipped += 1
        except OSError:
            skipped += 1
    return (moved, skipped)


def load_recent_playlists() -> list[dict]:
    """Playlists recientes guardadas: [{name, url}], máx. 5."""
    value = _load_settings().get("recent_playlists")
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if (
            isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and isinstance(item.get("url"), str)
        ):
            result.append({"name": item["name"], "url": item["url"]})
    return result[:5]


def save_recent_playlist(name: str, url: str) -> None:
    """Anota una playlist descargada al frente de las recientes."""
    url = (url or "").strip()
    if not url:
        return
    recents = [r for r in load_recent_playlists() if r["url"] != url]
    recents.insert(0, {"name": (name or "").strip() or url, "url": url})
    data = _load_settings()
    data["recent_playlists"] = recents[:5]
    _save_settings(data)


def get_output_dir() -> Path:
    """
    La carpeta a usar: la guardada por el usuario o la de por defecto.

    En Android, si la carpeta guardada no acepta escritura (la antigua
    por defecto en el almacenamiento compartido la bloquea Scoped
    Storage), se pasa a la carpeta interna de la app y el cambio se
    guarda: la app se autorrepara sin que nadie toque nada.
    """
    saved = load_saved_output_dir()
    if saved is None:
        return default_output_dir()
    if is_android() and not _is_writable_dir(saved):
        fallback = default_output_dir()
        if fallback != saved:
            save_output_dir(fallback)
        return fallback
    if is_android() and saved == _android_internal_dir():
        # Estaba en la carpeta interna (el refugio sin permisos): si
        # la pública ya acepta escritura, se sube a ella sola.
        public = _android_public_music_dir()
        if _is_writable_dir(public):
            save_output_dir(public)
            return public
    return saved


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
    remove_non_music: bool = False,
    download_archive: str | None = None,
    outtmpl_override: str | None = None,
    restrict_filenames: bool = False,
    cookies_file: str | None = None,
    rate_limit_kbps: int = 0,
    mp3_bitrate: str | None = None,
    download_range: tuple | None = None,
    ffprobe_available: Optional[bool] = None,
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
    # Blindaje ffprobe (v3.0.0): incrustar carátula/metadatos con
    # ffmpeg exige ffprobe; sin él, esos postprocesadores se
    # apagan (la descarga sigue y las etiquetas se escriben con
    # el respaldo de mutagen en download()). A yt-dlp se le pasa
    # siempre la CARPETA de los binarios (get_ffmpeg_dir()).
    if ffprobe_available is None:
        ffprobe_available = find_ffprobe(ffmpeg_location) is not None
    ffmpeg_dir = get_ffmpeg_dir(ffmpeg_location)

    opts: dict = {
        "format": "bestaudio/best",
        "outtmpl": outtmpl_override or str(out_dir / "%(title)s.%(ext)s"),
        "noplaylist": not download_playlist,
        "quiet": True,
        "no_warnings": True,
        # Blindaje v2.0: reintentos en todos los frentes y un respiro
        # entre peticiones para no provocar bloqueos de YouTube.
        "retries": 5,
        "fragment_retries": 5,
        "file_access_retries": 3,
        "sleep_interval_requests": 1,
    }
    if download_playlist:
        # Respiro aleatorio entre canciones de una playlist.
        opts["sleep_interval"] = 1
        opts["max_sleep_interval"] = 3
    if cookies_file:
        opts["cookiefile"] = str(cookies_file)
    if rate_limit_kbps and rate_limit_kbps > 0:
        opts["ratelimit"] = int(rate_limit_kbps) * 1024
    if download_archive:
        opts["download_archive"] = str(download_archive)
    if restrict_filenames:
        opts["restrict_filenames"] = True
    # Recorte de partes sin música (SponsorBlock): el PP de búsqueda va
    # en after_filter y el de corte antes de los metadatos, como hace
    # la línea de comandos de yt-dlp. Solo lo añade download() cuando
    # hay ffmpeg (el corte lo hace ffmpeg).
    sponsor_pp = (
        {
            "key": "SponsorBlock",
            "categories": {"music_offtopic"},
            "when": "after_filter",
        }
        if remove_non_music
        else None
    )
    chapters_pp = (
        {
            "key": "ModifyChapters",
            "remove_sponsor_segments": {"music_offtopic"},
            "force_keyframes": False,
        }
        if remove_non_music
        else None
    )
    if fmt == "m4a":
        # M4A nativo sin recodificar: selector según el modo, con
        # metadatos y miniatura si la pareja ffmpeg+ffprobe está
        # completa. Sin ffprobe, incrustar haría FALLAR la
        # descarga («Unable to embed using ffprobe & ffmpeg»):
        # se apaga y las etiquetas van por el respaldo interno.
        # (El antiguo WebM ahora es Opus convertido: ver la rama
        # de extracción.)
        opts["format"] = NATIVE_SELECTORS[(fmt, mode)]
        if ffmpeg_dir:
            opts["ffmpeg_location"] = ffmpeg_dir
            native_pps = [
                pp for pp in (sponsor_pp, chapters_pp) if pp is not None
            ]
            if ffprobe_available:
                native_pps.append(
                    {"key": "FFmpegMetadata", "add_metadata": True}
                )
                opts["writethumbnail"] = True
                native_pps.append(
                    {
                        "key": "EmbedThumbnail",
                        "already_have_thumbnail": False,
                    }
                )
            opts["postprocessors"] = native_pps
    elif fmt in EXTRACT_FORMATS and convert_to_mp3:
        # Conversión con ffmpeg al formato elegido (Bloque 2): MP3
        # con su bitrate (el elegido; si no, el del modo), Opus a
        # 192/96 según el modo, FLAC y WAV sin pérdida. La miniatura
        # solo se incrusta en MP3, donde es fiable.
        if fmt == "mp3":
            if mp3_bitrate:
                bitrate = str(mp3_bitrate)
            elif audio_format:
                bitrate = MP3_BITRATES[mode]
            else:
                bitrate = QUALITIES[normalize_quality(quality)]
        elif fmt == "opus":
            bitrate = "192" if mode == "max" else "96"
        else:
            bitrate = "0"
        opts["writethumbnail"] = fmt == "mp3" and ffprobe_available
        extract_pps = [pp for pp in (sponsor_pp,) if pp is not None]
        extract_pps.append(
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": fmt,
                "preferredquality": bitrate,
            }
        )
        if chapters_pp is not None:
            extract_pps.append(chapters_pp)
        # Metadatos y miniatura solo con ffprobe presente: sin
        # él, FFmpegMetadata/EmbedThumbnail tumban la descarga
        # en el postprocesado (blindaje v3.0.0). La conversión
        # en sí (FFmpegExtractAudio) solo necesita ffmpeg.
        if ffprobe_available:
            extract_pps.append(
                {"key": "FFmpegMetadata", "add_metadata": True}
            )
            if fmt == "mp3":
                extract_pps.append(
                    {
                        "key": "EmbedThumbnail",
                        "already_have_thumbnail": False,
                    }
                )
        opts["postprocessors"] = extract_pps
        if ffmpeg_dir:
            opts["ffmpeg_location"] = ffmpeg_dir
    elif fmt in EXTRACT_FORMATS:
        # Sin ffmpeg no se puede convertir: audio original tal cual
        # (download() avisa o corta antes según la plataforma).
        opts["format"] = "bestaudio/best"
    else:
        # Android sin ffmpeg: audio original con el selector de la
        # calidad elegida (máxima o ligera), sin postprocesado.
        opts["format"] = ANDROID_FORMATS[
            normalize_android_quality(android_quality)
        ]
    if download_range:
        # Recorte manual (Bloque 2): bajar solo un fragmento.
        range_start, range_end = download_range
        opts["download_ranges"] = (
            lambda info, ydl, s=range_start, e=range_end: [
                {"start_time": s, "end_time": e}
            ]
        )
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
# Post-proceso propio: nombres limpios e igualado de volumen
# ---------------------------------------------------------------------------

def _rename_cleaned(files: list[str],
                    remove_feat: bool = False) -> list[str]:
    """Renombra cada archivo a su nombre limpio (si no choca)."""
    renamed: list[str] = []
    for file_path in files:
        path = Path(file_path)
        new_stem = sanitize_filename(path.stem, remove_feat=remove_feat)
        if new_stem and new_stem != path.stem:
            target = path.with_name(new_stem + path.suffix)
            if not target.exists():
                try:
                    path.rename(target)
                    file_path = str(target)
                except OSError:
                    pass
        renamed.append(file_path)
    return renamed


LOUDNORM_FILTER = "loudnorm=I=-14:TP=-1.5:LRA=11"


def _ffmpeg_binary(ffmpeg_location) -> str | None:
    """Ruta del ejecutable ffmpeg a partir de find_ffmpeg()."""
    if not ffmpeg_location:
        return None
    path = Path(str(ffmpeg_location))
    if path.is_dir():
        for name in ("ffmpeg", "ffmpeg.exe"):
            candidate = path / name
            if candidate.is_file():
                return str(candidate)
        return None
    return str(path) if path.is_file() else None


def _run_ffmpeg(cmd: list) -> bool:
    """Ejecuta ffmpeg sin ventana en Windows; True si salió bien."""
    import subprocess

    kwargs: dict = {"capture_output": True, "timeout": 1800}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(
            subprocess, "CREATE_NO_WINDOW", 0
        )
    try:
        return subprocess.run(cmd, **kwargs).returncode == 0
    except Exception:
        return False


def _audio_codec_args(codec: str, bitrate) -> list:
    """Argumentos de códec de ffmpeg para cada formato de salida."""
    if codec == "mp3":
        return ["-c:a", "libmp3lame", "-b:a", f"{bitrate or '192'}k"]
    if codec == "opus":
        return ["-c:a", "libopus", "-b:a", f"{bitrate or '192'}k"]
    if codec == "flac":
        return ["-c:a", "flac"]
    if codec == "wav":
        return ["-c:a", "pcm_s16le"]
    if codec == "m4a":
        return ["-c:a", "aac", "-b:a", f"{bitrate or '192'}k"]
    return ["-c:a", "copy"]


def _probe_duration(file_path, ffmpeg_location) -> Optional[float]:
    """Duración en segundos según ffmpeg -i (sin ffprobe aparte)."""
    binary = _ffmpeg_binary(ffmpeg_location)
    if binary is None:
        return None
    import re as _re
    import subprocess

    try:
        result = subprocess.run(
            [binary, "-i", str(file_path)],
            capture_output=True, timeout=60,
        )
        match = _re.search(
            r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)",
            result.stderr.decode("utf-8", "replace"),
        )
        if match:
            hours, minutes, seconds = match.groups()
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except Exception:
        pass
    return None


SILENCE_FILTER = (
    "silenceremove=start_periods=1:start_duration=0.1:"
    "start_threshold=-50dB"
)


def _apply_audio_polish(
    file_path: str,
    ffmpeg_location,
    codec: str,
    bitrate,
    *,
    loudnorm: bool = False,
    trim_silence: bool = False,
    fade_seconds: int = 0,
) -> bool:
    """
    Pasada de acabado con ffmpeg (Bloque 2): recorte de silencios
    de los extremos, loudnorm y fundidos de entrada/salida, todo en
    una sola pasada. Se hace fuera de yt-dlp a propósito (ver la
    nota de _apply_loudnorm). Si algo falla, el original queda
    intacto y se devuelve False.
    """
    filters: list[str] = []
    if trim_silence:
        # Principio directo; el final, invirtiendo dos veces.
        filters += [SILENCE_FILTER, "areverse",
                    SILENCE_FILTER, "areverse"]
    if loudnorm:
        filters.append(LOUDNORM_FILTER)
    fade = int(fade_seconds or 0)
    if fade > 0:
        filters.append(f"afade=t=in:st=0:d={fade}")
        duration = _probe_duration(file_path, ffmpeg_location)
        if duration and duration > 2 * fade:
            filters.append(
                f"afade=t=out:st={duration - fade:.2f}:d={fade}"
            )
    if not filters:
        return False
    binary = _ffmpeg_binary(ffmpeg_location)
    if binary is None:
        return False
    source = Path(file_path)
    tmp = source.with_name(source.stem + ".polish" + source.suffix)
    cmd = [
        binary, "-y", "-i", str(source),
        "-af", ",".join(filters),
        *_audio_codec_args(codec, bitrate),
        str(tmp),
    ]
    ok = _run_ffmpeg(cmd)
    if ok and tmp.is_file() and tmp.stat().st_size > 0:
        try:
            tmp.replace(source)
            return True
        except OSError:
            pass
    try:
        tmp.unlink(missing_ok=True)
    except Exception:
        pass
    return False


def _apply_loudnorm(file_path: str, ffmpeg_location, bitrate: str) -> bool:
    """Compatibilidad: la pasada de loudnorm de siempre, vía polish."""
    return _apply_audio_polish(
        file_path, ffmpeg_location, "mp3", bitrate, loudnorm=True
    )


def _verify_audio_file(file_path, ffmpeg_location) -> bool:
    """
    Verificación de integridad (Bloque 2): el archivo existe, pesa
    más de 0 y, si hay ffmpeg, sus primeros segundos se decodifican
    sin errores.
    """
    target = Path(file_path)
    try:
        if not target.is_file() or target.stat().st_size <= 0:
            return False
    except OSError:
        return False
    binary = _ffmpeg_binary(ffmpeg_location)
    if binary is not None:
        import subprocess

        try:
            result = subprocess.run(
                [binary, "-v", "error", "-t", "3", "-i", str(target),
                 "-f", "null", "-"],
                capture_output=True, timeout=120,
            )
            if result.returncode != 0:
                return False
        except Exception:
            pass
    return True


def parse_timecode(text) -> Optional[float]:
    """'mm:ss', 'hh:mm:ss' o segundos sueltos → segundos (o None)."""
    value = str(text or "").strip()
    if not value:
        return None
    try:
        if ":" not in value:
            return float(value)
        parts = [float(p) for p in value.split(":")]
    except ValueError:
        return None
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return None


def convert_audio_file(source, target_format: str,
                       bitrate: str = "192",
                       ffmpeg_location=None) -> Path:
    """
    Conversor por lotes (Bloque 2): convierte un audio ya en disco
    a otro formato con ffmpeg, sin volver a descargarlo. No
    sobrescribe: si el destino existe, usa «_convertido».
    """
    fmt = normalize_audio_format(target_format)
    src = Path(source)
    binary = _ffmpeg_binary(find_ffmpeg(ffmpeg_location))
    if binary is None:
        raise DownloadError(ffmpeg_missing_message())
    if not src.is_file():
        raise DownloadError(f"No se encuentra el archivo: {src}")
    dest = src.with_suffix("." + fmt)
    if src.suffix.lower() == "." + fmt:
        raise DownloadError("Ese archivo ya está en ese formato.")
    if dest.exists():
        dest = src.with_name(src.stem + "_convertido." + fmt)
        counter = 2
        while dest.exists():
            dest = src.with_name(
                f"{src.stem}_convertido{counter}." + fmt
            )
            counter += 1
    cmd = [
        binary, "-y", "-i", str(src),
        *_audio_codec_args(fmt, bitrate),
        str(dest),
    ]
    if not _run_ffmpeg(cmd) or not dest.is_file() \
            or dest.stat().st_size <= 0:
        try:
            dest.unlink(missing_ok=True)
        except Exception:
            pass
        raise DownloadError(
            f"No se pudo convertir «{src.name}» a {fmt.upper()}."
        )
    return dest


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
    normalize_audio: bool | None = None,
    remove_non_music: bool | None = None,
    skip_downloaded: bool | None = None,
    usb_drive: str | None = None,
    rate_limit_kbps: int | None = None,
    cancel_event=None,
    mp3_bitrate: str | None = None,
    trim_silence: bool | None = None,
    fade_seconds: int | None = None,
    download_range: tuple | None = None,
    remove_feat: bool | None = None,
    title_hint: str | None = None,
    artist_hint: str | None = None,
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
    # Desde v2.0 (Bloque 5) también pasan enlaces de otras
    # plataformas que yt-dlp soporta (SoundCloud, Bandcamp…): esos
    # no se tocan.
    clean_url, clean_note = clean_media_url(raw_url, download_playlist)
    if clean_note and on_progress is not None:
        on_progress("processing", None, clean_note)

    fmt = normalize_audio_format(audio_format)
    resolved_ffmpeg = find_ffmpeg(ffmpeg_location)
    if resolved_ffmpeg is None and not is_android():
        # Respaldo v1.2.0: en escritorio, si el paquete no traía ffmpeg,
        # se descarga una vez y se reutiliza (ver ensure_ffmpeg).
        resolved_ffmpeg = ensure_ffmpeg(on_progress)
    # Blindaje ffprobe (v3.0.0): con ffmpeg pero sin ffprobe, el
    # incrustado de carátula/metadatos de yt-dlp se apaga en
    # build_ydl_opts (antes tumbaba la descarga en .m4a) y las
    # etiquetas se escriben al final con el respaldo de mutagen.
    have_ffprobe = bool(
        resolved_ffmpeg is not None
        and find_ffprobe(resolved_ffmpeg) is not None
    )
    ffprobe_missing = bool(
        resolved_ffmpeg is not None and not have_ffprobe
    )
    # En Android se ignora el formato de escritorio: sin ffmpeg no hay
    # conversión que valga, se guarda el audio original como siempre.
    # En escritorio, MP3/Opus/FLAC/WAV se convierten con ffmpeg.
    extract_codec = (
        fmt
        if (
            resolved_ffmpeg is not None
            and not is_android()
            and fmt in EXTRACT_FORMATS
        )
        else None
    )
    convert_to_mp3 = extract_codec is not None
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
    elif fmt in EXTRACT_FORMATS and resolved_ffmpeg is None:
        raise DownloadError(ffmpeg_missing_message())
    elif fmt == "m4a":
        format_note = (
            "Guardado en M4A original de YouTube, sin recodificar."
        )
    elif extract_codec in ("flac", "wav"):
        format_note = f"Convertido a {fmt.upper()} sin pérdida."
    elif extract_codec == "opus":
        format_note = "Convertido a Opus."

    # Ajustes con memoria: si la llamada no los trae, se leen de
    # settings.json (la UI los guarda al tocar los interruptores).
    normalize = (
        load_normalize_audio()
        if normalize_audio is None
        else bool(normalize_audio)
    )
    remove_nm = (
        load_remove_non_music()
        if remove_non_music is None
        else bool(remove_non_music)
    )
    bitrate_mp3 = (
        load_mp3_bitrate() if mp3_bitrate is None else str(mp3_bitrate)
    )
    trim = (
        load_trim_silence()
        if trim_silence is None
        else bool(trim_silence)
    )
    fade = (
        load_fade_seconds()
        if fade_seconds is None
        else int(fade_seconds)
    )
    if download_range:
        range_start, range_end = download_range
        if range_end <= range_start:
            raise DownloadError(
                "El fin del recorte debe ser mayor que el inicio."
            )
    skip_dl = (
        load_skip_downloaded()
        if skip_downloaded is None
        else bool(skip_downloaded)
    )
    # SponsorBlock corta con ffmpeg: sin ffmpeg (Android) se
    # desactiva solo y la descarga sigue igual.
    effective_remove_nm = bool(
        remove_nm and resolved_ffmpeg is not None and not is_android()
    )
    archive = (
        str(archive_path()) if (skip_dl and download_playlist) else None
    )
    # Cookies opcionales (Opciones → cookies.txt): si el archivo ya no
    # existe, se ignora en silencio y la descarga sigue sin cookies.
    cookies_file = load_cookies_path() or None
    if cookies_file and not Path(cookies_file).is_file():
        cookies_file = None
    # Límite de velocidad: si la llamada no lo trae, se lee del ajuste.
    rate_limit = (
        load_rate_limit_kbps()
        if rate_limit_kbps is None
        else max(0, int(rate_limit_kbps))
    )

    def _check_cancel() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadError("Descarga cancelada.")

    # Destino USB (solo Windows, modo coche): MP3 192, nombres
    # seguros y, en playlists, subcarpeta con las pistas numeradas.
    usb_letter: str | None = None
    outtmpl_override: str | None = None
    restrict_names = False
    if usb_drive is not None:
        usb_letter = str(usb_drive).strip().upper().rstrip(":")
        if (
            len(usb_letter) != 1
            or not usb_letter.isalpha()
            or usb_letter == "C"
        ):
            raise DownloadError("Destino USB no válido.")
        if resolved_ffmpeg is None:
            raise DownloadError(ffmpeg_missing_message())
        fmt = "mp3"
        convert_to_mp3 = True
        extract_codec = "mp3"
        restrict_names = True
        if download_playlist:
            outtmpl_override = (
                f"{usb_letter}:/%(playlist_title)s/"
                "%(playlist_index)02d - %(title)s.%(ext)s"
            )
        else:
            outtmpl_override = f"{usb_letter}:/%(title)s.%(ext)s"

    try:
        import yt_dlp  # importación diferida a propósito
    except ImportError as exc:
        raise DownloadError(
            "Falta la dependencia yt-dlp. Instala los requisitos con: "
            "pip install -r requirements.txt"
        ) from exc

    if usb_letter is not None:
        out_dir = Path(f"{usb_letter}:/")
    elif output_dir:
        out_dir = Path(output_dir).expanduser()
    else:
        out_dir = default_output_dir()
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        if is_android() and _is_write_permission_error(exc):
            raise DownloadError(ANDROID_WRITE_ERROR_MESSAGE) from exc
        raise DownloadError(
            f"No se pudo crear la carpeta de salida {out_dir}: {exc}"
        ) from exc

    collected_files: list[str] = []
    titles: list[str] = []

    def _collect_hook(info: dict) -> None:
        # Reenvía el progreso y, al terminar cada pieza, anota el archivo
        # final: el MP3 convertido, o el original si no hubo conversión.
        # Si la cola canceló esta descarga, se aborta en el siguiente
        # evento de progreso levantando el error de cancelación.
        _check_cancel()
        make_progress_hook(on_progress, converting=convert_to_mp3)(info)
        if info.get("status") == "finished":
            filename = info.get("filename")
            if filename:
                final_path = (
                    str(Path(filename).with_suffix("." + extract_codec))
                    if extract_codec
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
        quality_mode="max" if usb_letter is not None else quality_mode,
        remove_non_music=effective_remove_nm,
        download_archive=archive,
        outtmpl_override=outtmpl_override,
        restrict_filenames=restrict_names,
        cookies_file=cookies_file,
        rate_limit_kbps=rate_limit,
        ffprobe_available=have_ffprobe,
        mp3_bitrate="192" if usb_letter is not None else bitrate_mp3,
        download_range=download_range,
    )

    def _run_once(run_opts: dict, target_url: str):
        with yt_dlp.YoutubeDL(run_opts) as ydl:
            return ydl.extract_info(target_url, download=True)

    def _run_with_fallback(run_opts: dict, target_url: str):
        # Red de seguridad por capas:
        # - Error de formato («Requested format is not
        #   available», v3.0.4): se reintenta con el MISMO
        #   cliente relajando el formato (FORMAT_RELAX_CHAIN);
        #   el segundo método ya no vuelve a pedir el formato
        #   estricto que acaba de fallar.
        # - Bloqueo de YouTube (bot, 403, 429): se rota el
        #   cliente de reproducción (PLAYER_CLIENT_FALLBACKS)
        #   y con cada cliente se repite la cadena de formatos.
        # - Cualquier otro error se propaga al primer intento.
        last_exc: Exception | None = None
        cache_poisoned = False
        for clients in [None, *PLAYER_CLIENT_FALLBACKS]:
            attempt_opts = run_opts
            if clients:
                attempt_opts = dict(run_opts)
                attempt_opts["extractor_args"] = {
                    "youtube": {"player_client": clients}
                }
                if cache_poisoned:
                    # Tras un 403 la caché de firmas de yt-dlp
                    # puede estar podrida (v3.0.5): el reintento
                    # va sin caché y con una pequeña pausa
                    # antes de rotar de cliente.
                    attempt_opts["cachedir"] = False
                    time.sleep(2)
                if on_progress is not None:
                    on_progress(
                        "processing", None,
                        "YouTube ha bloqueado el intento; "
                        "probando otro método…",
                    )
            for fmt in [None, *FORMAT_RELAX_CHAIN]:
                opts = attempt_opts
                if fmt is not None:
                    opts = dict(attempt_opts)
                    opts["format"] = fmt
                    if on_progress is not None:
                        on_progress(
                            "processing", None,
                            "Esa pista no ofrece el formato "
                            "pedido; probando uno más "
                            "flexible…",
                        )
                try:
                    return _run_once(opts, target_url)
                except Exception as exc:
                    last_exc = exc
                    if _is_format_error(exc):
                        continue  # formato siguiente, mismo cliente
                    if _is_block_error(exc):
                        cache_poisoned = "403" in str(exc)
                        break  # cliente siguiente
                    raise
        raise last_exc if last_exc is not None else DownloadError(
            "Descarga fallida."
        )

    def _rescue_with_alternative(title: str, artist: str,
                                 base_opts: dict,
                                 failed_url: str) -> bool:
        """
        Rescate por otra versión (v3.0.5, generalizado en
        v3.0.6): la pista agotó clientes y formatos, así que
        se busca otra subida del mismo tema y se descarga
        esa. Vale para álbumes/playlists Y para canciones
        sueltas. Sin artista se busca solo por el título
        (más candidatos). Cada paso queda registrado en la
        Consola vía on_progress: nada falla en silencio.
        """
        title = (title or "").strip()
        if not title:
            return False
        artist = (artist or "").strip()
        query = f"{title} {artist}".strip()
        failed_id = _video_id_from_watch_url(failed_url)

        def _say(text: str) -> None:
            if on_progress is not None:
                on_progress("processing", None, text)

        _say(f"🔎 Buscando otra versión para: {query}")
        try:
            candidates = search_videos(
                query, limit=3 if artist else 5
            )
        except Exception:
            candidates = []
        for cand in candidates:
            cand_url = str(cand.get("url") or "")
            if not cand_url:
                continue
            cand_id = _video_id_from_watch_url(cand_url)
            if failed_id and cand_id == failed_id:
                continue  # la subida que acaba de fallar, fuera
            _say(
                "🔁 Reintentando con otra versión de la "
                f"canción: {cand.get('title') or title} "
                f"({cand_id or '?'})"
            )
            alt_opts = dict(base_opts)
            alt_opts.pop("playlist_items", None)
            try:
                _run_with_fallback(alt_opts, cand_url)
                return True
            except Exception:
                continue
        _say(
            "⚠️ No se encontraron otras subidas válidas "
            f"para: {title}"
        )
        return False

    def _probe_title(url: str) -> tuple[str, str]:
        """Título y artista de una URL sin descargar (o vacío)."""
        try:
            with yt_dlp.YoutubeDL({
                "extract_flat": True,
                "quiet": True,
                "no_warnings": True,
                "noplaylist": True,
            }) as ydl:
                meta = ydl.extract_info(url, download=False)
        except Exception:
            return "", ""
        if not isinstance(meta, dict):
            return "", ""
        return (
            str(meta.get("title") or ""),
            str(meta.get("channel") or meta.get("uploader")
                or ""),
        )

    failures: list[dict] = []
    info = None
    per_entry = False
    if download_playlist and classify_youtube_url(raw_url) in (
        "playlist",
        "song_with_list",
    ):
        # Playlists canción a canción (blindaje v2.0): si una falla,
        # las demás siguen y el fallo queda anotado con su error
        # exacto para poder reintentar solo las fallidas. Cada
        # canción se pide con playlist_items, así yt-dlp conserva el
        # contexto de la lista (título, orden y archivo de ya
        # descargadas). Si la lectura de la lista falla, se cae al
        # modo de siempre (una sola llamada para toda la playlist).
        flat_info = None
        try:
            with yt_dlp.YoutubeDL({
                "extract_flat": True,
                "quiet": True,
                "no_warnings": True,
                "noplaylist": False,
            }) as ydl:
                flat_info = ydl.extract_info(clean_url, download=False)
        except Exception:
            flat_info = None
        flat_entries: list[dict] = []
        if isinstance(flat_info, dict):
            flat_entries = [
                e for e in (flat_info.get("entries") or [])
                if isinstance(e, dict)
            ]
        if flat_entries:
            per_entry = True
            total = len(flat_entries)
            for index, entry in enumerate(flat_entries, start=1):
                _check_cancel()
                entry_title = (
                    str(entry.get("title", "")) or f"pista {index}"
                )
                if on_progress is not None:
                    on_progress(
                        "processing", None,
                        f"🎵 {index}/{total}: {entry_title}",
                    )
                entry_opts = dict(opts)
                entry_opts["playlist_items"] = str(index)
                try:
                    _run_with_fallback(entry_opts, clean_url)
                except Exception as exc:
                    _check_cancel()
                    if is_android() and _is_write_permission_error(exc):
                        raise DownloadError(
                            ANDROID_WRITE_ERROR_MESSAGE
                        ) from exc
                    # Respaldo por otra versión (v3.0.5): con
                    # 403 o sin el formato pedido, antes de
                    # darla por fallida se busca otra subida
                    # del mismo tema y se descarga esa.
                    rescued = _is_rescue_error(exc) and \
                        _rescue_with_alternative(
                            entry_title,
                            str(entry.get("channel")
                                or entry.get("uploader") or ""),
                            entry_opts,
                            str(entry.get("url") or clean_url),
                        )
                    if not rescued:
                        entry_url = str(entry.get("url") or "")
                        if not entry_url and entry.get("id") \
                                and is_youtube_url(clean_url):
                            entry_url = (
                                "https://www.youtube.com/watch?v="
                                f"{entry['id']}"
                            )
                        if not entry_url:
                            entry_url = str(
                                entry.get("webpage_url")
                                or clean_url
                            )
                        failures.append({
                            "title": entry_title,
                            "url": entry_url,
                            "error": str(exc),
                        })
                        if on_progress is not None:
                            on_progress(
                                "processing", None,
                                f"⚠️ Falló «{entry_title}»: {exc}",
                            )
                if index < total:
                    time.sleep(random.uniform(1.0, 3.0))
            info = {
                "title": str(flat_info.get("title", "")),
                "entries": flat_entries,
            }
    if info is None:
        try:
            info = _run_with_fallback(opts, clean_url)
        except Exception as exc:  # yt-dlp lanza varios tipos
            if is_android() and _is_write_permission_error(exc):
                raise DownloadError(ANDROID_WRITE_ERROR_MESSAGE) from exc
            # Rescate por otra versión también en canciones
            # sueltas (v3.0.6): la cola baja los álbumes pista
            # a pista por ESTA rama, y en la v3.0.5 el rescate
            # solo existía en la rama de playlist entera, así
            # que nunca se disparaba desde el buscador de
            # Álbumes. El título sale de la pista que da la
            # interfaz o, si no, de leer los datos del enlace.
            rescued = False
            if _is_rescue_error(exc):
                hint = (
                    title_hint
                    if title_hint
                    and not title_hint.startswith("http")
                    else ""
                )
                artist = artist_hint or ""
                if not hint:
                    hint, artist = _probe_title(clean_url)
                if hint:
                    rescued = _rescue_with_alternative(
                        hint, artist, opts, clean_url
                    )
                    if rescued:
                        info = {"title": hint}
            if not rescued:
                raise DownloadError(
                    f"No se pudo completar la descarga: {exc}"
                ) from exc

    playlist_title = ""
    if isinstance(info, dict):
        entries = info.get("entries")
        if isinstance(entries, list):
            playlist_title = str(info.get("title", ""))
            titles.extend(
                str(e.get("title", "")) for e in entries if isinstance(e, dict)
            )
            playlist_count: Optional[int] = len(entries)
        else:
            titles.append(str(info.get("title", "")))
            playlist_count = None
    else:
        playlist_count = None

    # Respaldo: si el hook no anotó archivos, busca audios en la
    # carpeta. En modo por canción NO se usa: recogería archivos
    # antiguos y los daría por descargados ahora.
    if not collected_files and not per_entry and out_dir.is_dir():
        if extract_codec:
            patterns = [f"*.{extract_codec}"]
        elif not is_android() and fmt == "m4a":
            patterns = ["*.m4a"]
        else:
            patterns = ["*.m4a", "*.webm", "*.opus", "*.mp3"]
        for pattern in patterns:
            collected_files.extend(str(p) for p in sorted(out_dir.glob(pattern)))

    # Nombres limpios en todas las plataformas (sin basura de
    # YouTube, sin emojis ni caracteres conflictivos).
    feat_off = (
        load_clean_remove_feat()
        if remove_feat is None
        else bool(remove_feat)
    )
    collected_files = _rename_cleaned(
        collected_files, remove_feat=feat_off
    )

    # Verificación de integridad (Bloque 2): ningún archivo vacío
    # o dañado se entrega como si estuviera bien.
    if collected_files:
        verified_files: list[str] = []
        for file_path in collected_files:
            if _verify_audio_file(file_path, resolved_ffmpeg):
                verified_files.append(file_path)
            else:
                failures.append({
                    "title": Path(file_path).name,
                    "url": "",
                    "error": "El archivo final quedó vacío o "
                             "dañado y se ha descartado.",
                })
                if on_progress is not None:
                    on_progress(
                        "processing", None,
                        f"⚠️ «{Path(file_path).name}» quedó "
                        "dañado y se descarta.",
                    )
        collected_files = verified_files
        if not collected_files and not per_entry:
            raise DownloadError(
                "La descarga terminó pero el archivo quedó vacío "
                "o dañado. Prueba de nuevo."
            )

    # Acabado de audio (Bloque 2): recorte de silencios, loudnorm
    # (solo MP3) y fundidos, en una sola pasada de ffmpeg por
    # archivo convertido. Si la pasada falla, el archivo se queda
    # tal cual.
    if extract_codec and collected_files:
        want_loudnorm = bool(normalize and extract_codec == "mp3")
        if want_loudnorm or trim or fade:
            if on_progress is not None:
                on_progress(
                    "processing", None, "Aplicando el acabado "
                    "de audio…"
                )
            if extract_codec == "mp3":
                polish_bitrate = bitrate_mp3
            elif extract_codec == "opus":
                polish_bitrate = (
                    "192"
                    if normalize_quality_mode(quality_mode) == "max"
                    else "96"
                )
            else:
                polish_bitrate = None
            for file_path in collected_files:
                if file_path.lower().endswith("." + extract_codec):
                    _apply_audio_polish(
                        file_path, resolved_ffmpeg, extract_codec,
                        polish_bitrate,
                        loudnorm=want_loudnorm,
                        trim_silence=trim,
                        fade_seconds=fade,
                    )

    # Respaldo de etiquetas (v3.0.0): si el incrustado de ffmpeg
    # no se hizo —falta ffprobe, o no hay ffmpeg (móvil)—, las
    # etiquetas y la carátula se escriben con mutagen antes de
    # organizar (así la organización por artista/álbum también
    # funciona en modo degradado). La descarga jamás depende de
    # este paso: si falla, el archivo se queda tal cual.
    embed_done_by_ffmpeg = bool(
        have_ffprobe
        and resolved_ffmpeg
        and (extract_codec == "mp3"
             or (fmt == "m4a" and not extract_codec))
    )
    if collected_files and not embed_done_by_ffmpeg:
        tagged_count = 0
        for file_path in collected_files:
            if Path(file_path).suffix.lower() not in (
                ".mp3", ".m4a", ".flac", ".opus",
            ):
                continue
            meta = _fallback_metadata(info, file_path, playlist_title)
            if _apply_mutagen_tags(
                file_path,
                title=meta["title"],
                artist=meta["artist"],
                album=meta["album"],
                cover_bytes=meta["cover"],
            ):
                tagged_count += 1
        if on_progress is not None and ffprobe_missing:
            if tagged_count:
                on_progress(
                    "processing", None,
                    "ℹ️ En este equipo falta ffprobe: la música "
                    "se ha guardado bien y las etiquetas se han "
                    "escrito con el respaldo interno, sin "
                    "incrustar la carátula con ffmpeg.",
                )
            else:
                on_progress(
                    "processing", None,
                    "ℹ️ En este equipo falta ffprobe: la música "
                    "se ha guardado bien, pero sin carátula ni "
                    "metadatos incrustados.",
                )

    # Organización en subcarpetas (ajuste con memoria): se mueven las
    # descargas nuevas a su sitio según los metadatos. En modo USB no
    # se toca nada: el coche manda su propia estructura plana.
    organize_mode = load_organize_mode()
    if organize_mode != "none" and usb_letter is None and collected_files:
        collected_files = _organize_downloaded(
            collected_files, info, out_dir, organize_mode, download_playlist
        )

    # Aviso de duplicados (Bloque 3): si en la carpeta ya había una
    # canción con el mismo título+artista normalizado, se avisa
    # (el archive.txt no cubre archivos copiados a mano).
    if collected_files and on_progress is not None:
        try:
            new_paths = {str(Path(f)) for f in collected_files}
            existing_keys = {
                library_match_key(entry)
                for entry in scan_library(out_dir)
                if entry["path"] not in new_paths
            }
            for file_path in collected_files:
                file_tags = read_audio_tags(file_path)
                key = (
                    normalize_match_key(
                        file_tags.get("title")
                        or clean_title(Path(file_path).stem)
                    )
                    + "|"
                    + normalize_match_key(file_tags.get("artist"))
                )
                if key in existing_keys:
                    on_progress(
                        "processing", None,
                        "⚠️ Ya tenías una canción igual en la "
                        f"carpeta: {Path(file_path).name}",
                    )
        except Exception:
            pass

    # Historial buscable (Bloque 3): éxitos y fallos, con fecha.
    try:
        stamp = time.strftime("%Y-%m-%d %H:%M")
        history_entries = [
            {
                "date": stamp,
                "title": Path(f).stem,
                "url": raw_url,
                "format": Path(f).suffix.lstrip("."),
                "status": "ok",
                "error": "",
            }
            for f in collected_files
        ]
        history_entries += [
            {
                "date": stamp,
                "title": failure.get("title", ""),
                "url": failure.get("url", ""),
                "format": "",
                "status": "error",
                "error": failure.get("error", ""),
            }
            for failure in failures
        ]
        if history_entries:
            append_history(history_entries)
    except Exception:
        pass

    if on_progress is not None:
        if convert_to_mp3:
            on_progress("finished", 100.0, "Descarga completada.")
        else:
            # La UI debe dejar claro que NO es un MP3.
            on_progress("finished", 100.0, format_note)

    return DownloadResult(
        title=playlist_title or (titles[0] if titles else ""),
        files=collected_files,
        output_dir=str(out_dir),
        playlist_count=playlist_count,
        converted_to_mp3=convert_to_mp3,
        format_note=format_note,
        failures=failures,
    )


# ---------------------------------------------------------------------------
# Bloque 3 (v2.0): biblioteca, metadatos y organización
# ---------------------------------------------------------------------------

AUDIO_EXTENSIONS = (
    ".mp3", ".m4a", ".webm", ".opus", ".flac", ".wav", ".ogg",
)


def normalize_match_key(text) -> str:
    """Clave de comparación: minúsculas, sin acentos ni símbolos."""
    value = unicodedata.normalize("NFKD", str(text or ""))
    value = "".join(c for c in value if not unicodedata.combining(c))
    value = re.sub(r"[^a-z0-9]+", " ", value.lower())
    return " ".join(value.split())


def _title_from_filename(path: Path) -> str:
    stem = re.sub(r"^\d+\s*-\s*", "", path.stem)
    return clean_title(stem)


def scan_library(folder) -> list[dict]:
    """
    Recorre la carpeta (y sus subcarpetas) y describe cada audio:
    título/artista/álbum de las etiquetas si las hay, y si no, del
    nombre del archivo.
    """
    root = Path(folder)
    entries: list[dict] = []
    if not root.is_dir():
        return entries
    for path in sorted(root.rglob("*")):
        if not path.is_file() \
                or path.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        tags = read_audio_tags(path)
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        entries.append({
            "path": str(path),
            "name": path.name,
            "title": tags.get("title") or _title_from_filename(path),
            "artist": tags.get("artist", ""),
            "album": tags.get("album", ""),
            "year": tags.get("year", ""),
            "genre": tags.get("genre", ""),
            "bpm": tags.get("bpm"),
            "size": size,
        })
    return entries


def library_match_key(entry: dict) -> str:
    return (
        normalize_match_key(entry.get("title"))
        + "|"
        + normalize_match_key(entry.get("artist"))
    )


def find_duplicate_groups(entries: list[dict]) -> list[list[dict]]:
    """Grupos de canciones con el mismo título+artista normalizado."""
    groups: dict[str, list[dict]] = {}
    for entry in entries:
        if not normalize_match_key(entry.get("title")):
            continue
        groups.setdefault(library_match_key(entry), []).append(entry)
    return [g for g in groups.values() if len(g) > 1]


def library_stats(folder, ffmpeg_location=None) -> dict:
    """Estadísticas: canciones, peso, duración y artistas top."""
    entries = scan_library(folder)
    total_size = sum(e["size"] for e in entries)
    total_duration: Optional[float] = None
    binary = _ffmpeg_binary(find_ffmpeg(ffmpeg_location))
    if binary is not None and entries:
        total = 0.0
        measured = 0
        for entry in entries[:300]:
            duration = _probe_duration(entry["path"], ffmpeg_location)
            if duration:
                total += duration
                measured += 1
        if measured:
            total_duration = total
    artists: dict[str, int] = {}
    for entry in entries:
        if entry["artist"]:
            artists[entry["artist"]] = artists.get(entry["artist"], 0) + 1
    top_artists = sorted(
        artists.items(), key=lambda kv: (-kv[1], kv[0])
    )[:5]
    by_format: dict[str, int] = {}
    for entry in entries:
        ext = Path(entry["path"]).suffix.lstrip(".").lower()
        by_format[ext] = by_format.get(ext, 0) + 1
    return {
        "count": len(entries),
        "total_size": total_size,
        "total_duration": total_duration,
        "top_artists": top_artists,
        "by_format": by_format,
    }


def format_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} GB"


def write_m3u8(folder, entries: list[dict] | None = None,
               filename: str = "TubeAudio.m3u8",
               ffmpeg_location=None) -> Path:
    """
    Genera/actualiza la lista .m3u8 de la carpeta (para VLC y
    radios de coche), con rutas relativas y duración si se puede
    medir.
    """
    root = Path(folder)
    if entries is None:
        entries = scan_library(root)
    lines = ["#EXTM3U"]
    for entry in entries:
        duration = _probe_duration(entry["path"], ffmpeg_location)
        label = (
            f"{entry['artist']} - {entry['title']}"
            if entry["artist"]
            else entry["title"]
        )
        lines.append(
            f"#EXTINF:{int(duration) if duration else -1},{label}"
        )
        try:
            relative = Path(entry["path"]).relative_to(root)
            lines.append(str(relative))
        except ValueError:
            lines.append(entry["path"])
    target = root / filename
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def _build_id3v2(tags: dict) -> bytes:
    """Etiqueta ID3v2.3 con los campos de texto dados."""
    mapping = [
        ("title", "TIT2"), ("artist", "TPE1"), ("album", "TALB"),
        ("year", "TYER"), ("genre", "TCON"), ("bpm", "TBPM"),
    ]
    frames = b""
    for key, frame_id in mapping:
        value = tags.get(key)
        if value in (None, ""):
            continue
        payload = b"\x03" + str(value).encode("utf-8")
        frames += (
            frame_id.encode("ascii")
            + struct.pack(">I", len(payload))
            + b"\x00\x00"
            + payload
        )
    size = len(frames)
    synchsafe = bytes([
        (size >> 21) & 0x7F, (size >> 14) & 0x7F,
        (size >> 7) & 0x7F, size & 0x7F,
    ])
    return b"ID3" + bytes([3, 0, 0]) + synchsafe + frames


def write_audio_tags(path, tags: dict) -> None:
    """
    Editor de etiquetas (Bloque 3): escribe título, artista,
    álbum, año, género y BPM. Solo MP3 (ID3v2): el formato M4A no
    se puede reescribir con la librería estándar sin arriesgar el
    archivo, así que se avisa limpiamente.
    """
    target = Path(path)
    if target.suffix.lower() != ".mp3":
        raise DownloadError(
            "Solo se pueden editar las etiquetas de archivos MP3; "
            f"«{target.name}» es {target.suffix.lstrip('.').upper()}. "
            "Si lo conviertes a MP3 con el conversor, podrás "
            "editarlo."
        )
    data = target.read_bytes()
    if data[:3] == b"ID3" and len(data) >= 10:
        old_size = 0
        for byte in data[6:10]:
            old_size = (old_size << 7) | (byte & 0x7F)
        data = data[10 + old_size:]
    target.write_bytes(_build_id3v2(tags) + data)


_FAT32_UNSAFE_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def fat32_safe_name(name: str) -> str:
    """Nombre seguro para FAT32 (radios de coche y pendrives)."""
    return _FAT32_UNSAFE_RE.sub("_", name).strip(" .") or "audio"


def sync_library_to_usb(folder, target_dir) -> tuple[int, int, int]:
    """
    Exportador a USB (Bloque 3): copia al destino solo las
    canciones que no estén ya (mismo nombre tras sanear y mismo
    tamaño), con nombres seguros para FAT32. Devuelve
    (copiadas, saltadas, fallos).
    """
    target = Path(target_dir)
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise DownloadError(
            f"No se pudo crear la carpeta de destino {target}: {exc}"
        ) from exc
    copied = skipped = failed = 0
    for entry in scan_library(folder):
        source = Path(entry["path"])
        dest = target / fat32_safe_name(source.name)
        try:
            if dest.is_file() and dest.stat().st_size == entry["size"]:
                skipped += 1
                continue
            shutil.copy2(source, dest)
            copied += 1
        except OSError:
            failed += 1
    return copied, skipped, failed


# --- Favoritos (Bloque 4 los usa el reproductor; viven en ajustes) ---

def load_favorites() -> list[str]:
    value = _load_settings().get("favorites")
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


def save_favorites(paths: list[str]) -> None:
    data = _load_settings()
    data["favorites"] = list(paths)
    _save_settings(data)


def toggle_favorite(path: str) -> bool:
    """Añade o quita un favorito; devuelve el estado nuevo."""
    favorites = load_favorites()
    if path in favorites:
        favorites.remove(path)
        save_favorites(favorites)
        return False
    favorites.append(path)
    save_favorites(favorites)
    return True


# --- Historial de descargas (Bloque 3) ---

def history_file_path() -> Path:
    return _SETTINGS_PATH.parent / "history.json"


def load_history() -> list[dict]:
    try:
        data = json.loads(
            history_file_path().read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


def append_history(entries: list[dict]) -> None:
    history = load_history()
    history.extend(entries)
    history = history[-500:]
    try:
        history_file_path().parent.mkdir(parents=True, exist_ok=True)
        history_file_path().write_text(
            json.dumps(history, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
    except OSError:
        pass


def search_history(query: str = "", status: str = "") -> list[dict]:
    """Historial filtrado por texto y estado, lo nuevo primero."""
    needle = normalize_match_key(query)
    results = []
    for entry in reversed(load_history()):
        if status and entry.get("status") != status:
            continue
        if needle:
            haystack = normalize_match_key(
                f"{entry.get('title', '')} {entry.get('url', '')} "
                f"{entry.get('format', '')} {entry.get('date', '')}"
            )
            if needle not in haystack:
                continue
        results.append(entry)
    return results


def get_stream_url(media_url: str) -> Optional[str]:
    """
    URL de streaming directa del mejor audio (Bloque 4: vista
    previa sin descargar). None si no se puede obtener.
    """
    try:
        import yt_dlp
    except ImportError:
        return None
    try:
        with yt_dlp.YoutubeDL(
            {"quiet": True, "no_warnings": True, "noplaylist": True}
        ) as ydl:
            info = ydl.extract_info(media_url, download=False)
    except Exception:
        return None
    if not info:
        return None
    formats = [
        f for f in (info.get("formats") or [])
        if f.get("url") and f.get("acodec") not in (None, "none")
    ]
    if not formats:
        return info.get("url")
    audio_only = [
        f for f in formats if f.get("vcodec") in (None, "none")
    ]
    pool = audio_only or formats
    best = max(pool, key=lambda f: f.get("abr") or 0)
    return best.get("url")


# ---------------------------------------------------------------------------
# Bloque 5 (v2.0): multi-plataforma y copia de seguridad
# ---------------------------------------------------------------------------

_YOUTUBE_SUFFIXES = ("youtube.com", "youtu.be", "youtube-nocookie.com")


def is_youtube_url(url) -> bool:
    """True si el enlace es de YouTube (o sus dominios cortos)."""
    try:
        host = (_urlparse(str(url or "")).netloc or "").lower()
        host = host.split(":")[0]
    except Exception:
        return False
    return any(
        host == suffix or host.endswith("." + suffix)
        for suffix in _YOUTUBE_SUFFIXES
    )


# Sitios de audio/vídeo que yt-dlp sabe descargar y que el detector
# del portapapeles acepta (v2.0.1: antes saltaba con cualquier URL,
# por ejemplo una de GitHub, y molestaba sin motivo).
SUPPORTED_MEDIA_DOMAINS = (
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "soundcloud.com",
    "bandcamp.com",
    "vimeo.com",
    "dailymotion.com",
    "twitch.tv",
    "mixcloud.com",
)


def is_supported_media_url(url) -> bool:
    """True si el enlace es de un sitio de audio/vídeo soportado."""
    try:
        host = (_urlparse(str(url or "")).netloc or "").lower()
        host = host.split(":")[0]
    except Exception:
        return False
    return any(
        host == domain or host.endswith("." + domain)
        for domain in SUPPORTED_MEDIA_DOMAINS
    )


def classify_media_url(url) -> str:
    """
    Como classify_youtube_url pero para cualquier plataforma:
    los enlaces que no son de YouTube devuelven "external" y los
    resuelve yt-dlp (SoundCloud, Bandcamp y cientos de sitios).
    """
    if is_youtube_url(url):
        kind = classify_youtube_url(url)
        return {
            "playlist": "youtube_playlist",
            "song_with_list": "youtube_song_with_list",
        }.get(kind, "youtube_song")
    return "external"


def clean_media_url(url, download_playlist: bool):
    """
    Limpia el enlace según su plataforma: los de YouTube pasan
    por el limpiador de siempre; los demás van tal cual a yt-dlp.
    """
    raw = (url or "").strip()
    if is_youtube_url(raw):
        return clean_youtube_url(raw, download_playlist)
    return raw, ""


def export_backup() -> dict:
    """
    Copia de seguridad (Bloque 5): ajustes (incluye recientes y
    favoritos), el archive.txt de canciones ya bajadas, la cola
    pendiente y el historial, en un solo diccionario JSON.
    """
    archive_file = archive_path()
    archive_lines: list[str] = []
    if archive_file.is_file():
        try:
            archive_lines = [
                line
                for line in archive_file.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
                if line.strip()
            ]
        except OSError:
            archive_lines = []
    queue = [
        {
            "url": item["url"],
            "playlist": item["playlist"],
            "usb": item["usb"],
            "range": (
                list(item["range"]) if item.get("range") else None
            ),
        }
        for item in load_saved_queue()
    ]
    return {
        "app": "TubeAudio",
        "backup_version": 1,
        "settings": _load_settings(),
        "archive": archive_lines,
        "queue": queue,
        "history": load_history(),
    }


def import_backup(data: dict) -> list[str]:
    """
    Restaura una copia creada con export_backup(). Devuelve la
    lista de avisos (lo que no se pudo restaurar y por qué).
    """
    warnings: list[str] = []
    if not isinstance(data, dict) or data.get("app") != "TubeAudio":
        raise DownloadError(
            "Ese archivo no es una copia de TubeAudio."
        )
    settings = data.get("settings")
    if isinstance(settings, dict):
        _save_settings(settings)
    else:
        warnings.append("La copia no traía ajustes.")
    archive_lines = data.get("archive")
    if isinstance(archive_lines, list):
        try:
            archive_path().parent.mkdir(parents=True, exist_ok=True)
            archive_path().write_text(
                "\n".join(
                    str(line) for line in archive_lines if line
                ) + "\n",
                encoding="utf-8",
            )
        except OSError:
            warnings.append("No se pudo restaurar el archive.txt.")
    history = data.get("history")
    if isinstance(history, list):
        try:
            history_file_path().parent.mkdir(
                parents=True, exist_ok=True
            )
            history_file_path().write_text(
                json.dumps(
                    [h for h in history if isinstance(h, dict)],
                    ensure_ascii=False, indent=1,
                ),
                encoding="utf-8",
            )
        except OSError:
            warnings.append("No se pudo restaurar el historial.")
    queue = data.get("queue")
    if isinstance(queue, list):
        save_queue(queue)
    return warnings


# ---------------------------------------------------------------------------
# Bloque 6 (v2.0): temas y diagnóstico
# ---------------------------------------------------------------------------

THEME_MODES = ("dark", "light", "amoled")
DEFAULT_THEME_MODE = "dark"
ACCENT_COLORS = {
    "verde": "#16a34a",
    "azul": "#2563eb",
    "morado": "#7c3aed",
    "naranja": "#ea580c",
    "rosa": "#db2777",
    "rojo": "#dc2626",
}
DEFAULT_ACCENT = "verde"


def load_theme_mode() -> str:
    value = _load_settings().get("theme_mode")
    return value if value in THEME_MODES else DEFAULT_THEME_MODE


def save_theme_mode(mode: str) -> None:
    data = _load_settings()
    data["theme_mode"] = (
        mode if mode in THEME_MODES else DEFAULT_THEME_MODE
    )
    _save_settings(data)


def load_accent_color() -> str:
    value = _load_settings().get("accent_color")
    return value if value in ACCENT_COLORS else DEFAULT_ACCENT


def save_accent_color(name: str) -> None:
    data = _load_settings()
    data["accent_color"] = (
        name if name in ACCENT_COLORS else DEFAULT_ACCENT
    )
    _save_settings(data)


def run_diagnostics(output_dir=None) -> dict:
    """
    Comprobación del sistema (Bloque 6): versión de yt-dlp,
    ffmpeg presente y su versión, YouTube alcanzable, espacio
    libre en la carpeta de destino y plataforma.
    """
    result: dict = {"platform": sys.platform}
    try:
        import yt_dlp

        result["ytdlp_version"] = yt_dlp.version.__version__
    except Exception:
        result["ytdlp_version"] = None
    ffmpeg_location = find_ffmpeg()
    result["ffmpeg_path"] = ffmpeg_location
    result["ffprobe_path"] = find_ffprobe()
    result["ffmpeg_dir"] = get_ffmpeg_dir()
    result["ffmpeg_version"] = None
    binary = _ffmpeg_binary(ffmpeg_location)
    if binary is not None:
        import subprocess

        try:
            proc = subprocess.run(
                [binary, "-version"],
                capture_output=True, timeout=15,
            )
            first = proc.stdout.decode(
                "utf-8", "replace"
            ).splitlines()
            if first:
                result["ffmpeg_version"] = first[0].strip()
        except Exception:
            pass
    try:
        import urllib.request

        request = urllib.request.Request(
            "https://www.youtube.com/generate_204",
            method="GET",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            result["youtube_reachable"] = response.status in (
                200, 204,
            )
    except Exception:
        result["youtube_reachable"] = False
    try:
        target = Path(output_dir) if output_dir else Path.home()
        result["disk_free_bytes"] = shutil.disk_usage(target).free
    except Exception:
        result["disk_free_bytes"] = None
    result["android"] = is_android()
    return result


def parse_playlist_link(text: str) -> str | None:
    """
    Si el texto es un enlace directo de playlist/álbum de
    YouTube o YouTube Music (youtube.com/playlist?list=...,
    music.youtube.com/playlist?list=... o un enlace con
    list=), devuelve su URL canónica de playlist; si no, None.
    """
    value = (text or "").strip()
    if not value or "list=" not in value:
        return None
    if not any(
        host in value
        for host in ("youtube.com", "youtu.be", "youtube-nocookie.com")
    ):
        return None
    playlist_id = _playlist_id_from_url(value)
    if not playlist_id:
        return None
    return "https://www.youtube.com/playlist?list=" + playlist_id


def _video_id_from_watch_url(url: str) -> str:
    """El parámetro v= de una URL de vídeo (o cadena vacía)."""
    from urllib.parse import parse_qs, urlparse

    try:
        values = parse_qs(urlparse(str(url)).query).get("v") or []
    except ValueError:
        return ""
    return values[0] if values else ""
