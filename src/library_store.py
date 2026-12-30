"""
library_store.py — Datos del reproductor de la v3.0.0.

Playlists locales, marcadores por canción y estadísticas de
escucha («Tu Wrapped»), guardados en JSON dentro del mismo
directorio persistente de la v2.0.3 (FLET_APP_STORAGE_DATA en
Android, ~/.tubeaudio en PC), con escritura atómica (temporal
+ renombrar) para que un cierre brusco no corrompa nada.

Archivos:
- playlists.json: {"playlists": [{id, name, tracks: [rutas]}]}
- bookmarks.json: {ruta: [{t: segundos, note: str}]}
- stats.json: {"plays": [{path, title, artist, seconds, ts}]}

Los favoritos siguen viviendo en settings.json (load_favorites
y compañía de downloader): mismo directorio persistente.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Optional

import downloader

_MAX_PLAYS_KEPT = 5000


# ---------------------------------------------------------------------------
# Lectura/escritura JSON atómica en el directorio persistente
# ---------------------------------------------------------------------------

def _file(name: str) -> Path:
    return downloader.config_dir() / name


def _read_json(name: str, default):
    try:
        data = json.loads(_file(name).read_text(encoding="utf-8"))
        return data if isinstance(data, type(default)) else default
    except Exception:
        return default


def _write_json(name: str, data) -> bool:
    try:
        target = _file(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.parent / (target.name + ".tmp")
        tmp.write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(tmp, target)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Playlists locales
# ---------------------------------------------------------------------------

def list_playlists() -> list[dict]:
    data = _read_json("playlists.json", {"playlists": []})
    result = []
    for item in data.get("playlists", []):
        if not isinstance(item, dict):
            continue
        tracks = [
            t for t in item.get("tracks", []) if isinstance(t, str)
        ]
        result.append({
            "id": str(item.get("id") or ""),
            "name": str(item.get("name") or "Sin nombre"),
            "tracks": tracks,
        })
    return [p for p in result if p["id"]]


def _save_playlists(playlists: list[dict]) -> bool:
    return _write_json("playlists.json", {"playlists": playlists})


def _norm_playlist_name(name) -> str:
    return " ".join(str(name or "").strip().casefold().split())


def playlist_name_exists(name, exclude_id: str = None) -> bool:
    """¿Ya hay una playlist con ese nombre (sin distinguir
    mayúsculas ni espacios)?"""
    target = _norm_playlist_name(name)
    if not target:
        return False
    return any(
        p["id"] != exclude_id
        and _norm_playlist_name(p["name"]) == target
        for p in list_playlists()
    )


def unique_playlist_name(base: str) -> str:
    """Nombre libre a partir de uno dado: «X», «X 2», «X 3»…"""
    name = (base or "").strip() or "Nueva playlist"
    if not playlist_name_exists(name):
        return name
    counter = 2
    while playlist_name_exists(f"{name} {counter}"):
        counter += 1
    return f"{name} {counter}"


def create_playlist(name: str) -> dict:
    clean = (name or "").strip() or "Nueva playlist"
    if playlist_name_exists(clean):
        raise ValueError(
            f"Ya existe una playlist llamada «{clean}»."
        )
    playlists = list_playlists()
    playlist = {
        "id": uuid.uuid4().hex[:12],
        "name": clean,
        "tracks": [],
    }
    playlists.append(playlist)
    _save_playlists(playlists)
    return playlist


def rename_playlist(playlist_id: str, name: str) -> bool:
    clean = (name or "").strip()
    if clean and playlist_name_exists(clean, exclude_id=playlist_id):
        raise ValueError(
            f"Ya existe una playlist llamada «{clean}»."
        )
    playlists = list_playlists()
    for playlist in playlists:
        if playlist["id"] == playlist_id:
            playlist["name"] = clean or playlist["name"]
            return _save_playlists(playlists)
    return False


def delete_playlist(playlist_id: str) -> bool:
    playlists = list_playlists()
    kept = [p for p in playlists if p["id"] != playlist_id]
    if len(kept) == len(playlists):
        return False
    return _save_playlists(kept)


def _mutate_tracks(playlist_id: str, mutate) -> bool:
    playlists = list_playlists()
    for playlist in playlists:
        if playlist["id"] == playlist_id:
            mutate(playlist["tracks"])
            return _save_playlists(playlists)
    return False


def add_to_playlist(playlist_id: str, path: str) -> bool:
    def _add(tracks):
        if path not in tracks:
            tracks.append(path)

    return _mutate_tracks(playlist_id, _add)


def remove_from_playlist(playlist_id: str, path: str) -> bool:
    def _remove(tracks):
        while path in tracks:
            tracks.remove(path)

    return _mutate_tracks(playlist_id, _remove)


def move_in_playlist(
    playlist_id: str, from_index: int, to_index: int
) -> bool:
    def _move(tracks):
        if 0 <= from_index < len(tracks) \
                and 0 <= to_index < len(tracks):
            track = tracks.pop(from_index)
            tracks.insert(to_index, track)

    return _mutate_tracks(playlist_id, _move)


# ---------------------------------------------------------------------------
# Marcadores por canción (estilo SoundCloud privado)
# ---------------------------------------------------------------------------

def get_bookmarks(path: str) -> list[dict]:
    data = _read_json("bookmarks.json", {})
    marks = data.get(path, [])
    result = []
    for mark in marks if isinstance(marks, list) else []:
        if isinstance(mark, dict) and "t" in mark:
            result.append({
                "t": float(mark.get("t") or 0),
                "note": str(mark.get("note") or ""),
            })
    return sorted(result, key=lambda m: m["t"])


def add_bookmark(path: str, seconds: float, note: str) -> list[dict]:
    data = _read_json("bookmarks.json", {})
    marks = get_bookmarks(path)
    marks.append({
        "t": round(max(0.0, float(seconds)), 1),
        "note": (note or "").strip(),
    })
    marks.sort(key=lambda m: m["t"])
    data[path] = marks
    _write_json("bookmarks.json", data)
    return marks


def remove_bookmark(path: str, index: int) -> list[dict]:
    data = _read_json("bookmarks.json", {})
    marks = get_bookmarks(path)
    if 0 <= index < len(marks):
        marks.pop(index)
        data[path] = marks
        _write_json("bookmarks.json", data)
    return marks


# ---------------------------------------------------------------------------
# Estadísticas de escucha («Tu Wrapped en cualquier momento»)
# ---------------------------------------------------------------------------

def record_play(
    path: str, title: str, artist: str, seconds: float,
    when: Optional[float] = None,
) -> None:
    """Anota una reproducción (la vista solo llama cuando la
    canción sonó ≥30 s o se completó)."""
    data = _read_json("stats.json", {"plays": []})
    plays = data.get("plays", [])
    plays.append({
        "path": str(path),
        "title": str(title or ""),
        "artist": str(artist or ""),
        "seconds": round(float(seconds), 1),
        "ts": float(when if when is not None else time.time()),
    })
    if len(plays) > _MAX_PLAYS_KEPT:
        plays = plays[-_MAX_PLAYS_KEPT:]
    data["plays"] = plays
    _write_json("stats.json", data)


def load_plays() -> list[dict]:
    data = _read_json("stats.json", {"plays": []})
    return [
        p for p in data.get("plays", []) if isinstance(p, dict)
    ]


def play_counts() -> dict:
    counts: dict = {}
    for play in load_plays():
        counts[play["path"]] = counts.get(play["path"], 0) + 1
    return counts


def last_played_map() -> dict:
    last: dict = {}
    for play in load_plays():
        path = play["path"]
        if play.get("ts", 0) > last.get(path, 0):
            last[path] = play["ts"]
    return last


def wrapped(downloads_total: int = 0) -> dict:
    """El resumen: top canciones/artistas, minutos y totales."""
    plays = load_plays()
    song_counts: dict = {}
    song_labels: dict = {}
    artist_counts: dict = {}
    total_seconds = 0.0
    for play in plays:
        total_seconds += float(play.get("seconds") or 0)
        key = play.get("path") or play.get("title") or ""
        song_counts[key] = song_counts.get(key, 0) + 1
        song_labels[key] = (
            play.get("title") or "Sin título",
            play.get("artist") or "",
        )
        artist = (play.get("artist") or "").strip()
        if artist:
            artist_counts[artist] = artist_counts.get(artist, 0) + 1
    top_songs = [
        {
            "title": song_labels[key][0],
            "artist": song_labels[key][1],
            "count": count,
        }
        for key, count in sorted(
            song_counts.items(), key=lambda kv: -kv[1]
        )[:10]
    ]
    top_artists = [
        {"artist": artist, "count": count}
        for artist, count in sorted(
            artist_counts.items(), key=lambda kv: -kv[1]
        )[:5]
    ]
    return {
        "top_songs": top_songs,
        "top_artists": top_artists,
        "total_minutes": round(total_seconds / 60),
        "total_plays": len(plays),
        "total_downloads": int(downloads_total),
    }
