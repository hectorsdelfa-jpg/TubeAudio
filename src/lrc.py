"""
lrc.py — Letras sincronizadas en formato .lrc.

Parseo de marcas [mm:ss.xx], línea activa según la posición
de reproducción y carga del .lrc hermano de cada canción (o de
la letra incrustada USLT/©lyr si la hubiera). Solo biblioteca
estándar; cualquier fallo devuelve «sin letra», nunca un error.
"""

from __future__ import annotations

import bisect
import re
import struct
from pathlib import Path
from typing import Optional

_TIME_TAG = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_META_TAG = re.compile(r"\[([a-zA-Z#]+):(.*)\]")


def parse_lrc(text: str) -> list[tuple[int, str]]:
    """[(milisegundos, línea), ...] ordenado por tiempo.

    Acepta varias marcas por línea, fracciones de 1 a 3 dígitos
    y la etiqueta [offset:±ms] habitual. Las líneas de metadatos
    ([ti:], [ar:]…) se ignoran.
    """
    if not text:
        return []
    offset_ms = 0
    entries: list[tuple[int, str]] = []
    for raw_line in text.replace("\r\n", "\n").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        tags = _TIME_TAG.findall(line)
        if not tags:
            meta = _META_TAG.match(line)
            if meta and meta.group(1).lower() == "offset":
                try:
                    offset_ms = int(
                        float(meta.group(2).strip())
                    )
                except ValueError:
                    pass
            continue
        lyric = _TIME_TAG.sub("", line).strip()
        for minutes, seconds, fraction in tags:
            frac = (fraction or "0").ljust(3, "0")[:3]
            ms = (
                int(minutes) * 60000
                + int(seconds) * 1000
                + int(frac)
            )
            entries.append((ms, lyric))
    entries = [
        (max(0, ms + offset_ms), lyric) for ms, lyric in entries
    ]
    entries.sort(key=lambda item: item[0])
    return entries


def active_line_index(
    lines: list[tuple[int, str]], position_ms: int
) -> int:
    """Índice de la línea que suena en position_ms (-1 si aún
    no ha empezado ninguna)."""
    if not lines:
        return -1
    times = [ms for ms, _ in lines]
    return bisect.bisect_right(times, position_ms) - 1


def _embedded_lyrics_mp3(path: Path) -> Optional[str]:
    """Frame USLT de un MP3 (letra sin sincronizar, si está)."""
    try:
        from cover_art import _id3_frames

        data = path.read_bytes()
        for frame_id, payload in _id3_frames(data):
            if frame_id != "USLT" or len(payload) < 4:
                continue
            encoding = payload[0]
            rest = payload[4:]  # 3 de idioma + descriptor
            if encoding in (1, 2):
                idx = 0
                while idx + 1 < len(rest):
                    if rest[idx] == 0 and rest[idx + 1] == 0:
                        break
                    idx += 2
                raw = rest[idx + 2:]
                text = raw.decode("utf-16", "replace")
            else:
                desc_end = rest.find(b"\x00")
                if desc_end < 0:
                    continue
                raw = rest[desc_end + 1:]
                codec = "utf-8" if encoding == 3 else "latin-1"
                text = raw.decode(codec, "replace")
            if text.strip():
                return text
    except Exception:
        pass
    return None


def load_lyrics_for(audio_path) -> list[tuple[int, str]]:
    """Las líneas sincronizadas de una canción, o [].

    Orden de búsqueda: el .lrc con el mismo nombre junto a la
    canción; si no existe, la letra incrustada en las etiquetas
    (sin tiempos: se reparte como líneas sin sincronizar solo si
    trae marcas; si no, se devuelve [] y la vista ofrece buscar
    la letra en línea).
    """
    try:
        target = Path(audio_path)
        sibling = target.with_suffix(".lrc")
        if sibling.is_file():
            return parse_lrc(
                sibling.read_text(encoding="utf-8", errors="replace")
            )
        if target.suffix.lower() == ".mp3":
            embedded = _embedded_lyrics_mp3(target)
            if embedded and _TIME_TAG.search(embedded):
                return parse_lrc(embedded)
    except Exception:
        pass
    return []
