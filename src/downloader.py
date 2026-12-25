"""
downloader.py — Lógica de descarga de SegoviaTubeMP3 (sin interfaz gráfica).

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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

# Calidades de audio permitidas (kbps). La UI ofrece exactamente estas tres.
QUALITIES: dict[str, str] = {
    "128": "128",
    "192": "192",
    "320": "320",
}
DEFAULT_QUALITY = "192"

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


# ---------------------------------------------------------------------------
# Utilidades de entorno
# ---------------------------------------------------------------------------

def is_ffmpeg_available(ffmpeg_location: Optional[str] = None) -> bool:
    """Devuelve True si ffmpeg está accesible."""
    candidate = ffmpeg_location or os.environ.get("FFMPEG_LOCATION") or "ffmpeg"
    if Path(candidate).is_file():
        return True
    return shutil.which(candidate) is not None


def ffmpeg_missing_message() -> str:
    """Mensaje claro (no un crash) cuando falta ffmpeg."""
    return (
        "No se ha encontrado ffmpeg, que es necesario para convertir el "
        "audio a MP3. En Windows/macOS instala ffmpeg y reinicia la app. "
        "En Android, la conversión a MP3 necesita un ffmpeg incluido en la "
        "app; si esta versión no lo trae, la descarga se detiene aquí en "
        "lugar de fallar. Instala una versión completa o usa la app de "
        "escritorio."
    )


def default_output_dir() -> Path:
    """
    Carpeta de salida por defecto según la plataforma.

    - Android: carpeta pública Download/SegoviaTubeMP3 si existe la ruta
      típica de almacenamiento compartido; si no, la carpeta de descargas
      del usuario dentro de su home de la app.
    - Escritorio (Windows/macOS/Linux): ~/Downloads/SegoviaTubeMP3
      (con respaldo a ~/Music/SegoviaTubeMP3 y por último ~/SegoviaTubeMP3).
    """
    # Android expone estas variables / rutas en la mayoría de runtimes.
    android_storage = os.environ.get("ANDROID_STORAGE") or os.environ.get(
        "EXTERNAL_STORAGE"
    )
    shared_download = Path("/storage/emulated/0/Download")
    if android_storage or shared_download.is_dir():
        base = shared_download if shared_download.is_dir() else Path(android_storage) / "Download"  # type: ignore[arg-type]
        return base / "SegoviaTubeMP3"

    home = Path.home()
    downloads = home / "Downloads"
    if downloads.is_dir():
        return downloads / "SegoviaTubeMP3"
    music = home / "Music"
    if music.is_dir():
        return music / "SegoviaTubeMP3"
    return home / "SegoviaTubeMP3"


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
) -> dict:
    """
    Construye el diccionario de opciones de yt-dlp.

    - Extrae solo el mejor audio y lo convierte a MP3 con la calidad dada.
    - Incrusta miniatura y metadatos en el MP3 resultante.
    - Si download_playlist es False, descarga solo el vídeo indicado
      aunque la URL pertenezca a una lista (noplaylist=True).
    """
    out_dir = Path(output_dir).expanduser()
    bitrate = QUALITIES[normalize_quality(quality)]

    opts: dict = {
        "format": "bestaudio/best",
        "outtmpl": str(out_dir / "%(title)s.%(ext)s"),
        "noplaylist": not download_playlist,
        "quiet": True,
        "no_warnings": True,
        "writethumbnail": True,
        "postprocessors": [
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
        ],
    }
    if ffmpeg_location:
        opts["ffmpeg_location"] = ffmpeg_location
    if progress_hook is not None:
        opts["progress_hooks"] = [progress_hook]
    return opts


def make_progress_hook(
    on_progress: Optional[ProgressCallback],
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
            on_progress("processing", None, f"Convirtiendo a MP3: {filename}…")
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
) -> DownloadResult:
    """
    Descarga el audio de `url` como MP3 en `output_dir`.

    Lanza DownloadError con un mensaje comprensible si:
    - la URL no parece válida,
    - falta ffmpeg (caso típico en Android sin ffmpeg empaquetado),
    - yt-dlp no está instalado,
    - o yt-dlp no puede completar la descarga.
    """
    clean_url = (url or "").strip()
    if not is_probably_url(clean_url):
        raise DownloadError(
            "Pega una URL válida de YouTube (debe empezar por https://)."
        )

    if not is_ffmpeg_available(ffmpeg_location):
        raise DownloadError(ffmpeg_missing_message())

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
        # Reenvía el progreso y, al terminar cada pieza, anota el MP3 final.
        make_progress_hook(on_progress)(info)
        if info.get("status") == "finished":
            filename = info.get("filename")
            if filename:
                mp3_path = str(Path(filename).with_suffix(".mp3"))
                if mp3_path not in collected_files:
                    collected_files.append(mp3_path)

    opts = build_ydl_opts(
        output_dir=out_dir,
        quality=quality,
        download_playlist=download_playlist,
        progress_hook=_collect_hook,
        ffmpeg_location=ffmpeg_location,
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

    # Respaldo: si el hook no anotó archivos, busca MP3 recientes en la carpeta.
    if not collected_files and out_dir.is_dir():
        collected_files = [str(p) for p in sorted(out_dir.glob("*.mp3"))]

    if on_progress is not None:
        on_progress("finished", 100.0, "Descarga completada.")

    return DownloadResult(
        title=titles[0] if titles else "",
        files=collected_files,
        output_dir=str(out_dir),
        playlist_count=playlist_count,
    )
