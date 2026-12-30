"""
main.py — Interfaz gráfica Flet de TubeAudio.

La MISMA interfaz sirve para Windows, macOS y móvil (Android):
Flet renderiza la misma app en las tres plataformas.

Toda la lógica de descarga vive en downloader.py; aquí solo hay UI.

Diseño defensivo (v1.2.0): la UI se construye dentro de main() con las
importaciones pesadas hechas DESPUÉS de pintar un primer texto, y todo
el arranque va envuelto en try/except: si algo falla al inicio, el error
se muestra COMO TEXTO en la pantalla en vez de dejar la app en negro o
sin ventana (que es lo que pasaba en Android y en el .exe de Windows).

v1.5.0 — Interfaz MUCHO más visual (la pidió Héctor porque a su tío le
costaba saber dónde pegar el enlace y qué tocar):
- Pasos en tarjetas grandes con número, icono y títulos enormes.
- Botón PEGAR que trae el enlace del portapapeles con un solo toque.
- Calidad como tres tarjetas tocables; por defecto, la MÁXIMA (320).
- La carpeta se elige con el selector de carpetas del sistema (botón,
  nada de escribir rutas) y la elección SE GUARDA entre arranques
  (antes volvía siempre a la de por defecto: el fallo que vio su tío).
- La carpeta por defecto ahora es la carpeta de Música del sistema.
"""

from __future__ import annotations

import json
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

import flet as ft

APP_NAME = "TubeAudio"
LEGAL_FOOTER = (
    "Usa esta app solo con contenido sobre el que tengas derechos: "
    "tus propios vídeos, Creative Commons o dominio público. "
    "Segovia Softworks."
)

GREEN = "#16a34a"
GREEN_DARK = "#15803d"
CARD_BG = "#1f2937"
CARD_BORDER = "#374151"
SELECTED_BG = "#14532d"


def _show_startup_error(page: ft.Page, exc: BaseException) -> None:
    """Muestra el error de arranque como texto visible (nunca pantalla negra)."""
    detail = "".join(
        traceback.format_exception(type(exc), exc, exc.__traceback__)
    )
    try:
        page.clean()
        page.add(
            ft.Text("TubeAudio no pudo arrancar.", size=18,
                    weight=ft.FontWeight.BOLD),
            ft.Text("Este es el error exacto (hazle una foto y mándasela "
                    "a Segovia Softworks):", size=13),
            ft.Text(detail, size=11, selectable=True),
        )
        page.update()
    except Exception:
        # Ni siquiera se pudo pintar el error: no hay nada más que hacer.
        pass


class _NullAudioPlayer:
    """Sustituto inofensivo del reproductor cuando el control de
    audio no está disponible: acepta las mismas llamadas sin hacer
    nada, para que la interfaz nunca se rompa por su culpa."""

    src = ""
    volume = 1.0
    on_state_changed = None
    on_position_changed = None
    on_duration_changed = None

    def play(self) -> None:
        pass

    def pause(self) -> None:
        pass

    def resume(self) -> None:
        pass

    def seek(self, _position_milliseconds: int) -> None:
        pass

    def release(self) -> None:
        pass


def _create_audio_player(src: str):
    """Crea el control de audio de flet-audio CON una fuente válida.

    Dos lecciones de Android, aprendidas a franjas rojas:
    - Sin el paquete flet-audio en las dependencias, el APK se
      compila sin la parte nativa y sale «Unknown control: audio»
      (v2.0.0).
    - La parte nativa (audioplayers) exige src o src_base64 desde
      el primer momento: un Audio con src="" en page.overlay pinta
      «Audio must have either "src" or "src_base64" specified»
      (v2.0.1). Por eso el control SOLO se crea cuando hay algo
      real que reproducir, nunca al arrancar la app.

    Si el paquete fallara, se devuelve el sustituto inofensivo:
    el reproductor queda desactivado pero la app funciona igual.

    autoplay=True (v2.0.3): la canción debe empezar a sonar en
    el mismo instante en que se pulsa ▶. Con autoplay=False, el
    play() lanzado justo después de añadir el control al overlay
    podía perderse en Android (la parte nativa aún no había
    registrado el control) y había que pulsar Play otra vez.
    """
    if not src:
        return _NullAudioPlayer()
    try:
        import flet_audio

        return flet_audio.Audio(src=src, autoplay=True, volume=1.0)
    except Exception:
        return _NullAudioPlayer()


def _build_ui(page: ft.Page) -> None:
    # Importación diferida a propósito: si downloader (o algo suyo) falla
    # al importar, el error se captura y se muestra en pantalla.
    from downloader import (
        ANDROID_QUALITIES,
        ANDROID_QUALITY_LIGHT,
        ANDROID_QUALITY_MAX,
        DEFAULT_ANDROID_QUALITY,
        DownloadError,
        ACCENT_COLORS,
        append_history,
        classify_media_url,
        classify_youtube_url,
        download,
        export_backup,
        find_duplicate_groups,
        format_duration,
        format_size,
        get_output_dir,
        get_stream_url,
        import_backup,
        is_android,
        is_android_internal_folder,
        is_supported_media_url,
        library_stats,
        load_accent_color,
        load_audio_format,
        load_auto_update,
        load_theme_mode,
        load_clean_remove_feat,
        load_cookies_path,
        load_favorites,
        load_fade_seconds,
        load_finish_action,
        load_mp3_bitrate,
        load_parallel_downloads,
        load_rate_limit_kbps,
        load_saved_queue,
        load_trim_silence,
        load_wifi_only,
        load_normalize_audio,
        load_organize_mode,
        load_quality_mode,
        load_recent_playlists,
        load_remove_non_music,
        load_skip_downloaded,
        open_output_folder,
        read_audio_tags,
        reorganize_folder,
        run_diagnostics,
        save_accent_color,
        save_audio_format,
        save_clean_remove_feat,
        save_favorites,
        save_theme_mode,
        scan_library,
        search_history,
        sync_library_to_usb,
        toggle_favorite,
        write_audio_tags,
        write_m3u8,
        save_auto_update,
        save_cookies_path,
        convert_audio_file,
        parse_timecode,
        save_fade_seconds,
        save_finish_action,
        save_mp3_bitrate,
        save_parallel_downloads,
        save_queue,
        save_rate_limit_kbps,
        save_trim_silence,
        save_wifi_only,
        save_normalize_audio,
        save_organize_mode,
        save_output_dir,
        save_quality_mode,
        save_recent_playlist,
        save_remove_non_music,
        save_skip_downloaded,
        search_videos,
        search_collections,
        get_playlist_title,
        parse_playlist_link,
        sanitize_filename,
        fetch_collection_tracks,
        current_mode_label,
        load_history,
    )
    # Módulos del reproductor completo (v3.0.0): carátulas y
    # color, letras sincronizadas y datos persistentes del
    # reproductor (playlists, marcadores, estadísticas).
    import cover_art
    import library_store
    import lrc as lrc_lib

    from updater import (
        VERSION,
        UpdateError,
        can_self_update,
        check_for_update,
        cleanup_update_cache,
        download_and_apply_update,
    )

    # Tema visual (Bloque 6): paleta según el ajuste guardado.
    # Se aplica al construir la interfaz; cambiarlo pide reabrir
    # la app (aviso en Opciones).
    global GREEN, GREEN_DARK, CARD_BG, CARD_BORDER, SELECTED_BG
    _theme_mode = load_theme_mode()
    _accent_hex = ACCENT_COLORS[load_accent_color()]
    GREEN = _accent_hex
    GREEN_DARK = _accent_hex
    if _theme_mode == "light":
        CARD_BG = "#ffffff"
        CARD_BORDER = "#d1d5db"
        SELECTED_BG = "#e5e7eb"
    elif _theme_mode == "amoled":
        CARD_BG = "#000000"
        CARD_BORDER = "#262626"
        SELECTED_BG = "#1f1f1f"
    else:
        CARD_BG = "#1f2937"
        CARD_BORDER = "#374151"
        _rgb = tuple(
            int(_accent_hex[i:i + 2], 16) for i in (1, 3, 5)
        )
        SELECTED_BG = "#%02x%02x%02x" % tuple(
            int(channel * 0.35) for channel in _rgb
        )

    page.title = APP_NAME
    page.theme_mode = (
        ft.ThemeMode.LIGHT
        if _theme_mode == "light"
        else ft.ThemeMode.DARK
    )
    if _theme_mode == "light":
        page.bgcolor = "#f3f4f6"
    elif _theme_mode == "amoled":
        page.bgcolor = "#000000"
    page.padding = 16
    page.scroll = ft.ScrollMode.AUTO

    # Estado de la pantalla: calidad (por defecto la máxima) y carpeta
    # (la guardada por el usuario la última vez, o la de Música).
    state = {
        "audio_format": load_audio_format(),
        "quality_mode": load_quality_mode(),
        "android_quality": DEFAULT_ANDROID_QUALITY,
        "folder": get_output_dir(),
        "last_failures": [],
    }

    # En Android la interfaz es un HUD táctil propio: controles más
    # grandes, sin pestañas y con calidades de audio original en vez
    # de los MP3 de escritorio (que necesitan ffmpeg).
    android_ui = is_android()
    download_label = "DESCARGAR MÚSICA" if android_ui else "DESCARGAR MP3"

    # ------------------------------------------------------------------
    # Controles principales
    # ------------------------------------------------------------------
    url_field = ft.TextField(
        hint_text="Toca aquí y pega el enlace de YouTube o YouTube Music",
        prefix_icon=ft.Icons.LINK,
        text_size=17,
        expand=True,
    )

    # Recorte manual de pista (Bloque 2, solo PC/Mac): descargar
    # solo un fragmento, de mm:ss a mm:ss. Vacío = canción entera.
    trim_start_field = ft.TextField(
        label="Recorte: desde (mm:ss)", hint_text="01:30", width=170
    )
    trim_end_field = ft.TextField(
        label="hasta (mm:ss)", hint_text="03:00", width=170
    )

    folder_path_text = ft.Text(
        str(state["folder"]), size=13, selectable=True,
    )

    progress_bar = ft.ProgressBar(value=0, visible=False, height=10)
    status_text = ft.Text(
        "Listo: pega un enlace arriba y pulsa el botón verde de abajo.",
        size=16,
    )
    log_list = ft.ListView(expand=True, spacing=4, auto_scroll=True, height=160)

    # Registro con memoria y filtro (Bloque 6): se guarda el
    # texto de cada línea para poder filtrarlo, copiarlo o
    # guardarlo a un archivo cuando algo falla.
    log_lines: list[str] = []
    log_filter_state = {"mode": "all"}

    def _log_line_visible(message: str) -> bool:
        mode = log_filter_state["mode"]
        if mode == "errors":
            return (
                "✗" in message or "Error" in message
                or "❌" in message
            )
        if mode == "warnings":
            return "⚠️" in message or "⚠" in message
        return True

    def log(message: str) -> None:
        log_lines.append(message)
        if len(log_lines) > 1000:
            del log_lines[:200]
        if _log_line_visible(message):
            log_list.controls.append(ft.Text(message, size=12))
            if len(log_list.controls) > 300:
                del log_list.controls[:50]
        page.update()

    def refresh_log_view() -> None:
        log_list.controls = [
            ft.Text(message, size=12)
            for message in log_lines[-300:]
            if _log_line_visible(message)
        ]
        page.update()

    log_filter_dropdown = ft.Dropdown(
        label="Ver",
        value="all",
        width=170,
        options=[
            ft.dropdown.Option("all", "Todo el registro"),
            ft.dropdown.Option("errors", "Solo errores"),
            ft.dropdown.Option("warnings", "Solo avisos"),
        ],
        on_change=lambda e: (
            log_filter_state.update(
                mode=e.control.value or "all"
            ),
            refresh_log_view(),
        ),
    )

    def _copy_log(_event=None) -> None:
        try:
            page.set_clipboard("\n".join(log_lines))
            status_text.value = "📋 Registro copiado al portapapeles."
        except Exception:
            status_text.value = "⚠️ No se pudo copiar el registro."
        page.update()

    def _save_log(_event=None) -> None:
        try:
            target = Path(state["folder"]) / "tubeaudio-log.txt"
            target.write_text(
                "\n".join(log_lines), encoding="utf-8"
            )
            status_text.value = f"💾 Registro guardado: {target.name}"
        except Exception as exc:
            status_text.value = f"⚠️ No se pudo guardar: {exc}"
        page.update()

    log_toolbar = ft.Row(
        [
            log_filter_dropdown,
            ft.TextButton(
                "Copiar registro", icon=ft.Icons.CONTENT_COPY,
                on_click=_copy_log,
            ),
            ft.TextButton(
                "Guardar .txt", icon=ft.Icons.SAVE,
                on_click=_save_log,
            ),
        ],
        wrap=True,
    )

    def on_progress(state_: str, percent, text: str) -> None:
        # Este callback llega desde el hilo de descarga: solo actualiza la UI.
        if percent is not None:
            progress_bar.value = percent / 100.0
        else:
            progress_bar.value = None  # modo indeterminado (convirtiendo…)
        status_text.value = text
        log(text)
        page.update()

    # ------------------------------------------------------------------
    # Pegar el enlace desde el portapapeles (un solo toque)
    # ------------------------------------------------------------------
    def run_paste(_event) -> None:
        try:
            text = page.get_clipboard()
        except Exception:
            text = None
        if text and text.strip():
            url_field.value = text.strip()
            status_text.value = (
                f"✅ Enlace pegado. Ahora pulsa el botón verde "
                f"«{download_label}»."
            )
        else:
            status_text.value = (
                "No hay ningún enlace copiado. Ve a YouTube o a "
                "YouTube Music, dale a Compartir → Copiar enlace, "
                "vuelve aquí y pulsa PEGAR."
            )
        page.update()

    paste_button = ft.ElevatedButton(
        content=ft.Row(
            [
                ft.Icon(ft.Icons.CONTENT_PASTE, size=22),
                ft.Text("PEGAR EL ENLACE", size=16,
                        weight=ft.FontWeight.BOLD),
            ],
            tight=True,
        ),
        height=62 if android_ui else 50,
        on_click=run_paste,
    )

    # Detector de portapapeles (Bloque 5): si al abrir o volver
    # a la app hay un enlace copiado, se ofrece usarlo con un toque.
    clipboard_state: dict = {"url": "", "seen": ""}
    clipboard_text = ft.Text("", size=12)
    clipboard_banner = ft.Container(
        content=ft.Row(
            [
                ft.Icon(ft.Icons.CONTENT_PASTE_GO, color=GREEN),
                clipboard_text,
                ft.TextButton("Usarlo"),
                ft.IconButton(ft.Icons.CLOSE, icon_size=16),
            ],
            spacing=4,
        ),
        bgcolor=CARD_BG,
        border=ft.border.all(1, GREEN),
        border_radius=12,
        padding=8,
        visible=False,
    )

    def _check_clipboard() -> None:
        try:
            value = (page.get_clipboard() or "").strip()
        except Exception:
            return
        if not value or value == clipboard_state["seen"]:
            return
        if not value.startswith(("http://", "https://")):
            return
        if not is_supported_media_url(value):
            return
        if value == (url_field.value or "").strip():
            return
        clipboard_state["seen"] = value
        clipboard_state["url"] = value
        shown = value if len(value) <= 57 else value[:57] + "…"
        clipboard_text.value = f"Enlace copiado detectado: {shown}"
        clipboard_banner.visible = True
        page.update()

    def _use_clipboard(_event=None) -> None:
        url_field.value = clipboard_state["url"]
        clipboard_banner.visible = False
        page.update()

    clipboard_banner.content.controls[2].on_click = _use_clipboard
    clipboard_banner.content.controls[3].on_click = (
        lambda _e: setattr(clipboard_banner, "visible", False)
        or page.update()
    )

    # ------------------------------------------------------------------
    # Formato y calidad en escritorio: dos desplegables que se
    # guardan en settings.json al cambiarlos.
    # ------------------------------------------------------------------
    def on_format_change(_event) -> None:
        state["audio_format"] = format_dropdown.value or "mp3"
        save_audio_format(state["audio_format"])
        refresh_format_rows()
        page.update()

    def on_quality_mode_change(_event) -> None:
        state["quality_mode"] = quality_mode_dropdown.value or "max"
        save_quality_mode(state["quality_mode"])
        page.update()

    def on_bitrate_change(_event) -> None:
        save_mp3_bitrate(bitrate_dropdown.value or "320")
        refresh_format_rows()
        page.update()

    mode_chip_holder: dict = {"text": None}

    def refresh_format_rows() -> None:
        fmt = state["audio_format"]
        bitrate_dropdown.visible = fmt == "mp3"
        quality_mode_dropdown.visible = fmt in ("m4a", "opus")
        if mode_chip_holder["text"] is not None:
            try:
                mode_chip_holder["text"].value = (
                    current_mode_label()
                )
            except Exception:
                pass

    format_dropdown = ft.Dropdown(
        label="Formato",
        value=state["audio_format"],
        expand=True,
        options=[
            ft.dropdown.Option("mp3", "MP3 (compatible con coches y todo)"),
            ft.dropdown.Option("m4a", "M4A (audio original)"),
            ft.dropdown.Option("opus", "Opus (máxima eficiencia)"),
            ft.dropdown.Option("flac", "FLAC (sin pérdida)"),
            ft.dropdown.Option("wav", "WAV (sin pérdida)"),
        ],
        on_change=on_format_change,
    )
    bitrate_dropdown = ft.Dropdown(
        label="Bitrate MP3",
        value=load_mp3_bitrate(),
        expand=True,
        options=[
            ft.dropdown.Option("128", "128 kbps"),
            ft.dropdown.Option("192", "192 kbps"),
            ft.dropdown.Option("256", "256 kbps"),
            ft.dropdown.Option("320", "320 kbps"),
        ],
        on_change=on_bitrate_change,
    )
    quality_mode_dropdown = ft.Dropdown(
        label="Calidad",
        value=state["quality_mode"],
        expand=True,
        options=[
            ft.dropdown.Option("max", "Máxima calidad"),
            ft.dropdown.Option("save", "Ahorro de espacio"),
        ],
        on_change=on_quality_mode_change,
    )
    # Etiqueta del modo activo (v3.0.1): de fábrica la app sale
    # en «Coche (MP3)», y aquí se ve de un vistazo.
    mode_chip_text = ft.Text(
        current_mode_label(), size=13,
        weight=ft.FontWeight.BOLD,
    )
    mode_chip_holder["text"] = mode_chip_text
    mode_chip = ft.Container(
        content=ft.Row(
            [ft.Icon(ft.Icons.DIRECTIONS_CAR, size=18),
             mode_chip_text],
            spacing=6, tight=True,
        ),
        bgcolor=CARD_BG, border=ft.border.all(1, GREEN),
        border_radius=20, padding=ft.padding.symmetric(6, 12),
    )
    refresh_format_rows()

    # ------------------------------------------------------------------
    # Calidad en Android: audio original de YouTube (máxima o ligera).
    # Sin ffmpeg no hay MP3: se guarda el M4A/Opus tal cual llega.
    # ------------------------------------------------------------------
    android_quality_info = {
        ANDROID_QUALITY_MAX: ("MÁXIMA CALIDAD",
                              "El mejor audio que da YouTube"),
        ANDROID_QUALITY_LIGHT: ("LIGERA", "Ocupa menos espacio"),
    }
    android_quality_cards: dict[str, ft.Container] = {}

    def refresh_android_quality_cards() -> None:
        for q, card in android_quality_cards.items():
            selected = q == state["android_quality"]
            card.bgcolor = SELECTED_BG if selected else CARD_BG
            card.border = ft.border.all(3 if selected else 1,
                                        GREEN if selected else CARD_BORDER)

    def pick_android_quality(q: str) -> None:
        state["android_quality"] = q
        refresh_android_quality_cards()
        page.update()

    def make_android_quality_card(q: str) -> ft.Container:
        title, sub = android_quality_info[q]
        card = ft.Container(
            content=ft.Column(
                [
                    ft.Text(title, size=17, weight=ft.FontWeight.BOLD),
                    ft.Text(sub, size=13),
                ],
                spacing=2,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=16,
            border_radius=12,
            expand=True,
            on_click=lambda _e, qq=q: pick_android_quality(qq),
        )
        android_quality_cards[q] = card
        return card

    android_quality_row = ft.Row(
        [make_android_quality_card(q) for q in ANDROID_QUALITIES],
        spacing=8,
    )
    refresh_android_quality_cards()

    # ------------------------------------------------------------------
    # Carpeta: selector del sistema (botón) y elección persistente
    # ------------------------------------------------------------------
    def on_folder_picked(event: ft.FilePickerResultEvent) -> None:
        if event.path:
            state["folder"] = Path(event.path)
            save_output_dir(state["folder"])
            folder_path_text.value = str(state["folder"])
            status_text.value = (
                "✅ Carpeta guardada: a partir de ahora la música irá "
                "ahí, también cuando vuelvas a abrir la app."
            )
            page.update()

    folder_picker = ft.FilePicker(on_result=on_folder_picked)
    page.overlay.append(folder_picker)

    def run_pick_folder(_event) -> None:
        try:
            folder_picker.get_directory_path(
                dialog_title="Elige dónde guardar la música",
            )
        except Exception:
            status_text.value = (
                "No se pudo abrir el selector de carpetas en este "
                "aparato; se sigue usando la carpeta de ahora."
            )
            page.update()

    pick_folder_button = ft.ElevatedButton(
        content=ft.Row(
            [ft.Icon(ft.Icons.FOLDER_OPEN, size=20),
             ft.Text("Cambiar carpeta", size=15)],
            tight=True,
        ),
        height=46,
        on_click=run_pick_folder,
    )

    def run_open_folder(_event) -> None:
        target = Path(state["folder"])
        if open_output_folder(target):
            status_text.value = f"Carpeta abierta: {target}"
        else:
            # En el móvil no se puede abrir el explorador desde la app:
            # se enseña la ruta, que es lo que la persona necesita.
            status_text.value = f"Tus canciones se guardan en: {target}"
        page.update()

    open_folder_button = ft.ElevatedButton(
        content=ft.Row(
            [ft.Icon(ft.Icons.FOLDER, size=20),
             ft.Text("Abrir carpeta", size=15)],
            tight=True,
        ),
        height=46,
        on_click=run_open_folder,
    )

    # ------------------------------------------------------------------
    # Descargar
    # ------------------------------------------------------------------
    download_button = ft.ElevatedButton(
        content=ft.Row(
            [
                ft.Icon(ft.Icons.DOWNLOAD, size=26),
                ft.Text(download_label, size=20,
                        weight=ft.FontWeight.BOLD),
            ],
            tight=True,
            alignment=ft.MainAxisAlignment.CENTER,
        ),
        height=76 if android_ui else 64,
        expand=True,
        style=ft.ButtonStyle(
            bgcolor=GREEN,
            color="#ffffff",
            shape=ft.RoundedRectangleBorder(radius=14),
        ),
    )

    # Botón de reintento de fallidas (v2.0): aparece solo cuando una
    # playlist termina con canciones fallidas anotadas.
    retry_failed_button = ft.ElevatedButton(
        "Reintentar solo fallidas",
        icon=ft.Icons.REPLAY,
        visible=False,
        style=ft.ButtonStyle(
            bgcolor=ft.Colors.ORANGE_700, color="#ffffff"
        ),
    )

    # El interruptor de «Descargar al USB» vive en la pestaña de USB
    # (solo Windows); se declara aquí a None y allí se sustituye.
    usb_sync_switch = None

    # ------------------------------------------------------------------
    # Cola de descargas (v2.0, Bloque 1): todo pasa por la cola. Cada
    # elemento es una canción o una playlist; el motor la procesa con
    # 1-3 hilos según el ajuste. Se puede pausar, reordenar y cancelar
    # por elemento, y lo pendiente se guarda para la próxima sesión.
    # ------------------------------------------------------------------
    queue_items: list[dict] = []
    queue_lock = threading.Lock()
    queue_gate: dict = {"mode": "open", "at": None}
    queue_workers = {"alive": 0}
    queue_session = {"worked": False, "wifi_warned": False}
    _queue_seq = {"next": 1}

    def _persist_queue() -> None:
        save_queue([
            {
                "url": it["url"],
                "playlist": it["playlist"],
                "usb": it["usb"],
                "subfolder": it.get("subfolder"),
                "range": (
                    list(it["range"]) if it.get("range") else None
                ),
            }
            for it in queue_items
            if it["status"] == "pending"
        ])

    def _queue_busy_count() -> int:
        return sum(
            1 for it in queue_items
            if it["status"] in ("pending", "downloading")
        )

    def _play_done_sound() -> None:
        try:
            if sys.platform == "win32":
                import winsound

                winsound.MessageBeep()
            elif sys.platform == "darwin":
                import subprocess

                for sound in (
                    "/System/Library/Sounds/Glass.aiff",
                    "/System/Library/Sounds/Ping.aiff",
                ):
                    if Path(sound).is_file():
                        subprocess.Popen(["afplay", sound])
                        break
        except Exception:
            pass

    def _on_queue_drained() -> None:
        progress_bar.visible = False
        if _queue_busy_count() > 0 or not queue_session["worked"]:
            page.update()
            return
        queue_session["worked"] = False
        done = sum(1 for it in queue_items if it["status"] == "done")
        bad = sum(
            1 for it in queue_items
            if it["status"] in ("error", "cancelled")
        )
        if bad:
            status_text.value = (
                f"Cola terminada: {done} hechas, {bad} con problemas."
            )
        else:
            status_text.value = "✅ ¡Cola terminada! Todo descargado."
        log(status_text.value)
        if not android_ui:
            action = load_finish_action()
            if action == "sound":
                _play_done_sound()
            elif action == "folder":
                open_output_folder(state["folder"])
        # Playlists locales de álbum pedidas desde el buscador
        # de Álbumes/Playlists (v3.0.1): se crean con lo que
        # haya quedado en la carpeta del álbum.
        pending_albums = queue_session.pop("album_playlists", [])
        for pending in pending_albums:
            try:
                album_dir = Path(state["folder"])
                if pending.get("subfolder"):
                    album_dir = album_dir / pending["subfolder"]
                paths = [
                    e["path"] for e in scan_library(album_dir)
                ]
                if not paths:
                    continue
                real_name = library_store.unique_playlist_name(
                    pending["name"]
                )
                created = library_store.create_playlist(real_name)
                for path in paths:
                    library_store.add_to_playlist(created["id"], path)
                log(f"📋 Lista «{real_name}» creada en el "
                    f"Reproductor con {len(paths)} canciones.")
                _refresh_playlists_view()
            except Exception:
                pass
        # La biblioteca y el historial se ponen al día solos, y
        # la lista .m3u8 de la carpeta se regenera (Bloque 3).
        refresh_library()
        refresh_history()

        def _auto_m3u8() -> None:
            try:
                write_m3u8(state["folder"])
            except Exception:
                pass

        threading.Thread(target=_auto_m3u8, daemon=True).start()
        page.update()

    def _process_queue_item(item: dict) -> None:
        queue_session["worked"] = True
        progress_bar.visible = True
        label = item["title"]
        log(f"⬇️ Descargando: {label}")
        refresh_queue_ui()
        try:
            out_dir = Path(state["folder"])
            if item.get("subfolder"):
                out_dir = out_dir / item["subfolder"]
                out_dir.mkdir(parents=True, exist_ok=True)
            result = download(
                url=item["url"],
                output_dir=out_dir,
                download_playlist=item["playlist"],
                on_progress=on_progress,
                android_quality=(
                    state["android_quality"] if android_ui else None
                ),
                audio_format=(
                    None if android_ui else state["audio_format"]
                ),
                quality_mode=(
                    None if android_ui else state["quality_mode"]
                ),
                usb_drive=item["usb"],
                cancel_event=item["cancel_event"],
                download_range=item.get("range"),
                title_hint=item.get("title"),
            )
        except DownloadError as exc:
            if item["cancel_event"].is_set():
                item["status"] = "cancelled"
                log(f"🚫 Cancelada: {label}")
            else:
                item["status"] = "error"
                item["error"] = str(exc)
                log(f"Error: {exc}")
                try:
                    append_history([{
                        "date": time.strftime("%Y-%m-%d %H:%M"),
                        "title": item["title"],
                        "url": item["url"],
                        "format": "",
                        "status": "error",
                        "error": str(exc),
                    }])
                except Exception:
                    pass
            refresh_queue_ui()
            return
        except Exception as exc:  # red de seguridad de la UI
            item["status"] = "error"
            item["error"] = str(exc)
            log(f"Error inesperado: {exc}")
            refresh_queue_ui()
            return
        item["status"] = "done"
        if result.title:
            item["title"] = result.title
        if not result.converted_to_mp3:
            note = (
                result.format_note
                or "Sin ffmpeg en el móvil: guardado en "
                   "formato original."
            )
            log(note)
        log(f"Guardado en: {result.output_dir}")
        for file_path in result.files:
            log(f"• {Path(file_path).name}")
        if not result.files:
            log("No se anotó ningún archivo; revisa la carpeta "
                "de salida.")
        failures = getattr(result, "failures", None) or []
        if failures:
            state["last_failures"] = failures
            log(f"⚠️ {len(failures)} canción(es) fallaron:")
            for failure in failures:
                log(f"✗ {failure.get('title')}: "
                    f"{failure.get('error')}")
            log("Pulsa «Reintentar solo fallidas» para probar "
                "otra vez solo esas.")
            retry_failed_button.visible = True
        if item["playlist"] and result.playlist_count:
            save_recent_playlist(result.title, item["url"])
            refresh_recents()
        refresh_queue_ui()

    def _queue_worker() -> None:
        with queue_lock:
            queue_workers["alive"] += 1
        try:
            while queue_gate["mode"] == "open":
                with queue_lock:
                    item = None
                    for candidate in queue_items:
                        if candidate["status"] == "pending":
                            candidate["status"] = "downloading"
                            item = candidate
                            break
                if item is None:
                    return
                _process_queue_item(item)
                _persist_queue()
        finally:
            with queue_lock:
                queue_workers["alive"] -= 1
                drained = queue_workers["alive"] == 0
            if drained:
                _on_queue_drained()
            refresh_queue_ui()

    def ensure_queue_engine() -> None:
        if queue_gate["mode"] != "open":
            refresh_queue_ui()
            return
        if (
            android_ui
            and load_wifi_only()
            and not queue_session["wifi_warned"]
            and _queue_busy_count() > 0
        ):
            queue_session["wifi_warned"] = True
            log("⚠️ «Solo Wi-Fi» está activado, pero esta versión "
                "de Flet no permite saber si estás en Wi-Fi o con "
                "datos móviles: revisa tu conexión antes de seguir.")
        with queue_lock:
            alive = queue_workers["alive"]
        has_usb = any(
            it["usb"] for it in queue_items
            if it["status"] in ("pending", "downloading")
        )
        wanted = 1 if has_usb else load_parallel_downloads()
        for _ in range(max(0, wanted - alive)):
            threading.Thread(target=_queue_worker, daemon=True).start()
        refresh_queue_ui()

    def enqueue_download(url: str, download_playlist: bool,
                         usb_drive=None, title=None,
                         download_range=None, subfolder=None) -> None:
        item = {
            "id": _queue_seq["next"],
            "url": url,
            "playlist": bool(download_playlist),
            "usb": usb_drive,
            "subfolder": subfolder,
            "title": title or url,
            "status": "pending",
            "error": "",
            "cancel_event": threading.Event(),
            "range": download_range,
        }
        _queue_seq["next"] += 1
        with queue_lock:
            queue_items.append(item)
        _persist_queue()
        log(f"➕ Añadido a la cola: {item['title']}")
        ensure_queue_engine()
        refresh_queue_ui()

    def start_download(download_playlist: bool, url_override=None) -> None:
        raw = (
            url_override
            if url_override is not None
            else (url_field.value or "")
        ).strip()
        if not raw:
            status_text.value = (
                "Primero pega un enlace o busca una canción arriba."
            )
            page.update()
            return
        if android_ui:
            # Por si el permiso de acceso llegó con la app abierta.
            refresh_android_folder()

        # Destino USB en modo coche, si está activado en su pestaña.
        usb_letter = None
        if (
            usb_sync_switch is not None
            and usb_sync_switch.value
            and usb_dropdown.value
        ):
            usb_letter = usb_dropdown.value
            connected = (
                {d["letter"] for d in list_removable_drives()}
                if list_removable_drives
                else set()
            )
            if usb_letter not in connected:
                status_text.value = (
                    "⚠️ Ese USB ya no está conectado. Elige otro en "
                    "la pestaña «Formatear USB»."
                )
                page.update()
                return
            log(
                f"Destino: USB ({usb_letter}:) en modo coche "
                "(MP3 192, nombres limpios)."
            )

        # Recorte manual (solo PC/Mac): si los campos están
        # rellenos, se valida y viaja con el elemento de la cola.
        download_range = None
        if not android_ui:
            start_text = (trim_start_field.value or "").strip()
            end_text = (trim_end_field.value or "").strip()
            if start_text or end_text:
                start_s = (
                    parse_timecode(start_text) if start_text else 0.0
                )
                end_s = parse_timecode(end_text) if end_text else None
                if start_s is None or end_s is None \
                        or end_s <= start_s:
                    status_text.value = (
                        "⚠️ Recorte no válido: escribe inicio y "
                        "fin como mm:ss, con el fin mayor que "
                        "el inicio."
                    )
                    page.update()
                    return
                download_range = (start_s, end_s)
                log(f"✂️ Recorte activo: de {start_text or '0:00'} "
                    f"a {end_text}.")

        lines = [
            line.strip() for line in raw.splitlines() if line.strip()
        ]
        if len(lines) > 1:
            # Varios enlaces de golpe (uno por línea): se encola
            # cada uno; una línea que sea playlist entra como
            # playlist y las demás como canciones sueltas.
            for line in lines:
                line_kind = classify_media_url(line)
                enqueue_download(
                    line,
                    line_kind in ("youtube_playlist", "external"),
                    usb_drive=usb_letter,
                    download_range=download_range,
                )
        else:
            enqueue_download(
                lines[0], download_playlist, usb_drive=usb_letter,
                download_range=download_range,
            )

    def run_retry_failed(_event=None) -> None:
        pending = list(state.get("last_failures") or [])
        state["last_failures"] = []
        retry_failed_button.visible = False
        for failure in pending:
            if failure.get("url"):
                enqueue_download(
                    failure["url"], False, title=failure.get("title")
                )
        page.update()

    retry_failed_button.on_click = run_retry_failed

    # Flujo de enlace de playlist en 3 pasos (v3.0.6).
    # Paso 1: si el enlace trae vídeo y lista, preguntar qué
    # bajar. Paso 2: diálogo con el nombre de la playlist
    # (sugerido: su título real de YouTube). Paso 3: extraer
    # las pistas reales y encolarlas apuntando a la carpeta
    # de la playlist, que además queda como playlist local
    # del Reproductor al terminar la cola (nunca vacía: se
    # crea con los archivos que hayan bajado).
    playlist_link_state = {"playlist_url": "", "video_url": ""}

    def _only_this_song(_event=None) -> None:
        page.close(playlist_choice_dialog)
        video_url = playlist_link_state.get("video_url") or ""
        if video_url:
            enqueue_download(video_url, False)
        page.update()

    def _playlist_full_chosen(_event=None) -> None:
        page.close(playlist_choice_dialog)
        _open_playlist_name_dialog(
            playlist_link_state.get("playlist_url") or ""
        )

    playlist_choice_dialog = ft.AlertDialog(
        title=ft.Text("Este enlace pertenece a una playlist"),
        content=ft.Text("¿Qué quieres descargar?"),
        actions=[
            ft.TextButton(
                "Solo esta canción", on_click=_only_this_song
            ),
            ft.ElevatedButton(
                "Playlist completa",
                on_click=_playlist_full_chosen,
            ),
        ],
    )

    playlist_link_name_field = ft.TextField(
        label="Nombre de la playlist", expand=True
    )
    playlist_name_dialog = ft.AlertDialog(
        title=ft.Text("Descargar la playlist entera"),
        content=ft.Column(
            [
                ft.Text(
                    "Las canciones se guardarán en una carpeta "
                    "con este nombre, dentro de tu carpeta de "
                    "música, y la lista quedará también en el "
                    "Reproductor."
                ),
                playlist_link_name_field,
            ],
            tight=True,
        ),
        actions=[
            ft.TextButton(
                "Cancelar",
                on_click=lambda _e: page.close(
                    playlist_name_dialog
                ),
            ),
            ft.ElevatedButton(
                "Descargar playlist",
                on_click=lambda _e: _confirm_playlist_link(),
            ),
        ],
    )

    def _open_playlist_name_dialog(playlist_url: str) -> None:
        playlist_link_state["playlist_url"] = playlist_url

        def worker() -> None:
            title = ""
            try:
                title, _channel = get_playlist_title(playlist_url)
            except Exception:
                title = ""
            playlist_link_name_field.value = (
                title or "Playlist de YouTube"
            )
            page.open(playlist_name_dialog)
            page.update()

        threading.Thread(target=worker, daemon=True).start()

    def _confirm_playlist_link() -> None:
        name = (playlist_link_name_field.value or "").strip()
        page.close(playlist_name_dialog)
        playlist_url = playlist_link_state.get("playlist_url") or ""
        if not playlist_url:
            return
        if not name:
            name = "Playlist de YouTube"

        def worker() -> None:
            try:
                tracks = fetch_collection_tracks(playlist_url)
            except Exception as exc:
                log(f"⚠️ No pude leer esa playlist: {exc}")
                return
            if not tracks:
                log("⚠️ Esa playlist no tiene canciones "
                    "disponibles.")
                return
            subfolder = sanitize_filename(name) or "Playlist"
            for track in tracks:
                enqueue_download(
                    track["url"], False, title=track["title"],
                    subfolder=subfolder,
                )
            queue_session.setdefault("album_playlists", []).append({
                "name": name,
                "subfolder": subfolder,
            })
            log(f"💿 {len(tracks)} canciones de «{name}» "
                "añadidas a la cola.")

        threading.Thread(target=worker, daemon=True).start()

    def run_download(_event=None) -> None:
        url = (url_field.value or "").strip()
        if not url:
            status_text.value = (
                "Primero pega un enlace o busca una canción arriba."
            )
            page.update()
            return
        kind = classify_media_url(url)
        if kind == "youtube_playlist":
            # Enlace puro de playlist: directo al paso 2
            # (nombre y descarga a su carpeta).
            _open_playlist_name_dialog(
                parse_playlist_link(url) or url
            )
        elif kind == "youtube_song_with_list":
            # Paso 1: ¿solo esta canción o la playlist?
            from urllib.parse import parse_qs, urlparse

            video_id = (
                parse_qs(urlparse(url).query).get("v") or [""]
            )[0]
            playlist_link_state["video_url"] = (
                f"https://www.youtube.com/watch?v={video_id}"
                if video_id else ""
            )
            playlist_link_state["playlist_url"] = (
                parse_playlist_link(url) or url
            )
            page.open(playlist_choice_dialog)
        elif kind == "external":
            # SoundCloud, Bandcamp y demás sitios de yt-dlp:
            # que resuelva él si es pista o colección.
            start_download(True)
        else:
            start_download(False)

    download_button.on_click = run_download

    # ------------------------------------------------------------------
    # Búsqueda integrada: resultados con miniatura y botón Descargar
    # ------------------------------------------------------------------
    search_field = ft.TextField(
        hint_text="Escribe una canción o un artista…",
        prefix_icon=ft.Icons.SEARCH,
        expand=True,
        on_submit=lambda _e: run_search(),
    )
    search_button = ft.ElevatedButton(
        "Buscar", icon=ft.Icons.SEARCH, height=50,
        on_click=lambda _e: run_search(),
    )
    # Filtro de duración del buscador (Bloque 5): fuera mixes
    # de dos horas cuando buscas una canción.
    search_duration_dropdown = ft.Dropdown(
        label="Duración",
        value="all",
        width=230,
        options=[
            ft.dropdown.Option("all", "Todas"),
            ft.dropdown.Option("short", "Cortas (menos de 5 min)"),
            ft.dropdown.Option("medium", "Medias (5 a 10 min)"),
            ft.dropdown.Option("long", "Largas (más de 10 min)"),
        ],
    )
    search_status = ft.Text("", size=13)
    search_results_column = ft.Column([], spacing=8)

    # Buscador en 2 pestañas (v3.0.1): Canciones sueltas o
    # Álbumes / Playlists enteros.
    search_state = {"mode": "songs"}
    search_mode_songs_button = ft.ElevatedButton(
        "🎵 Canciones",
        on_click=lambda _e: _set_search_mode("songs"),
    )
    search_mode_albums_button = ft.ElevatedButton(
        "💿 Álbumes / Playlists",
        on_click=lambda _e: _set_search_mode("albums"),
    )
    search_duration_row = ft.Row([search_duration_dropdown])

    def _set_search_mode(mode: str) -> None:
        search_state["mode"] = mode
        active = ft.ButtonStyle(bgcolor=GREEN, color="#ffffff")
        search_mode_songs_button.style = (
            active if mode == "songs" else ft.ButtonStyle()
        )
        search_mode_albums_button.style = (
            active if mode == "albums" else ft.ButtonStyle()
        )
        search_duration_row.visible = mode == "songs"
        search_field.hint_text = (
            "Escribe una canción o un artista…"
            if mode == "songs"
            else "Escribe un álbum o pega el enlace de una lista…"
        )
        search_results_column.controls = []
        search_status.value = ""
        page.update()

    # Vista previa de un álbum/playlist: canciones con
    # casillas y descarga completa a la cola.
    collection_state: dict = {"item": None, "checks": []}
    collection_list = ft.ListView(spacing=4, height=300)
    collection_folder_check = ft.Checkbox(
        label="Crear una carpeta con el nombre del álbum",
        value=True,
    )
    collection_playlist_check = ft.Checkbox(
        label="Crear también una lista en el Reproductor",
        value=False,
    )
    def _toggle_all_tracks(_e=None) -> None:
        checks = collection_state.get("checks") or []
        if not checks:
            return
        target = not all(
            check.value for check, _t in checks
        )
        for check, _t in checks:
            check.value = target
        page.update()

    collection_toggle_button = ft.TextButton(
        "Seleccionar todas / Ninguna",
        icon=ft.Icons.CHECKLIST,
        on_click=_toggle_all_tracks,
    )
    collection_dialog = ft.AlertDialog(
        title=ft.Text("Álbum"),
        content=ft.Container(
            content=ft.Column(
                [collection_toggle_button, collection_list,
                 collection_folder_check,
                 collection_playlist_check],
                tight=True, spacing=8,
            ),
            width=540,
        ),
        actions=[
            ft.TextButton("Cancelar"),
            ft.ElevatedButton("⬇ Descargar todo a la cola"),
        ],
    )
    collection_dialog.actions[0].on_click = (
        lambda _e: page.close(collection_dialog)
    )
    collection_dialog.actions[1].on_click = (
        lambda _e: _confirm_collection_download()
    )

    def _open_collection(item: dict) -> None:
        collection_state["item"] = item
        collection_state["checks"] = []
        collection_dialog.title = ft.Text(f"💿 {item['title']}")
        collection_list.controls = [
            ft.Text("Cargando las canciones…")
        ]
        page.open(collection_dialog)

        def worker() -> None:
            try:
                tracks = fetch_collection_tracks(item["url"])
            except DownloadError as exc:
                collection_list.controls = [
                    ft.Text(f"⚠️ {exc}")
                ]
                page.update()
                return
            rows = []
            checks = []
            for track in tracks:
                check = ft.Checkbox(value=True)
                checks.append((check, track))
                dur = format_duration(track.get("duration"))
                label = track["title"] + (
                    f" · {dur}" if dur else ""
                )
                rows.append(ft.Row(
                    [check,
                     ft.Text(label, size=13, expand=True)],
                    spacing=4,
                ))
            collection_state["checks"] = checks
            collection_list.controls = rows or [
                ft.Text("Esta lista no tiene canciones "
                        "disponibles.")
            ]
            page.update()

        threading.Thread(target=worker, daemon=True).start()

    def _confirm_collection_download() -> None:
        item = collection_state.get("item") or {}
        selected = [
            track for (check, track)
            in collection_state.get("checks", []) if check.value
        ]
        page.close(collection_dialog)
        if not selected:
            log("⚠️ No marcaste ninguna canción del álbum.")
            return
        subfolder = None
        if collection_folder_check.value:
            subfolder = (
                sanitize_filename(item.get("title") or "Álbum")
                or "Álbum"
            )
        for track in selected:
            enqueue_download(
                track["url"], False, title=track["title"],
                subfolder=subfolder,
            )
        if collection_playlist_check.value:
            queue_session.setdefault("album_playlists", []).append({
                "name": item.get("title") or "Álbum",
                "subfolder": subfolder,
            })
        log(f"💿 {len(selected)} canciones de "
            f"«{item.get('title')}» añadidas a la cola.")

    def _collection_result_row(item: dict) -> ft.Row:
        if item.get("thumbnail"):
            thumb = ft.Image(
                src=item["thumbnail"], width=72, height=54,
                fit=ft.ImageFit.COVER, border_radius=8,
            )
        else:
            thumb = ft.Container(
                content=ft.Icon(ft.Icons.ALBUM, size=28),
                width=72, height=54, bgcolor=CARD_BG,
                border_radius=8, alignment=ft.alignment.center,
            )
        meta = item.get("channel") or ""
        if item.get("count"):
            meta = (
                f"{meta} · {item['count']} canciones"
                if meta else f"{item['count']} canciones"
            )
        else:
            # YouTube no siempre expone el contador en la
            # búsqueda plana: no se descarta ni se inventa un
            # 0; se invita a ver la lista (v3.0.3).
            meta = (
                f"{meta} · Ver canciones para ver la lista"
                if meta else "Ver canciones para ver la lista"
            )
        return ft.Row(
            [
                thumb,
                ft.Column(
                    [
                        ft.Text(item["title"], size=14,
                                weight=ft.FontWeight.BOLD),
                        ft.Text(meta, size=12),
                    ],
                    spacing=2, expand=True,
                ),
                ft.ElevatedButton(
                    "Ver canciones", icon=ft.Icons.LIST,
                    on_click=lambda _e, it=dict(item):
                        _open_collection(it),
                ),
            ]
        )

    def _run_collection_search() -> None:
        query = (search_field.value or "").strip()
        if not query:
            search_status.value = "Escribe algo para buscar."
            page.update()
            return
        # Enlace directo de playlist/álbum pegado en esta
        # pestaña (v3.0.3): se abre su vista previa sin pasar
        # por la búsqueda.
        link = parse_playlist_link(query)
        if link:
            search_status.value = "Abriendo la lista pegada…"
            page.update()

            def link_worker() -> None:
                title, channel = get_playlist_title(link)
                search_status.value = ""
                _open_collection({
                    "id": "",
                    "title": title or "Lista pegada",
                    "channel": channel,
                    "count": None,
                    "thumbnail": None,
                    "url": link,
                })
                page.update()

            threading.Thread(
                target=link_worker, daemon=True
            ).start()
            return
        search_button.disabled = True
        search_status.value = "Buscando álbumes y listas…"
        search_results_column.controls = []
        page.update()

        def worker() -> None:
            try:
                results = search_collections(
                    query, limit=8, log=log
                )
                search_results_column.controls = [
                    _collection_result_row(it) for it in results
                ]
                search_status.value = (
                    f"{len(results)} listas: toca «Ver canciones» "
                    "para elegir las que quieras."
                    if results
                    else "Sin resultados. Prueba con otro nombre."
                )
            except DownloadError as exc:
                search_status.value = f"⚠️ {exc}"
            except Exception as exc:  # red de seguridad de la UI
                search_status.value = f"⚠️ Error inesperado: {exc}"
            finally:
                search_button.disabled = False
                page.update()

        threading.Thread(target=worker, daemon=True).start()

    def _download_search_result(url: str) -> None:
        url_field.value = url
        page.update()
        start_download(False)

    def _search_result_row(item: dict) -> ft.Row:
        if item.get("thumbnail"):
            thumb = ft.Image(
                src=item["thumbnail"], width=72, height=54,
                fit=ft.ImageFit.COVER, border_radius=8,
            )
        else:
            thumb = ft.Container(
                content=ft.Icon(ft.Icons.MUSIC_NOTE, size=28),
                width=72, height=54, bgcolor=CARD_BG, border_radius=8,
                alignment=ft.alignment.center,
            )
        meta = item.get("channel") or ""
        duration = format_duration(item.get("duration"))
        if duration:
            meta = f"{meta} · {duration}" if meta else duration
        return ft.Row(
            [
                thumb,
                ft.Column(
                    [
                        ft.Text(item["title"], size=14,
                                weight=ft.FontWeight.BOLD),
                        ft.Text(meta, size=12),
                    ],
                    spacing=2, expand=True,
                ),
                ft.IconButton(
                    ft.Icons.PLAY_CIRCLE, icon_size=26,
                    tooltip="Vista previa (30 s)",
                    on_click=lambda _e, it=dict(item):
                        play_stream_preview(it),
                ),
                ft.ElevatedButton(
                    "Descargar", icon=ft.Icons.DOWNLOAD,
                    on_click=lambda _e, u=item["url"]:
                        _download_search_result(u),
                ),
            ]
        )

    def _run_song_search() -> None:
        query = (search_field.value or "").strip()
        if not query:
            search_status.value = "Escribe algo para buscar."
            page.update()
            return
        search_button.disabled = True
        search_status.value = "Buscando…"
        search_results_column.controls = []
        page.update()

        def worker() -> None:
            try:
                results = search_videos(query, limit=10)
                mode = search_duration_dropdown.value or "all"
                if mode != "all":
                    def _duration_ok(item) -> bool:
                        seconds = item.get("duration")
                        if not seconds:
                            return False
                        if mode == "short":
                            return seconds < 300
                        if mode == "medium":
                            return 300 <= seconds <= 600
                        return seconds > 600

                    results = [
                        r for r in results if _duration_ok(r)
                    ]
                search_results_column.controls = [
                    _search_result_row(item) for item in results
                ]
                search_status.value = (
                    f"{len(results)} resultados: toca «Descargar» "
                    "en la que quieras."
                    if results
                    else "Sin resultados. Prueba con otro nombre."
                )
            except DownloadError as exc:
                search_status.value = f"⚠️ {exc}"
            except Exception as exc:  # red de seguridad de la UI
                search_status.value = f"⚠️ Error inesperado: {exc}"
            finally:
                search_button.disabled = False
                page.update()

        threading.Thread(target=worker, daemon=True).start()

    def run_search() -> None:
        if search_state["mode"] == "albums":
            _run_collection_search()
        else:
            _run_song_search()

    _set_search_mode("songs")

    # ------------------------------------------------------------------
    # Auto-actualización desde GitHub Releases (v1.6.0)
    # ------------------------------------------------------------------
    update_info: dict = {"info": None}

    update_version_text = ft.Text("")
    update_progress = ft.ProgressBar(value=0, visible=False)
    update_progress_text = ft.Text("", visible=False)
    update_android_note = ft.Text(
        "La descarga se hace con el navegador. Si el tuyo se queda "
        "al 100% sin terminar (pasa con Brave), copia el enlace y "
        "pégalo en Chrome. Al terminar de instalar, puedes borrar "
        "el APK anterior de tu carpeta Descargas.",
        size=12, italic=True, visible=is_android(),
    )
    copy_link_button = ft.TextButton(
        "Copiar enlace de descarga", visible=is_android()
    )
    later_button = ft.TextButton("Más tarde")
    now_button = ft.ElevatedButton("Actualizar ahora")
    update_dialog = ft.AlertDialog(
        title=ft.Text("Actualización disponible"),
        content=ft.Column(
            [
                update_version_text,
                update_progress,
                update_progress_text,
                update_android_note,
                copy_link_button,
            ],
            tight=True,
        ),
        actions=[later_button, now_button],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    def open_update_dialog() -> None:
        try:
            page.open(update_dialog)
        except Exception:
            page.dialog = update_dialog
            update_dialog.open = True
            page.update()

    def close_update_dialog() -> None:
        try:
            page.close(update_dialog)
        except Exception:
            update_dialog.open = False
            page.update()

    later_button.on_click = lambda _e: close_update_dialog()

    def copy_update_link(_e) -> None:
        info = update_info.get("info") or {}
        url = info.get("download_url") or ""
        if url:
            page.set_clipboard(url)
            update_android_note.value = (
                "Enlace copiado: pégalo en Chrome para descargar el APK."
            )
            page.update()

    copy_link_button.on_click = copy_update_link

    def show_update_dialog(info: dict) -> None:
        update_info["info"] = info
        update_version_text.value = (
            f"Estás en la versión v{VERSION} y hay una nueva: "
            f"v{info['version']}.\n¿Quieres actualizar ahora?"
        )
        update_progress.visible = False
        update_progress.value = 0
        update_progress_text.visible = False
        update_progress_text.value = ""
        later_button.disabled = False
        now_button.disabled = False
        open_update_dialog()
        page.update()

    def run_update_now(_event) -> None:
        info = update_info.get("info")
        if not info:
            close_update_dialog()
            return
        if is_android():
            # En Android no se sobrescribe la app: se abre la descarga
            # del APK y el usuario lo instala encima.
            page.launch_url(info["download_url"])
            close_update_dialog()
            return

        later_button.disabled = True
        now_button.disabled = True
        update_progress.visible = True
        update_progress.value = 0
        update_progress_text.visible = True
        update_progress_text.value = "Descargando la actualización…"
        page.update()

        def on_update_progress(percent) -> None:
            if percent is not None:
                update_progress.value = percent / 100.0
                update_progress_text.value = (
                    f"Descargando la actualización… {percent:.0f}%"
                )
            else:
                update_progress.value = None
                update_progress_text.value = "Descargando la actualización…"
            page.update()

        def worker() -> None:
            try:
                result = download_and_apply_update(info, on_update_progress)
                if result:
                    # Modo desarrollo: no se toca nada, se abre la
                    # página de la Release en el navegador.
                    page.launch_url(result)
                    close_update_dialog()
                    status_text.value = (
                        "Se ha abierto la página de la nueva versión "
                        "en el navegador."
                    )
                    page.update()
            except UpdateError as exc:
                update_progress.visible = False
                update_progress_text.value = f"⚠️ {exc}"
                later_button.disabled = False
                now_button.disabled = False
                status_text.value = f"⚠️ No se pudo actualizar: {exc}"
                page.update()
            except Exception as exc:
                update_progress.visible = False
                update_progress_text.value = f"⚠️ Error inesperado: {exc}"
                later_button.disabled = False
                now_button.disabled = False
                page.update()

        threading.Thread(target=worker, daemon=True).start()

    now_button.on_click = run_update_now

    def apply_update_silently(info: dict) -> None:
        # Con las actualizaciones automáticas activadas y la app
        # empaquetada: se descarga y se aplica sin preguntar, avisando
        # solo en la línea de estado. Al terminar, el script de relevo
        # reinicia la app sola (download_and_apply_update no vuelve).
        status_text.value = f"Actualizando a v{info['version']}…"
        page.update()

        def on_progress(percent) -> None:
            if percent is not None:
                status_text.value = (
                    f"Actualizando a v{info['version']}… {percent:.0f}%"
                )
            page.update()

        try:
            result = download_and_apply_update(info, on_progress)
            if result:
                show_update_dialog(info)
        except UpdateError as exc:
            status_text.value = f"⚠️ No se pudo actualizar sola: {exc}"
            page.update()
            show_update_dialog(info)

    def run_update_check(manual: bool) -> None:
        def worker() -> None:
            if is_android():
                # Sin basura de actualizaciones pasadas en la caché.
                cleanup_update_cache()
            try:
                info = check_for_update()
            except Exception:
                info = None
            if not info:
                if manual:
                    status_text.value = (
                        f"Ya tienes la última versión (v{VERSION})."
                    )
                    page.update()
                return
            if not manual and load_auto_update() and can_self_update():
                apply_update_silently(info)
            else:
                # Manual, ajuste desactivado, Android o modo desarrollo:
                # decide la persona desde el diálogo.
                show_update_dialog(info)

        threading.Thread(target=worker, daemon=True).start()

    auto_update_switch = ft.Switch(
        label="Actualizaciones automáticas",
        value=load_auto_update(),
    )

    def run_auto_update_toggle(event) -> None:
        enabled = bool(event.control.value)
        save_auto_update(enabled)
        if enabled:
            status_text.value = (
                "Actualizaciones automáticas ACTIVADAS: cuando salga "
                "una versión nueva, la app se actualizará y se "
                "reiniciará sola."
            )
        else:
            status_text.value = (
                "Actualizaciones automáticas DESACTIVADAS: te avisaré "
                "cuando haya una versión nueva y tú decides."
            )
        page.update()

    auto_update_switch.on_change = run_auto_update_toggle

    # ------------------------------------------------------------------
    # Opciones con memoria (tarjeta «Opciones»): los interruptores se
    # guardan en settings.json al tocarlos y download() los lee de
    # ahí, así que no hay que pasarlos a mano en cada descarga.
    # ------------------------------------------------------------------
    def on_normalize_change(_event) -> None:
        save_normalize_audio(bool(normalize_switch.value))

    normalize_switch = ft.Switch(
        label="Igualar volumen",
        value=load_normalize_audio(),
        on_change=on_normalize_change,
    )

    def on_remove_non_music_change(_event) -> None:
        save_remove_non_music(bool(sponsorblock_switch.value))

    sponsorblock_switch = ft.Switch(
        label="Recortar partes sin música (intros/outros)",
        value=load_remove_non_music(),
        on_change=on_remove_non_music_change,
    )

    def on_skip_downloaded_change(_event) -> None:
        save_skip_downloaded(bool(skip_switch.value))

    skip_switch = ft.Switch(
        label="Saltar canciones ya descargadas",
        value=load_skip_downloaded(),
        on_change=on_skip_downloaded_change,
    )

    def on_clean_feat_change(_event) -> None:
        save_clean_remove_feat(bool(clean_feat_switch.value))

    clean_feat_switch = ft.Switch(
        label="Quitar «feat.» y «ft.» de los títulos",
        value=load_clean_remove_feat(),
        on_change=on_clean_feat_change,
    )

    # Perfiles rápidos de audio (Bloque 2): un toque y quedan
    # aplicados formato, bitrate y volumen.
    def apply_profile(name: str) -> None:
        if android_ui:
            if name == "ligero":
                pick_android_quality(ANDROID_QUALITY_LIGHT)
                log("📱 Perfil «Móvil ligero»: audio original "
                    "en versión ligera.")
            else:
                pick_android_quality(ANDROID_QUALITY_MAX)
                log("💎 Perfil de máxima calidad para el móvil: "
                    "el mejor audio original de YouTube.")
            page.update()
            return
        if name == "coche":
            state["audio_format"] = "mp3"
            save_audio_format("mp3")
            save_mp3_bitrate("192")
            bitrate_dropdown.value = "192"
            save_normalize_audio(True)
            normalize_switch.value = True
            log("🚗 Perfil «Coche/USB»: MP3 a 192 kbps con el "
                "volumen igualado.")
        elif name == "ligero":
            state["audio_format"] = "mp3"
            save_audio_format("mp3")
            save_mp3_bitrate("128")
            bitrate_dropdown.value = "128"
            save_normalize_audio(False)
            normalize_switch.value = False
            log("📱 Perfil «Móvil ligero»: MP3 a 128 kbps, "
                "archivos pequeños.")
        else:
            state["audio_format"] = "mp3"
            save_audio_format("mp3")
            save_mp3_bitrate("320")
            bitrate_dropdown.value = "320"
            save_normalize_audio(False)
            normalize_switch.value = False
            log("💎 Perfil «Máxima calidad»: MP3 a 320 kbps.")
        format_dropdown.value = state["audio_format"]
        refresh_format_rows()
        page.update()

    profiles_row = ft.Row(
        [
            ft.TextButton(
                "🚗 Coche/USB",
                on_click=lambda _e: apply_profile("coche"),
            ),
            ft.TextButton(
                "📱 Móvil ligero",
                on_click=lambda _e: apply_profile("ligero"),
            ),
            ft.TextButton(
                "💎 Máxima calidad",
                on_click=lambda _e: apply_profile("maxima"),
            ),
        ],
        wrap=True,
    )

    def on_organize_change(_event) -> None:
        save_organize_mode(organize_dropdown.value or "none")

    organize_dropdown = ft.Dropdown(
        label="Organizar archivos en carpetas",
        value=load_organize_mode(),
        options=[
            ft.dropdown.Option("none", "Sin subcarpetas (todo junto)"),
            ft.dropdown.Option("playlist", "Por playlist"),
            ft.dropdown.Option("artist", "Por artista"),
            ft.dropdown.Option("artist_album", "Por artista / álbum"),
        ],
        on_change=on_organize_change,
    )

    reorganize_button = ft.ElevatedButton(
        "Reorganizar carpeta ahora", icon=ft.Icons.FOLDER
    )

    def run_reorganize(_event) -> None:
        mode = organize_dropdown.value or "none"
        if mode == "none":
            log("Elige primero cómo organizar: por artista o por "
                "artista / álbum.")
            return
        if mode == "playlist":
            log("Los archivos que ya tienes no guardan de qué "
                "playlist vinieron: organizar por playlist se "
                "aplica a las descargas nuevas.")
            return
        reorganize_button.disabled = True
        page.update()

        def worker() -> None:
            moved, skipped = reorganize_folder(state["folder"], mode)
            log(f"Reorganización terminada: {moved} archivo(s) "
                f"movidos y {skipped} sin cambios.")
            reorganize_button.disabled = False
            page.update()

        threading.Thread(target=worker, daemon=True).start()

    reorganize_button.on_click = run_reorganize

    # Cookies opcionales de YouTube (archivo cookies.txt): si
    # YouTube bloquea con «confirma que no eres un robot», las
    # cookies de una sesión normal suelen desbloquear la descarga.
    def _cookies_label() -> str:
        path = load_cookies_path()
        if path:
            return f"Cookies: {Path(path).name}"
        return "Sin archivo de cookies."

    cookies_path_text = ft.Text(_cookies_label(), size=12,
                                selectable=True)
    cookies_picker = ft.FilePicker()
    page.overlay.append(cookies_picker)

    def _on_cookies_picked(event) -> None:
        files = getattr(event, "files", None) or []
        if files and files[0].path:
            save_cookies_path(files[0].path)
            cookies_path_text.value = _cookies_label()
            log("🍪 Cookies guardadas: se usarán en las "
                "descargas de YouTube.")
            page.update()

    cookies_picker.on_result = _on_cookies_picked

    def _clear_cookies(_event=None) -> None:
        save_cookies_path("")
        cookies_path_text.value = _cookies_label()
        page.update()

    pick_cookies_button = ft.TextButton(
        "Elegir cookies.txt", icon=ft.Icons.COOKIE,
        on_click=lambda _e: cookies_picker.pick_files(
            allowed_extensions=["txt"], allow_multiple=False
        ),
    )
    clear_cookies_button = ft.TextButton(
        "Quitar", icon=ft.Icons.CLEAR, on_click=_clear_cookies
    )

    # Acabado de audio y conversor (Bloque 2, solo PC/Mac: van
    # con ffmpeg). En Android estos controles ni se crean en la
    # tarjeta de opciones.
    trim_silence_switch = ft.Switch(
        label="Quitar silencios del principio y del final",
        value=load_trim_silence(),
        on_change=lambda e: save_trim_silence(bool(e.control.value)),
    )
    fade_dropdown = ft.Dropdown(
        label="Fundido suave (fade in/out)",
        value=str(load_fade_seconds()),
        options=[
            ft.dropdown.Option("0", "Sin fundido"),
            ft.dropdown.Option("1", "1 segundo"),
            ft.dropdown.Option("2", "2 segundos"),
        ],
        on_change=lambda _e: save_fade_seconds(
            int(fade_dropdown.value or 0)
        ),
    )
    convert_format_dropdown = ft.Dropdown(
        label="Convertir a",
        value="mp3",
        width=200,
        options=[
            ft.dropdown.Option("mp3", "MP3"),
            ft.dropdown.Option("m4a", "M4A"),
            ft.dropdown.Option("opus", "Opus"),
            ft.dropdown.Option("flac", "FLAC"),
            ft.dropdown.Option("wav", "WAV"),
        ],
    )
    convert_picker = ft.FilePicker()
    page.overlay.append(convert_picker)

    def _on_convert_picked(event) -> None:
        files = [
            f.path
            for f in (getattr(event, "files", None) or [])
            if getattr(f, "path", None)
        ]
        if not files:
            return
        target = convert_format_dropdown.value or "mp3"
        convert_button.disabled = True
        page.update()

        def worker() -> None:
            for file_path in files:
                try:
                    dest = convert_audio_file(file_path, target)
                    log(f"🔁 Convertido: {Path(file_path).name} "
                        f"→ {dest.name}")
                except Exception as exc:
                    log(f"⚠️ No se pudo convertir "
                        f"«{Path(file_path).name}»: {exc}")
            convert_button.disabled = False
            page.update()

        threading.Thread(target=worker, daemon=True).start()

    convert_picker.on_result = _on_convert_picked
    convert_button = ft.ElevatedButton(
        "Convertir audios…", icon=ft.Icons.SWAP_HORIZ,
        on_click=lambda _e: convert_picker.pick_files(
            allowed_extensions=[
                "mp3", "m4a", "webm", "opus", "flac", "wav", "ogg",
            ],
            allow_multiple=True,
        ),
    )

    # Copia de seguridad (Bloque 5): exportar a la carpeta de
    # música y restaurar desde un .json elegido.
    backup_picker = ft.FilePicker()
    page.overlay.append(backup_picker)

    def _run_export_backup(_event=None) -> None:
        def worker() -> None:
            try:
                target = (
                    Path(state["folder"]) / "tubeaudio-copia.json"
                )
                target.write_text(
                    json.dumps(
                        export_backup(),
                        ensure_ascii=False, indent=1,
                    ),
                    encoding="utf-8",
                )
                log(f"💾 Copia guardada: {target} (ajustes, "
                    "recientes, favoritos, historial y lista de "
                    "ya descargadas).")
            except Exception as exc:
                log(f"⚠️ No se pudo crear la copia: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_backup_picked(event) -> None:
        files = [
            f.path
            for f in (getattr(event, "files", None) or [])
            if getattr(f, "path", None)
        ]
        if not files:
            return

        def worker() -> None:
            try:
                data = json.loads(
                    Path(files[0]).read_text(encoding="utf-8")
                )
                for warning in import_backup(data):
                    log(f"⚠️ {warning}")
                log("💾 Copia restaurada. Cierra y reabre la "
                    "app para ver todos los cambios.")
                refresh_recents()
                refresh_library()
                refresh_history()
            except Exception as exc:
                log(f"⚠️ No se pudo restaurar la copia: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    backup_picker.on_result = _on_backup_picked
    export_backup_button = ft.ElevatedButton(
        "Exportar copia", icon=ft.Icons.BACKUP,
        on_click=_run_export_backup,
    )
    import_backup_button = ft.ElevatedButton(
        "Restaurar copia", icon=ft.Icons.RESTORE,
        on_click=lambda _e: backup_picker.pick_files(
            allowed_extensions=["json"]
        ),
    )

    # Tema, acento y diagnóstico (Bloque 6).
    theme_dropdown = ft.Dropdown(
        label="Tema visual",
        value=load_theme_mode(),
        options=[
            ft.dropdown.Option("dark", "Oscuro"),
            ft.dropdown.Option("light", "Claro"),
            ft.dropdown.Option("amoled", "AMOLED (negro puro)"),
        ],
        on_change=lambda e: (
            save_theme_mode(e.control.value or "dark"),
            log("🎨 Tema guardado: se aplica al cerrar y "
                "reabrir la app."),
        ),
    )
    accent_dropdown = ft.Dropdown(
        label="Color de acento",
        value=load_accent_color(),
        options=[
            ft.dropdown.Option(key, key.capitalize())
            for key in ACCENT_COLORS
        ],
        on_change=lambda e: (
            save_accent_color(e.control.value or "verde"),
            log("🎨 Acento guardado: se aplica al cerrar y "
                "reabrir la app."),
        ),
    )
    diagnostics_text = ft.Text("", size=12, selectable=True)

    def _run_diagnostics_ui(_event=None) -> None:
        diagnostics_text.value = "Comprobando el sistema…"
        page.update()

        def worker() -> None:
            info = run_diagnostics(state["folder"])
            lines = [
                f"Versión de la app: {VERSION}",
                f"yt-dlp: {info['ytdlp_version'] or 'no disponible'}",
                "ffmpeg: "
                + (
                    info["ffmpeg_version"]
                    or "no encontrado (en el móvil es lo normal: "
                       "se guarda el audio original)",
                ),
                "YouTube alcanzable: "
                + ("sí" if info["youtube_reachable"] else "no"),
                "Espacio libre en la carpeta: "
                + (
                    format_size(info["disk_free_bytes"])
                    if info["disk_free_bytes"]
                    else "—"
                ),
                "Plataforma: "
                + ("Android" if info["android"] else info["platform"]),
            ]
            if android_ui and permission_handler is not None:
                try:
                    from flet_permission_handler import (
                        PermissionType as _PT,
                    )

                    status = permission_handler.check_permission(
                        _PT.MANAGE_EXTERNAL_STORAGE
                    )
                    lines.append(
                        f"Permiso «Acceso a todos los archivos»: "
                        f"{status}"
                    )
                except Exception:
                    lines.append(
                        "Permiso de archivos: no comprobable ahora"
                    )
            diagnostics_text.value = "\n".join(lines)
            page.update()

        threading.Thread(target=worker, daemon=True).start()

    diagnostics_button = ft.ElevatedButton(
        "Comprobar sistema", icon=ft.Icons.HEALTH_AND_SAFETY,
        on_click=_run_diagnostics_ui,
    )

    # Botón directo al permiso de archivos (solo Android, visible
    # cuando la música está en la carpeta interna): abre la
    # pantalla de «Acceso a todos los archivos» de la app.
    grant_access_button = ft.ElevatedButton(
        "Conceder acceso a archivos",
        icon=ft.Icons.FOLDER_OPEN,
        visible=bool(
            android_ui and is_android_internal_folder(state["folder"])
        ),
        on_click=lambda _e: threading.Thread(
            target=android_permission_flow, daemon=True
        ).start(),
    )

    recents_column = ft.Column([], spacing=6)

    def _sync_recent(url: str) -> None:
        url_field.value = url
        page.update()
        start_download(True)

    def refresh_recents() -> None:
        rows = []
        for item in load_recent_playlists():
            rows.append(
                ft.Row(
                    [
                        ft.Text(item["name"], size=13, expand=True),
                        ft.TextButton(
                            "Sincronizar",
                            icon=ft.Icons.SYNC,
                            on_click=lambda _e, u=item["url"]:
                                _sync_recent(u),
                        ),
                    ]
                )
            )
        if not rows:
            rows.append(
                ft.Text(
                    "Todavía no has descargado ninguna playlist.",
                    size=12, italic=True,
                )
            )
        recents_column.controls = rows

    refresh_recents()

    update_button = ft.IconButton(
        icon=ft.Icons.SYSTEM_UPDATE,
        tooltip="Buscar actualizaciones",
        icon_size=26,
        on_click=lambda _e: run_update_check(manual=True),
    )

    # ------------------------------------------------------------------
    # Pestaña «Formatear USB» (v1.6.1, solo Windows)
    # El módulo solo se importa en Windows: en Android ni siquiera se
    # carga (y el workflow lo excluye del APK), porque formatear USB
    # es una función exclusiva de PC.
    # ------------------------------------------------------------------
    import platform as _platform

    _usb_is_windows = _platform.system() == "Windows"
    if _usb_is_windows:
        from usb_formatter import format_usb, list_removable_drives
    else:
        format_usb = None
        list_removable_drives = None

    def usb_supported() -> bool:
        return _usb_is_windows

    usb_drives: dict = {"by_letter": {}}
    usb_status = ft.Text("")
    usb_name_field = ft.TextField(
        label="Nombre para el USB",
        value="USB",
        hint_text="Ej.: MUSICA COCHE",
    )
    usb_fs_dropdown = ft.Dropdown(
        label="Formato",
        value="FAT32",
        options=[
            ft.dropdown.Option(
                key="FAT32",
                text="FAT32 — compatible con todo (radio del coche, TV…)"),
            ft.dropdown.Option(
                key="exFAT",
                text="exFAT — para archivos de más de 4 GB"),
            ft.dropdown.Option(
                key="NTFS", text="NTFS — solo Windows"),
        ],
    )
    usb_dropdown = ft.Dropdown(label="USB conectado", expand=True)
    usb_refresh_button = ft.IconButton(
        icon=ft.Icons.REFRESH,
        tooltip="Buscar USB de nuevo",
    )
    usb_progress = ft.ProgressBar(value=None, visible=False)
    usb_format_button = ft.ElevatedButton(
        "Formatear USB",
        icon=ft.Icons.USB,
        height=56,
        disabled=True,
        style=ft.ButtonStyle(bgcolor=ft.Colors.RED_400,
                             color=ft.Colors.WHITE),
    )

    usb_sync_switch = ft.Switch(
        label="Descargar directamente al USB (modo coche)",
        value=False,
    )

    # Sincronizar biblioteca → USB (Bloque 3): copia solo lo nuevo.
    usb_sync_library_button = ft.ElevatedButton(
        "Sincronizar biblioteca con el USB",
        icon=ft.Icons.SYNC,
    )

    usb_confirm_text = ft.Text("")
    usb_cancel_button = ft.TextButton("Cancelar")
    usb_yes_button = ft.ElevatedButton(
        "Sí, borrar y formatear",
        style=ft.ButtonStyle(bgcolor=ft.Colors.RED_400,
                             color=ft.Colors.WHITE),
    )
    usb_confirm_dialog = ft.AlertDialog(
        title=ft.Text("Se borrará TODO el USB"),
        content=usb_confirm_text,
        actions=[usb_cancel_button, usb_yes_button],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    def open_usb_dialog() -> None:
        try:
            page.open(usb_confirm_dialog)
        except Exception:
            page.dialog = usb_confirm_dialog
            usb_confirm_dialog.open = True
            page.update()

    def close_usb_dialog() -> None:
        try:
            page.close(usb_confirm_dialog)
        except Exception:
            usb_confirm_dialog.open = False
            page.update()

    usb_cancel_button.on_click = lambda _e: close_usb_dialog()

    def refresh_usb_list() -> None:
        def worker() -> None:
            drives = list_removable_drives()
            usb_drives["by_letter"] = {d["letter"]: d for d in drives}
            previous = usb_dropdown.value
            usb_dropdown.options = [
                ft.dropdown.Option(
                    key=d["letter"],
                    text=(f"{d['letter']}: — {d['label']} "
                          f"({d['size_gb']} GB, {d['filesystem']})"),
                )
                for d in drives
            ]
            if previous in usb_drives["by_letter"]:
                usb_dropdown.value = previous
            elif drives:
                usb_dropdown.value = drives[0]["letter"]
            else:
                usb_dropdown.value = None
            usb_format_button.disabled = usb_dropdown.value is None
            if not drives:
                usb_status.value = (
                    "No se ha detectado ningún USB. Conecta uno y "
                    "pulsa el botón de actualizar."
                )
            elif usb_status.value.startswith("No se ha detectado"):
                usb_status.value = ""
            page.update()

        threading.Thread(target=worker, daemon=True).start()

    usb_refresh_button.on_click = lambda _e: refresh_usb_list()

    def on_usb_selection(_event) -> None:
        usb_format_button.disabled = usb_dropdown.value is None
        page.update()

    usb_dropdown.on_change = on_usb_selection

    def ask_format_confirmation(_event) -> None:
        drive = usb_drives["by_letter"].get(usb_dropdown.value or "")
        if not drive:
            usb_status.value = "Elige primero un USB de la lista."
            page.update()
            return
        usb_confirm_text.value = (
            f"Se borrará TODO lo que hay en {drive['letter']}: "
            f"({drive['label']}, {drive['size_gb']} GB).\n\n"
            "Esto no se puede deshacer. ¿Continuar?"
        )
        open_usb_dialog()
        page.update()

    usb_format_button.on_click = ask_format_confirmation

    def run_usb_library_sync(_event) -> None:
        letter = usb_dropdown.value
        if not letter:
            usb_status.value = "Elige primero un USB de la lista."
            page.update()
            return
        usb_sync_library_button.disabled = True
        usb_status.value = "Sincronizando la biblioteca con el USB…"
        page.update()

        def worker() -> None:
            try:
                copied, skipped, failed = sync_library_to_usb(
                    state["folder"], f"{letter}:\\"
                )
                usb_status.value = (
                    f"Sincronización terminada: {copied} nuevas "
                    f"copiadas, {skipped} ya estaban, "
                    f"{failed} con error."
                )
            except Exception as exc:
                usb_status.value = (
                    f"No se pudo sincronizar: {exc}"
                )
            usb_sync_library_button.disabled = False
            page.update()

        threading.Thread(target=worker, daemon=True).start()

    usb_sync_library_button.on_click = run_usb_library_sync

    def run_format_confirmed(_event) -> None:
        close_usb_dialog()
        drive = usb_drives["by_letter"].get(usb_dropdown.value or "")
        if not drive:
            return
        letter = drive["letter"]
        usb_format_button.disabled = True
        usb_refresh_button.disabled = True
        usb_progress.visible = True
        usb_status.value = "Formateando el USB… no lo desconectes."
        page.update()

        def worker() -> None:
            ok, message = format_usb(
                letter,
                usb_name_field.value or "USB",
                usb_fs_dropdown.value or "FAT32",
            )
            usb_progress.visible = False
            usb_refresh_button.disabled = False
            usb_format_button.disabled = False
            usb_status.value = ("✅ " if ok else "⚠️ ") + message
            page.update()
            refresh_usb_list()

        threading.Thread(target=worker, daemon=True).start()

    usb_yes_button.on_click = run_format_confirmed

    # ------------------------------------------------------------------
    # Construcción visual: tarjetas de pasos grandes y claras
    # ------------------------------------------------------------------
    def step_card(number: int, icon, title: str, controls: list) -> ft.Container:
        badge = ft.Container(
            content=ft.Text(str(number), size=20,
                            weight=ft.FontWeight.BOLD, color="#ffffff"),
            width=40,
            height=40,
            border_radius=20,
            bgcolor=GREEN,
            alignment=ft.alignment.center,
        )
        header = ft.Row(
            [
                badge,
                ft.Icon(icon, size=28),
                ft.Text(title, size=19, weight=ft.FontWeight.BOLD,
                        expand=True),
            ],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        return ft.Container(
            content=ft.Column([header, *controls], spacing=10),
            bgcolor=CARD_BG,
            border=ft.border.all(1, CARD_BORDER),
            border_radius=14,
            padding=14,
        )

    def hint(text: str) -> ft.Text:
        return ft.Text(text, size=12, italic=True)

    def section_tile(
        title: str, icon, controls: list, expanded: bool = False
    ) -> ft.Container:
        """Sección secundaria en un desplegable cerrado por
        defecto (v2.0.3): la pantalla principal se queda solo con
        lo esencial —buscar, pegar el enlace, la cola y la
        calidad— y el resto se abre únicamente cuando se busca,
        para que nadie se líe con un menú gigante."""
        tile = ft.ExpansionTile(
            title=ft.Text(title, size=16,
                          weight=ft.FontWeight.BOLD),
            leading=ft.Icon(icon, color=GREEN),
            controls=list(controls),
            initially_expanded=expanded,
            bgcolor=CARD_BG,
            collapsed_bgcolor=CARD_BG,
            icon_color=GREEN,
            collapsed_icon_color=GREEN,
        )
        return ft.Container(
            content=tile,
            bgcolor=CARD_BG,
            border=ft.border.all(1, CARD_BORDER),
            border_radius=14,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        )

    if usb_supported():
        usb_content = ft.Column(
            [
                ft.Text("Formatear una memoria USB", size=19,
                        weight=ft.FontWeight.BOLD),
                hint("Borra TODO lo que hay en el USB y lo deja como "
                     "nuevo. Solo aparecen memorias USB: el disco del "
                     "PC nunca sale en la lista."),
                ft.Row([usb_dropdown, usb_refresh_button]),
                usb_name_field,
                usb_fs_dropdown,
                ft.Row([usb_format_button]),
                usb_progress,
                usb_status,
                ft.Divider(),
                ft.Text("Sincronizar música al USB", size=16,
                        weight=ft.FontWeight.BOLD),
                ft.Row([usb_sync_switch]),
                hint("Con esto activo, lo que descargues en la "
                     "pestaña «Música» va al USB elegido arriba, en "
                     "MP3 192 y con nombres limpios para el coche. "
                     "Las playlists crean su propia carpeta con las "
                     "pistas numeradas (01, 02, 03…)."),
                ft.Divider(),
                ft.Row([usb_sync_library_button]),
                hint("O copia tu biblioteca de golpe: solo las "
                     "canciones que no estén ya en el USB, con "
                     "nombres seguros para FAT32."),
            ],
            spacing=12,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )
    else:
        usb_content = ft.Column(
            [
                ft.Text("Formatear una memoria USB", size=19,
                        weight=ft.FontWeight.BOLD),
                ft.Text("Esta función es solo para PC con Windows. "
                        "En este dispositivo no está disponible, pero "
                        "puedes seguir descargando música en la "
                        "pestaña «Música»."),
            ],
            spacing=12,
        )

    if android_ui:
        quality_step_controls = [
            ft.Text("Calidad de audio (M4A original)", size=16,
                    weight=ft.FontWeight.BOLD),
            android_quality_row,
            hint("En el móvil se descarga el audio original de "
                 "YouTube, sin convertir a MP3: es la máxima calidad "
                 "real, sin pérdida por reconversión."),
            ft.Text("Perfiles rápidos", size=14,
                    weight=ft.FontWeight.BOLD),
            profiles_row,
        ]
    else:
        quality_step_controls = [
            ft.Row([mode_chip]),
            ft.Row([format_dropdown], spacing=10),
            ft.Row([quality_mode_dropdown], spacing=10),
            hint("MP3 sirve para todo. M4A guarda el audio "
                 "original sin recodificar; Opus, FLAC y WAV se "
                 "convierten con ffmpeg."),
            ft.Text("Perfiles rápidos", size=14,
                    weight=ft.FontWeight.BOLD),
            profiles_row,
        ]

    # El bitrate exacto es un ajuste técnico: vive en «Opciones
    # avanzadas» (v2.0.3), no en la tarjeta de calidad, que se
    # queda con el formato y los perfiles rápidos. En Android no
    # hay bitrate (sin ffmpeg no se convierte a MP3).
    bitrate_block: list = []
    if not android_ui:
        bitrate_block = [
            ft.Text("Bitrate exacto de MP3", size=14,
                    weight=ft.FontWeight.BOLD),
            ft.Row([bitrate_dropdown]),
            hint("Solo afecta a las descargas en MP3. Para todo "
                 "lo demás, los perfiles rápidos de la tarjeta "
                 "de calidad son más que suficiente."),
        ]

    search_card = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Icon(ft.Icons.SEARCH, color=GREEN),
                        ft.Text(
                            "Busca una canción sin salir de la app",
                            size=17, weight=ft.FontWeight.BOLD,
                        ),
                    ]
                ),
                ft.Row([search_field, search_button]),
                ft.Row(
                    [search_mode_songs_button,
                     search_mode_albums_button],
                    spacing=8,
                ),
                search_duration_row,
                search_status,
                search_results_column,
            ],
            spacing=10,
        ),
        bgcolor=CARD_BG,
        border=ft.border.all(1, CARD_BORDER),
        border_radius=14,
        padding=14,
    )

    # ------------------------------------------------------------------
    # Tarjeta de la cola (Bloque 1): lista, controles y programador
    # ------------------------------------------------------------------
    queue_column = ft.Column([], spacing=6)
    queue_summary = ft.Text("", size=13)
    parallel_dropdown = ft.Dropdown(
        label="Descargas a la vez",
        value=str(load_parallel_downloads()),
        options=[
            ft.dropdown.Option("1"),
            ft.dropdown.Option("2"),
            ft.dropdown.Option("3"),
        ],
        width=180,
    )
    pause_queue_button = ft.TextButton("Pausar la cola",
                                       icon=ft.Icons.PAUSE)
    clear_queue_button = ft.TextButton("Vaciar",
                                       icon=ft.Icons.DELETE_SWEEP)
    schedule_field = ft.TextField(label="Hora (HH:MM)",
                                  hint_text="21:30", width=130)
    schedule_button = ft.TextButton("Programar",
                                    icon=ft.Icons.SCHEDULE)
    unschedule_button = ft.TextButton(
        "Cancelar programación", icon=ft.Icons.CANCEL, visible=False
    )

    def _on_parallel_change(_event=None) -> None:
        save_parallel_downloads(int(parallel_dropdown.value or 1))
        if (parallel_dropdown.value or "1") != "1":
            log("⚠️ Descargar varias canciones a la vez puede "
                "hacer que YouTube bloquee antes; úsalo con calma. "
                "El cambio se aplica cuando la cola vuelva a "
                "arrancar.")
        page.update()

    parallel_dropdown.on_change = _on_parallel_change

    _QUEUE_ICONS = {
        "pending": "⏳", "downloading": "⬇️", "done": "✅",
        "error": "⚠️", "cancelled": "🚫",
    }

    def refresh_queue_ui() -> None:
        rows = []
        for item in queue_items:
            label = item["title"]
            if len(label) > 60:
                label = label[:57] + "…"
            text = f"{_QUEUE_ICONS.get(item['status'], '')} {label}"
            if item["status"] == "error" and item["error"]:
                text += f" — {item['error'][:70]}"
            controls = [ft.Text(text, size=12, expand=True)]
            if item["status"] == "pending":
                controls.extend([
                    ft.IconButton(
                        ft.Icons.ARROW_UPWARD, icon_size=16,
                        tooltip="Subir",
                        on_click=lambda _e, i=item:
                            _move_queue_item(i, -1),
                    ),
                    ft.IconButton(
                        ft.Icons.ARROW_DOWNWARD, icon_size=16,
                        tooltip="Bajar",
                        on_click=lambda _e, i=item:
                            _move_queue_item(i, 1),
                    ),
                    ft.IconButton(
                        ft.Icons.CLOSE, icon_size=16,
                        tooltip="Quitar",
                        on_click=lambda _e, i=item:
                            _remove_queue_item(i),
                    ),
                ])
            elif item["status"] == "downloading":
                controls.append(ft.IconButton(
                    ft.Icons.CANCEL, icon_size=16,
                    tooltip="Cancelar",
                    on_click=lambda _e, i=item:
                        _cancel_queue_item(i),
                ))
            rows.append(ft.Row(controls, spacing=2))
        queue_column.controls = rows
        done = sum(1 for i in queue_items if i["status"] == "done")
        bad = sum(
            1 for i in queue_items
            if i["status"] in ("error", "cancelled")
        )
        summary = (
            f"{done} hechas · {_queue_busy_count()} en la cola · "
            f"{bad} con problemas"
        )
        if queue_gate["mode"] == "paused":
            summary += " · ⏸ En pausa"
        elif (
            queue_gate["mode"] == "scheduled"
            and queue_gate["at"] is not None
        ):
            summary += (
                f" · 🕐 Programada para las {queue_gate['at']:%H:%M}"
            )
        queue_summary.value = summary
        paused = queue_gate["mode"] == "paused"
        pause_queue_button.text = (
            "Reanudar la cola" if paused else "Pausar la cola"
        )
        pause_queue_button.icon = (
            ft.Icons.PLAY_ARROW if paused else ft.Icons.PAUSE
        )
        page.update()

    def _move_queue_item(item: dict, delta: int) -> None:
        with queue_lock:
            if item not in queue_items:
                return
            idx = queue_items.index(item)
            target = idx + delta
            if (
                0 <= target < len(queue_items)
                and queue_items[target]["status"] == "pending"
            ):
                queue_items[idx], queue_items[target] = (
                    queue_items[target], queue_items[idx]
                )
        _persist_queue()
        refresh_queue_ui()

    def _remove_queue_item(item: dict) -> None:
        with queue_lock:
            if item["status"] == "pending" and item in queue_items:
                queue_items.remove(item)
        _persist_queue()
        refresh_queue_ui()

    def _cancel_queue_item(item: dict) -> None:
        item["cancel_event"].set()
        log(f"🚫 Cancelando: {item['title']}")
        page.update()

    def _toggle_pause(_event=None) -> None:
        if queue_gate["mode"] == "paused":
            queue_gate["mode"] = "open"
            log("▶️ Cola reanudada.")
            ensure_queue_engine()
        elif queue_gate["mode"] == "open":
            queue_gate["mode"] = "paused"
            log("⏸ Cola en pausa: lo que está bajando termina; "
                "lo demás espera.")
        refresh_queue_ui()

    pause_queue_button.on_click = _toggle_pause

    def _clear_queue(_event=None) -> None:
        with queue_lock:
            queue_items[:] = [
                i for i in queue_items if i["status"] == "downloading"
            ]
        _persist_queue()
        refresh_queue_ui()

    clear_queue_button.on_click = _clear_queue

    def _set_schedule(_event=None) -> None:
        raw = (schedule_field.value or "").strip()
        try:
            parts = raw.split(":")
            hour, minute = int(parts[0]), int(parts[1])
            now = datetime.now()
            at = now.replace(hour=hour, minute=minute, second=0,
                             microsecond=0)
            if at <= now:
                at += timedelta(days=1)
        except Exception:
            log("⚠️ Escribe la hora como HH:MM, por ejemplo 21:30.")
            return
        queue_gate["mode"] = "scheduled"
        queue_gate["at"] = at
        unschedule_button.visible = True
        log(f"🕐 La cola empezará sola a las {at:%H:%M} del "
            f"{at:%d/%m}. Deja la app abierta.")
        refresh_queue_ui()

    schedule_button.on_click = _set_schedule

    def _cancel_schedule(_event=None) -> None:
        queue_gate["mode"] = "paused"
        queue_gate["at"] = None
        unschedule_button.visible = False
        log("Programación cancelada: la cola queda en pausa; "
            "pulsa «Reanudar la cola» para empezar ya.")
        refresh_queue_ui()

    unschedule_button.on_click = _cancel_schedule

    def _scheduler_loop() -> None:
        while True:
            time.sleep(15)
            try:
                if (
                    queue_gate["mode"] == "scheduled"
                    and queue_gate["at"] is not None
                    and datetime.now() >= queue_gate["at"]
                ):
                    queue_gate["mode"] = "open"
                    queue_gate["at"] = None
                    unschedule_button.visible = False
                    log("🕐 Ha llegado la hora: empieza la cola "
                        "programada.")
                    ensure_queue_engine()
            except Exception:
                pass

    def _resume_saved_queue(_event=None) -> None:
        page.close(resume_queue_dialog)
        log("▶️ Retomando la cola guardada.")
        ensure_queue_engine()

    def _discard_saved_queue(_event=None) -> None:
        page.close(resume_queue_dialog)
        with queue_lock:
            queue_items[:] = [
                i for i in queue_items if i["status"] != "pending"
            ]
        save_queue([])
        log("Cola guardada descartada.")
        refresh_queue_ui()

    resume_queue_dialog = ft.AlertDialog(
        title=ft.Text("Cola sin terminar"),
        content=ft.Text(
            "La vez anterior quedó una cola con descargas sin "
            "hacer. ¿Quieres retomarla?"
        ),
        actions=[
            ft.TextButton("Descartar", on_click=_discard_saved_queue),
            ft.TextButton("Retomar", on_click=_resume_saved_queue),
        ],
    )

    # Importar lista .txt (Bloque 5): enlaces o nombres de
    # canciones, uno por línea, directos a la cola.
    import_picker = ft.FilePicker()
    page.overlay.append(import_picker)

    def _on_import_picked(event) -> None:
        files = [
            f.path
            for f in (getattr(event, "files", None) or [])
            if getattr(f, "path", None)
        ]
        if not files:
            return

        def worker() -> None:
            try:
                lines = Path(files[0]).read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
            except OSError as exc:
                log(f"⚠️ No se pudo leer el archivo: {exc}")
                return
            added = 0
            searched = 0
            for raw_line in lines:
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith(("http://", "https://")):
                    kind = classify_media_url(line)
                    enqueue_download(
                        line,
                        kind in ("youtube_playlist", "external"),
                    )
                    added += 1
                else:
                    try:
                        found = search_videos(line, limit=1)
                    except Exception:
                        found = []
                    if found:
                        enqueue_download(
                            found[0]["url"], False,
                            title=found[0]["title"],
                        )
                        searched += 1
                    else:
                        log(f"⚠️ Sin resultados para: {line}")
            log(f"📄 Importación terminada: {added} enlace(s) y "
                f"{searched} canción(es) buscada(s) en la cola.")

        threading.Thread(target=worker, daemon=True).start()

    import_picker.on_result = _on_import_picked
    import_button = ft.TextButton(
        "Importar lista .txt",
        icon=ft.Icons.FILE_OPEN,
        on_click=lambda _e: import_picker.pick_files(
            allowed_extensions=["txt"]
        ),
    )

    queue_card_controls = [
        queue_summary,
        ft.Row([pause_queue_button, clear_queue_button]),
        ft.Row([import_button]),
        hint("El .txt puede traer enlaces (YouTube, SoundCloud, "
             "Bandcamp…) o nombres de canciones para buscarlos, "
             "uno por línea."),
        queue_column,
    ]
    # El paralelismo y el programador son ajustes técnicos: se
    # mudan a «Opciones avanzadas» (v2.0.3) y la tarjeta de la
    # cola se queda solo con la cola.
    parallel_block = [
        ft.Text("Descargas en paralelo", size=14,
                weight=ft.FontWeight.BOLD),
        ft.Row([parallel_dropdown]),
        hint("Con 2 o 3 a la vez se va más rápido, pero YouTube "
             "puede bloquear antes. Con un USB conectado, la cola "
             "va de una en una."),
    ]
    scheduler_block: list = []
    if not android_ui:
        scheduler_block = [
            ft.Text("Programador de descargas", size=14,
                    weight=ft.FontWeight.BOLD),
            ft.Row([schedule_field, schedule_button,
                    unschedule_button]),
            hint("Programa una hora y deja la app abierta: la "
                 "cola empezará sola a esa hora."),
        ]
    queue_card = ft.Container(
        content=ft.Column(
            [
                ft.Row([
                    ft.Icon(ft.Icons.QUEUE_MUSIC, color=GREEN),
                    ft.Text("Cola de descargas", size=16,
                            weight=ft.FontWeight.BOLD),
                ]),
                *queue_card_controls,
            ],
            spacing=10,
        ),
        bgcolor=CARD_BG,
        border=ft.border.all(1, CARD_BORDER),
        border_radius=14,
        padding=14,
    )

    # ------------------------------------------------------------------
    # Reproductor integrado (Bloque 4): mini-player con cola de la
    # biblioteca, aleatorio/repetir, vista previa en streaming de
    # 30 s, letras .lrc y temporizador de apagado.
    # ------------------------------------------------------------------
    player_state: dict = {
        "queue": [], "index": -1, "current": None, "title": "",
        "stream": False, "playing": False, "duration_ms": 0,
        "shuffle": False, "loop_mode": "off",
        "sleep_deadline": None, "sleep_after_track": False,
        "preview_token": 0,
        # v3.0.0: velocidad, volumen base (para el fundido del
        # temporizador) y seguimiento de escucha (estadísticas).
        "rate": 1.0, "base_volume": 1.0,
        "max_position_ms": 0, "lyrics_lines": [],
        "lyrics_active": -1,
    }
    # El control Audio NO se crea al arrancar: nace con la primera
    # reproducción (con su src ya puesto) y se retira de
    # page.overlay al terminar o limpiar, para que en Android nunca
    # exista un Audio sin fuente válida (franja roja de la v2.0.1).
    player_holder: dict = {"control": None}

    def _release_player() -> None:
        """Retira el control Audio del overlay y lo libera."""
        _flush_play_stats()
        control = player_holder["control"]
        player_holder["control"] = None
        if control is None:
            return
        for method in ("pause", "release"):
            try:
                getattr(control, method)()
            except Exception:
                pass
        try:
            page.overlay.remove(control)
        except Exception:
            pass
        player_state["playing"] = False
        page.update()

    def _ensure_player(src: str) -> bool:
        """Deja un Audio válido en page.overlay sonando esa fuente.

        Devuelve True si hay reproductor utilizable. Cualquier
        fallo del plugin se convierte en un aviso normal en el
        registro, jamás en una franja roja de Flutter.
        """
        if not src:
            return False
        control = player_holder["control"]
        if control is not None:
            try:
                control.src = src
                return True
            except Exception:
                _release_player()
        control = _create_audio_player(src)
        if isinstance(control, _NullAudioPlayer):
            log("⚠️ El reproductor no está disponible en este "
                "dispositivo.")
            return False
        control.on_state_changed = _on_player_state
        control.on_position_changed = _on_player_position
        control.on_duration_changed = _on_player_duration
        try:
            control.volume = (player_volume.value or 0) / 100
        except Exception:
            pass
        player_holder["control"] = control
        page.overlay.append(control)
        page.update()
        return True

    player_title = ft.Text(
        "Sin reproducción", size=13, weight=ft.FontWeight.BOLD
    )
    player_time = ft.Text("0:00 / 0:00", size=11)
    player_slider = ft.Slider(min=0, max=1000, value=0)
    player_play_button = ft.IconButton(
        ft.Icons.PLAY_ARROW, icon_size=32
    )
    player_volume = ft.Slider(min=0, max=100, value=100, width=110)
    shuffle_button = ft.IconButton(ft.Icons.SHUFFLE, icon_size=20)
    loop_button = ft.IconButton(ft.Icons.REPEAT, icon_size=20)
    sleep_dropdown = ft.Dropdown(
        label="Apagar en",
        value="0",
        width=140,
        options=[
            ft.dropdown.Option("0", "Sin límite"),
            ft.dropdown.Option("15", "15 min"),
            ft.dropdown.Option("30", "30 min"),
            ft.dropdown.Option("60", "60 min"),
        ],
    )
    lyrics_field = ft.TextField(
        label="Letra (formato .lrc: [mm:ss] por línea, o texto)",
        multiline=True, min_lines=8, max_lines=12,
    )
    lyrics_dialog = ft.AlertDialog(
        title=ft.Text("Letra de la canción"),
        content=ft.Column([lyrics_field], tight=True, width=360),
        actions=[
            ft.TextButton("Cerrar"),
            ft.TextButton("Guardar letra"),
        ],
    )
    lyrics_dialog.actions[0].on_click = (
        lambda _e: page.close(lyrics_dialog)
    )
    lyrics_dialog.actions[1].on_click = lambda _e: _save_lyrics()

    def _fmt_ms(ms) -> str:
        return format_duration((ms or 0) / 1000) or "0:00"

    def _player_refresh() -> None:
        player_title.value = (
            player_state["title"] or "Sin reproducción"
        )
        player_play_button.icon = (
            ft.Icons.PAUSE
            if player_state["playing"]
            else ft.Icons.PLAY_ARROW
        )
        shuffle_button.icon_color = (
            GREEN if player_state["shuffle"] else None
        )
        loop_button.icon = (
            ft.Icons.REPEAT_ONE
            if player_state["loop_mode"] == "one"
            else ft.Icons.REPEAT
        )
        loop_button.icon_color = (
            GREEN if player_state["loop_mode"] != "off" else None
        )
        _np_sync()
        page.update()

    def _play_current() -> None:
        """Arranca la reproducción al instante: play() y, si el
        plugin lo rechaza (control recién creado), resume() de
        respaldo. El Audio además nace con autoplay=True, así que
        entre las dos vías la canción suena sin un segundo toque."""
        control = player_holder["control"]
        if control is None:
            return
        # Velocidad de la vista Reproductor (v3.0.0): se aplica
        # en cada arranque; si el plugin no la soporta aquí, se
        # ignora en silencio.
        try:
            control.playback_rate = player_state.get("rate", 1.0)
        except Exception:
            pass
        try:
            control.play()
            player_state["playing"] = True
        except Exception:
            try:
                control.resume()
                player_state["playing"] = True
            except Exception:
                log("⚠️ El reproductor no pudo reproducir eso.")
                _release_player()
        _player_refresh()

    def _reset_player_progress() -> None:
        """Al cambiar de canción, la posición y la duración
        vuelven a cero: si se quedaba la duración de la canción
        anterior, el deslizador saltaba y se desincronizaba."""
        player_state["duration_ms"] = 0
        player_slider.value = 0
        player_time.value = "0:00 / 0:00"

    def play_library_file(path: str, keep_queue: bool = False) -> None:
        # La escucha anterior se anota antes de cambiar de
        # canción (estadísticas del Wrapped local, v3.0.0).
        _flush_play_stats()
        if keep_queue and path in player_state["queue"]:
            # Navegación dentro de la cola ya construida (la de
            # la vista Reproductor, una playlist o el mix): no se
            # reconstruye desde la biblioteca.
            player_state["index"] = player_state["queue"].index(
                path
            )
        else:
            entries = library_state.get("entries") or scan_library(
                state["folder"]
            )
            queue = [e["path"] for e in entries]
            if path not in queue:
                queue = [path]
            player_state["queue"] = queue
            player_state["index"] = queue.index(path)
        player_state["stream"] = False
        player_state["current"] = path
        tags = read_audio_tags(path)
        player_state["title"] = (
            tags.get("title") or Path(path).stem
        )
        _reset_player_progress()
        if not _ensure_player(path):
            return
        _play_current()
        _np_on_track_changed()

    def _play_queue_at(index: int) -> None:
        queue = player_state["queue"]
        if not queue:
            return
        index %= len(queue)
        play_library_file(queue[index], keep_queue=True)

    def play_next(path: str) -> None:
        """«Reproducir siguiente»: la canción entra justo
        después de la que suena (o abre la cola si no hay)."""
        queue = player_state["queue"]
        if path in queue:
            queue.remove(path)
        index = player_state["index"]
        queue.insert(index + 1 if index >= 0 else 0, path)
        player_state["queue"] = queue
        log(f"⏭ Será la siguiente: {Path(path).stem}")
        _np_sync()

    def add_to_queue(path: str) -> None:
        """«Añadir a la cola»: entra al final de la cola."""
        queue = player_state["queue"]
        queue.append(path)
        player_state["queue"] = queue
        log(f"➕ Añadida a la cola: {Path(path).stem}")
        _np_sync()

    def _next_track(auto: bool = False) -> None:
        queue = player_state["queue"]
        if not queue:
            return
        if player_state["shuffle"] and len(queue) > 1:
            import random as _random

            index = player_state["index"]
            while index == player_state["index"]:
                index = _random.randrange(len(queue))
            _play_queue_at(index)
            return
        next_index = player_state["index"] + 1
        if next_index >= len(queue):
            if player_state["loop_mode"] == "all" or not auto:
                _play_queue_at(0)
            else:
                # Fin de la cola: se limpia el reproductor para
                # no dejar ningún Audio parado en el overlay.
                player_state["playing"] = False
                _release_player()
                _player_refresh()
            return
        _play_queue_at(next_index)

    def _prev_track() -> None:
        _play_queue_at(player_state["index"] - 1)

    def _toggle_play(_event=None) -> None:
        control = player_holder["control"]
        if player_state["playing"]:
            if control is not None:
                try:
                    control.pause()
                except Exception:
                    pass
            player_state["playing"] = False
            _player_refresh()
        elif player_state["current"]:
            if control is not None:
                try:
                    control.resume()
                    player_state["playing"] = True
                except Exception:
                    _play_current()
            elif _ensure_player(player_state["current"]):
                _play_current()
            _player_refresh()
        elif player_state["stream"]:
            if control is not None:
                try:
                    control.resume()
                    player_state["playing"] = True
                except Exception:
                    pass
            _player_refresh()

    player_play_button.on_click = _toggle_play

    def _on_player_state(event) -> None:
        state_value = str(getattr(event, "state", "")).lower()
        if "playing" in state_value:
            player_state["playing"] = True
        elif "completed" in state_value:
            player_state["playing"] = False
            if not player_state["stream"]:
                _flush_play_stats(completed=True)
                if player_state["sleep_after_track"]:
                    # Temporizador «al acabar esta canción»:
                    # se para y se limpia, sin avanzar.
                    player_state["sleep_after_track"] = False
                    log("🌙 Temporizador: fin de la canción, "
                        "reproducción detenida.")
                    _release_player()
                    _player_refresh()
                    return
                if player_state["loop_mode"] == "one":
                    _play_queue_at(player_state["index"])
                    return
                _next_track(auto=True)
                return
            # La vista previa terminó sola: se limpia el control.
            player_state["stream"] = False
            _release_player()
        elif "paused" in state_value or "stopped" in state_value:
            player_state["playing"] = False
        _player_refresh()

    def _on_player_position(event) -> None:
        position = getattr(event, "position", 0) or 0
        duration = player_state["duration_ms"]
        if position > player_state["max_position_ms"]:
            player_state["max_position_ms"] = position
        if duration:
            player_slider.value = min(
                1000, position * 1000 / duration
            )
        player_time.value = (
            f"{_fmt_ms(position)} / {_fmt_ms(duration)}"
        )
        _np_on_position(position, duration)
        page.update()

    def _on_player_duration(event) -> None:
        player_state["duration_ms"] = (
            getattr(event, "duration", 0) or 0
        )
        page.update()

    def _on_seek_end(_event) -> None:
        control = player_holder["control"]
        duration = player_state["duration_ms"]
        if duration and control is not None:
            try:
                control.seek(
                    int(duration * (player_slider.value or 0) / 1000)
                )
            except Exception:
                pass

    player_slider.on_change_end = _on_seek_end

    def _on_volume_change(event) -> None:
        player_state["base_volume"] = (
            event.control.value or 0
        ) / 100
        control = player_holder["control"]
        if control is not None:
            try:
                control.volume = player_state["base_volume"]
            except Exception:
                pass

    player_volume.on_change = _on_volume_change

    def _toggle_shuffle(_event=None) -> None:
        player_state["shuffle"] = not player_state["shuffle"]
        _player_refresh()

    shuffle_button.on_click = _toggle_shuffle

    def _toggle_loop(_event=None) -> None:
        # v3.0.0: repetir tiene tres estados — No / Todo / Una —
        # y el botón los recorre en orden.
        modes = ("off", "all", "one")
        current = modes.index(player_state["loop_mode"])
        player_state["loop_mode"] = modes[(current + 1) % 3]
        labels = {
            "off": "🔁 Repetir: no",
            "all": "🔁 Repetir: todo",
            "one": "🔁 Repetir: esta canción",
        }
        log(labels[player_state["loop_mode"]])
        _player_refresh()

    loop_button.on_click = _toggle_loop

    def _flush_play_stats(completed: bool = False) -> None:
        """Anota la escucha que termina (si sonó ≥30 s o se
        completó) en las estadísticas del Wrapped local."""
        current = player_state.get("current")
        if not current or player_state.get("stream"):
            player_state["max_position_ms"] = 0
            return
        seconds = (player_state.get("max_position_ms") or 0) / 1000
        if completed or seconds >= 30:
            try:
                tags = read_audio_tags(current)
                library_store.record_play(
                    current,
                    player_state.get("title")
                    or Path(current).stem,
                    tags.get("artist", ""),
                    seconds,
                )
            except Exception:
                pass
        player_state["max_position_ms"] = 0

    def _on_sleep_change(_event) -> None:
        minutes = int(sleep_dropdown.value or 0)
        if minutes:
            player_state["sleep_deadline"] = (
                time.time() + minutes * 60
            )
            log(f"🌙 Temporizador: la reproducción se parará "
                f"en {minutes} minutos.")
        else:
            player_state["sleep_deadline"] = None
        page.update()

    sleep_dropdown.on_change = _on_sleep_change

    def _sleep_loop() -> None:
        # v3.0.0: fundido real — durante los últimos 15 s el
        # volumen baja en rampa hasta cero antes de pausar, y
        # luego se restaura para la próxima escucha.
        while True:
            time.sleep(1)
            deadline = player_state.get("sleep_deadline")
            if not deadline:
                continue
            remaining = deadline - time.time()
            control = player_holder["control"]
            if remaining > 15:
                continue
            if remaining > 0:
                if control is not None:
                    try:
                        control.volume = (
                            player_state["base_volume"]
                            * max(0.0, remaining / 15)
                        )
                    except Exception:
                        pass
                continue
            player_state["sleep_deadline"] = None
            sleep_dropdown.value = "0"
            if control is not None:
                try:
                    control.pause()
                except Exception:
                    pass
                try:
                    control.volume = player_state["base_volume"]
                except Exception:
                    pass
            player_state["playing"] = False
            log("🌙 Temporizador cumplido: reproducción "
                "detenida con fundido.")
            _player_refresh()

    threading.Thread(target=_sleep_loop, daemon=True).start()

    def play_stream_preview(item: dict) -> None:
        _flush_play_stats()
        player_state["preview_token"] += 1
        token = player_state["preview_token"]
        log(f"▶️ Preparando vista previa: {item['title']}…")

        def worker() -> None:
            stream_url = get_stream_url(item["url"])
            if not stream_url:
                log("⚠️ No se pudo obtener la vista previa "
                    "de esa canción.")
                return
            player_state["stream"] = True
            player_state["current"] = None
            player_state["title"] = (
                f"Vista previa: {item['title']}"
            )
            _reset_player_progress()
            if not _ensure_player(stream_url):
                player_state["stream"] = False
                return
            _play_current()
            _np_on_track_changed()

            def stop_preview() -> None:
                if player_state["preview_token"] == token \
                        and player_state["stream"]:
                    player_state["stream"] = False
                    _release_player()
                    log("⏱ Vista previa de 30 segundos "
                        "terminada. Descarga la canción para "
                        "escucharla entera.")
                    _player_refresh()

            timer = threading.Timer(30, stop_preview)
            timer.daemon = True
            timer.start()

        threading.Thread(target=worker, daemon=True).start()

    def _lyrics_path() -> Optional[Path]:
        current = player_state.get("current")
        if not current:
            return None
        return Path(current).with_suffix(".lrc")

    def _open_lyrics(_event=None) -> None:
        target = _lyrics_path()
        if target is None:
            log("🎤 Las letras son para canciones descargadas: "
                "reproduce una de tu biblioteca primero.")
            return
        lyrics_field.value = (
            target.read_text(encoding="utf-8", errors="replace")
            if target.is_file()
            else ""
        )
        page.open(lyrics_dialog)
        page.update()

    def _save_lyrics() -> None:
        target = _lyrics_path()
        page.close(lyrics_dialog)
        if target is None:
            return
        try:
            target.write_text(
                lyrics_field.value or "", encoding="utf-8"
            )
            log(f"🎤 Letra guardada junto a la canción: "
                f"{target.name}")
        except OSError as exc:
            log(f"⚠️ No se pudo guardar la letra: {exc}")
        page.update()

    player_card = ft.Container(
        content=ft.Column(
            [
                ft.Row([
                    ft.Icon(ft.Icons.HEADPHONES, color=GREEN),
                    player_title,
                ]),
                ft.Row([
                    ft.IconButton(
                        ft.Icons.SKIP_PREVIOUS,
                        on_click=lambda _e: _prev_track(),
                    ),
                    player_play_button,
                    ft.IconButton(
                        ft.Icons.SKIP_NEXT,
                        on_click=lambda _e: _next_track(),
                    ),
                    shuffle_button,
                    loop_button,
                    ft.IconButton(
                        ft.Icons.LYRICS,
                        tooltip="Letra (.lrc)",
                        on_click=_open_lyrics,
                    ),
                ]),
                ft.Row([player_slider, player_time]),
                ft.Row([
                    ft.Icon(ft.Icons.VOLUME_UP, size=18),
                    player_volume,
                    sleep_dropdown,
                ]),
            ],
            spacing=4,
        ),
        bgcolor=CARD_BG,
        border=ft.border.all(1, CARD_BORDER),
        border_radius=14,
        padding=14,
    )

    # ------------------------------------------------------------------
    # Reproductor completo (v3.0.0): vista «Reproduciendo ahora»
    # estilo Spotify/SoundCloud con carátula y fondo por color,
    # letras sincronizadas, playlists locales, cola editable,
    # marcadores, temporizador con fundido, mix local, Wrapped
    # y explorador. En PC es la 4ª pestaña; en el móvil, un
    # desplegable abierto tras la tarjeta del reproductor.
    # ------------------------------------------------------------------
    np_refs: dict = {}
    tabs_holder: dict = {"tabs": None}

    np_cover_image = ft.Image(
        width=250, height=250, border_radius=16,
        fit=ft.ImageFit.COVER, visible=False,
    )
    np_cover_placeholder = ft.Container(
        width=250, height=250, bgcolor="#1f2937",
        border_radius=16,
        content=ft.Icon(ft.Icons.MUSIC_NOTE, size=90, color=GREEN),
        alignment=ft.alignment.center,
    )
    np_cover_holder = ft.Container(
        content=np_cover_placeholder, alignment=ft.alignment.center
    )
    np_title = ft.Text(
        "Sin reproducción", size=20, weight=ft.FontWeight.BOLD,
        text_align=ft.TextAlign.CENTER,
    )
    np_artist = ft.Text(
        "", size=14, text_align=ft.TextAlign.CENTER,
    )
    np_album = ft.Text(
        "", size=12, text_align=ft.TextAlign.CENTER,
    )
    np_badge = ft.Text("", size=11, color=GREEN)
    np_slider = ft.Slider(min=0, max=1000, value=0)
    np_time = ft.Text("0:00 / 0:00", size=11)
    np_play_button = ft.IconButton(
        ft.Icons.PLAY_CIRCLE, icon_size=64,
    )
    np_prev_button = ft.IconButton(
        ft.Icons.SKIP_PREVIOUS, icon_size=36,
        on_click=lambda _e: _prev_track(),
    )
    np_next_button = ft.IconButton(
        ft.Icons.SKIP_NEXT, icon_size=36,
        on_click=lambda _e: _next_track(),
    )
    np_shuffle_button = ft.IconButton(
        ft.Icons.SHUFFLE, icon_size=24, on_click=_toggle_shuffle,
    )
    np_repeat_button = ft.IconButton(
        ft.Icons.REPEAT, icon_size=24, on_click=_toggle_loop,
        tooltip="Repetir: no",
    )
    np_fav_button = ft.IconButton(
        ft.Icons.FAVORITE_BORDER, icon_size=24,
    )
    np_speed_dropdown = ft.Dropdown(
        label="Velocidad",
        value="1.0",
        width=120,
        options=[
            ft.dropdown.Option(v, f"×{v}")
            for v in ("0.75", "0.85", "1.0", "1.15", "1.25", "1.5")
        ],
    )
    np_sleep_dropdown = ft.Dropdown(
        label="Apagar en",
        value="0",
        width=170,
        options=[
            ft.dropdown.Option("0", "Sin límite"),
            ft.dropdown.Option("15", "15 min"),
            ft.dropdown.Option("30", "30 min"),
            ft.dropdown.Option("45", "45 min"),
            ft.dropdown.Option("60", "60 min"),
            ft.dropdown.Option("track", "Al acabar esta canción"),
        ],
    )
    np_lyrics_list = ft.ListView(height=240, spacing=2)
    np_lyrics_fetch_button = ft.ElevatedButton(
        "🎤 Buscar la letra sincronizada en línea",
        visible=False,
    )
    np_bookmarks_column = ft.Column(spacing=2)
    np_bookmark_button = ft.ElevatedButton(
        "＋ Marcador en este momento",
        icon=ft.Icons.BOOKMARK_ADD,
    )

    def _np_seek(ms: float) -> None:
        control = player_holder["control"]
        if control is not None:
            try:
                control.seek(int(ms))
            except Exception:
                pass

    def _np_on_speed_change(event) -> None:
        try:
            rate = float(event.control.value or 1.0)
        except (TypeError, ValueError):
            rate = 1.0
        player_state["rate"] = rate
        control = player_holder["control"]
        if control is not None:
            try:
                control.playback_rate = rate
            except Exception:
                if not player_state.get("rate_warned"):
                    player_state["rate_warned"] = True
                    log("ℹ️ Este dispositivo no permite cambiar "
                        "la velocidad de reproducción.")
        page.update()

    np_speed_dropdown.on_change = _np_on_speed_change

    def _np_on_sleep_change(event) -> None:
        value = event.control.value or "0"
        if value == "track":
            player_state["sleep_after_track"] = True
            player_state["sleep_deadline"] = None
            log("🌙 Temporizador: se parará al acabar esta "
                "canción.")
        elif value != "0":
            minutes = int(value)
            player_state["sleep_after_track"] = False
            player_state["sleep_deadline"] = (
                time.time() + minutes * 60
            )
            log(f"🌙 Temporizador: fundido y parada en "
                f"{minutes} minutos.")
        else:
            player_state["sleep_after_track"] = False
            player_state["sleep_deadline"] = None
        page.update()

    np_sleep_dropdown.on_change = _np_on_sleep_change
    np_play_button.on_click = _toggle_play

    def _np_toggle_fav(_event=None) -> None:
        current = player_state.get("current")
        if not current:
            return
        toggle_favorite(current)
        _np_sync()
        refresh_library()

    np_fav_button.on_click = _np_toggle_fav

    def _np_load_lyrics() -> None:
        """Carga el .lrc de la canción actual en el panel
        karaoke (o deja el botón de buscarla en línea)."""
        player_state["lyrics_lines"] = []
        player_state["lyrics_active"] = -1
        np_lyrics_list.controls = []
        current = player_state.get("current")
        lines: list = []
        if current and not player_state.get("stream"):
            try:
                lines = lrc_lib.load_lyrics_for(current)
            except Exception:
                lines = []
        player_state["lyrics_lines"] = lines
        np_lyrics_fetch_button.visible = bool(
            current and not lines
            and not player_state.get("stream")
        )
        if lines:
            rows = []
            for index, (_ms, text) in enumerate(lines):
                label = ft.Text(
                    text or "♪", size=13, key=str(index),
                )
                rows.append(ft.Container(
                    content=label,
                    key=str(index),
                    padding=ft.padding.symmetric(
                        horizontal=8, vertical=3
                    ),
                    border_radius=8,
                    on_click=lambda _e, i=index: _np_seek(
                        lines[i][0]
                    ),
                ))
            np_lyrics_list.controls = rows
        else:
            np_lyrics_list.controls = [ft.Text(
                "Sin letra sincronizada para esta canción.",
                size=12,
            )]
        page.update()

    def _np_fetch_lyrics(_event=None) -> None:
        current = player_state.get("current")
        if not current:
            return
        log("🎤 Buscando la letra sincronizada en línea…")

        def worker() -> None:
            try:
                import urllib.parse
                import urllib.request

                tags = read_audio_tags(current)
                title = tags.get("title") or Path(current).stem
                artist = tags.get("artist") or ""
                params = urllib.parse.urlencode({
                    "track_name": title, "artist_name": artist,
                })
                request = urllib.request.Request(
                    f"https://lrclib.net/api/get?{params}",
                    headers={"User-Agent": "TubeAudio/3.0"},
                )
                with urllib.request.urlopen(
                    request, timeout=12
                ) as response:
                    data = json.loads(
                        response.read().decode("utf-8")
                    )
                synced = data.get("syncedLyrics")
                if synced:
                    Path(current).with_suffix(".lrc").write_text(
                        synced, encoding="utf-8"
                    )
                    log("🎤 Letra encontrada y guardada junto "
                        "a la canción.")
                    _np_load_lyrics()
                else:
                    log("🎤 No hay letra sincronizada en línea "
                        "para esta canción.")
            except Exception:
                log("🎤 No se pudo buscar la letra "
                    "(¿sin conexión?).")

        threading.Thread(target=worker, daemon=True).start()

    np_lyrics_fetch_button.on_click = _np_fetch_lyrics

    def _np_style_lyrics(active: int) -> None:
        for index, row in enumerate(np_lyrics_list.controls):
            label = getattr(row, "content", None)
            if not isinstance(label, ft.Text):
                continue
            if index == active:
                label.color = GREEN
                label.size = 16
                label.weight = ft.FontWeight.BOLD
                row.bgcolor = SELECTED_BG
            else:
                label.color = None
                label.size = 13
                label.weight = None
                row.bgcolor = None
        if 0 <= active < len(np_lyrics_list.controls):
            try:
                np_lyrics_list.scroll_to(
                    key=str(active), duration=400
                )
            except Exception:
                pass

    def _np_on_position(position: int, duration: int) -> None:
        if not np_refs.get("ready"):
            return
        if duration:
            np_slider.value = min(
                1000, position * 1000 / duration
            )
        np_time.value = (
            f"{_fmt_ms(position)} / {_fmt_ms(duration)}"
        )
        lines = player_state.get("lyrics_lines") or []
        if lines:
            active = lrc_lib.active_line_index(lines, position)
            if active != player_state.get("lyrics_active"):
                player_state["lyrics_active"] = active
                _np_style_lyrics(active)

    def _np_on_seek_end(_event) -> None:
        duration = player_state["duration_ms"]
        if duration:
            _np_seek(duration * (np_slider.value or 0) / 1000)

    np_slider.on_change_end = _np_on_seek_end

    def _np_refresh_bookmarks() -> None:
        current = player_state.get("current")
        rows = []
        if current and not player_state.get("stream"):
            try:
                marks = library_store.get_bookmarks(current)
            except Exception:
                marks = []
            for index, mark in enumerate(marks):
                label = _fmt_ms(int(mark["t"] * 1000))
                text = f"🔖 {label}"
                if mark["note"]:
                    text += f" — {mark['note']}"
                rows.append(ft.Row(
                    [
                        ft.TextButton(
                            text,
                            on_click=lambda _e, t=mark["t"]:
                                _np_seek(t * 1000),
                        ),
                        ft.IconButton(
                            ft.Icons.DELETE_OUTLINE, icon_size=16,
                            tooltip="Quitar marcador",
                            on_click=lambda _e, i=index:
                                _np_remove_bookmark(i),
                        ),
                    ],
                    spacing=0,
                ))
        np_bookmarks_column.controls = rows
        page.update()

    def _np_remove_bookmark(index: int) -> None:
        current = player_state.get("current")
        if current:
            library_store.remove_bookmark(current, index)
            _np_refresh_bookmarks()

    np_bookmark_note = ft.TextField(
        label="Nota del marcador (opcional)",
        hint_text="Ej.: el estribillo, el drop…",
    )
    np_bookmark_time = ft.Text("")
    bookmark_dialog = ft.AlertDialog(
        title=ft.Text("Nuevo marcador"),
        content=ft.Column(
            [np_bookmark_time, np_bookmark_note],
            tight=True, width=320,
        ),
        actions=[
            ft.TextButton("Cancelar"),
            ft.ElevatedButton("Guardar marcador"),
        ],
    )

    def _np_open_bookmark(_event=None) -> None:
        current = player_state.get("current")
        if not current or player_state.get("stream"):
            log("🔖 Los marcadores son para canciones de tu "
                "biblioteca.")
            return
        position = int(
            (np_slider.value or 0)
            * (player_state["duration_ms"] or 0) / 1000
        )
        np_bookmark_time.value = (
            f"En el segundo {_fmt_ms(position)} de "
            f"«{player_state.get('title') or Path(current).stem}»"
        )
        np_bookmark_note.value = ""
        page.open(bookmark_dialog)

    def _np_save_bookmark(_event=None) -> None:
        current = player_state.get("current")
        page.close(bookmark_dialog)
        if not current:
            return
        position_ms = int(
            (np_slider.value or 0)
            * (player_state["duration_ms"] or 0) / 1000
        )
        library_store.add_bookmark(
            current, position_ms / 1000,
            np_bookmark_note.value or "",
        )
        log(f"🔖 Marcador guardado en "
            f"{_fmt_ms(position_ms)}.")
        _np_refresh_bookmarks()

    bookmark_dialog.actions[0].on_click = (
        lambda _e: page.close(bookmark_dialog)
    )
    bookmark_dialog.actions[1].on_click = _np_save_bookmark
    np_bookmark_button.on_click = _np_open_bookmark

    # --- Explorador de la pestaña Reproductor -------------------
    explorer_state: dict = {"filter": "all", "query": ""}
    explorer_column = ft.Column(spacing=2)
    explorer_search = ft.TextField(
        label="Buscar en tu biblioteca",
        hint_text="Título, artista o álbum…",
        prefix_icon=ft.Icons.SEARCH,
    )
    explorer_chips = ft.Row(wrap=True, spacing=4)
    _EXPLORER_FILTERS = (
        ("all", "Todas"),
        ("fav", "♥ Favoritas"),
        ("playlists", "Playlists"),
        ("recent", "Recientes"),
        ("top", "Más escuchadas"),
        ("artist", "Por artista"),
    )

    def _entry_for_path(path: str) -> dict:
        for entry in library_state.get("entries") or []:
            if entry["path"] == path:
                return entry
        tags = read_audio_tags(path)
        return {
            "path": path,
            "title": tags.get("title") or Path(path).stem,
            "artist": tags.get("artist", ""),
            "album": tags.get("album", ""),
            "size": 0,
        }

    def _explorer_row(entry: dict, playlist_id: str = None):
        path = entry["path"]
        is_fav = path in set(load_favorites())
        subtitle = entry.get("artist") or "Artista desconocido"
        if entry.get("album"):
            subtitle += f" · {entry['album']}"
        buttons = [
            ft.IconButton(
                ft.Icons.PLAY_CIRCLE, icon_size=22,
                tooltip="Escuchar",
                on_click=lambda _e, p=path: play_library_file(p),
            ),
            ft.Column(
                [ft.Text(entry["title"], size=13),
                 ft.Text(subtitle, size=11)],
                expand=True, spacing=0,
            ),
            ft.IconButton(
                ft.Icons.FAVORITE if is_fav
                else ft.Icons.FAVORITE_BORDER,
                icon_size=19, tooltip="Favorita",
                on_click=lambda _e, p=path: _explorer_toggle_fav(p),
            ),
            ft.IconButton(
                ft.Icons.PLAYLIST_PLAY, icon_size=19,
                tooltip="Reproducir siguiente",
                on_click=lambda _e, p=path: play_next(p),
            ),
            ft.IconButton(
                ft.Icons.QUEUE_MUSIC, icon_size=19,
                tooltip="Añadir a la cola",
                on_click=lambda _e, p=path: add_to_queue(p),
            ),
        ]
        if playlist_id:
            buttons.append(ft.IconButton(
                ft.Icons.DELETE_OUTLINE, icon_size=18,
                tooltip="Quitar de la playlist",
                on_click=lambda _e, pl=playlist_id, p=path:
                    _playlist_remove(pl, p),
            ))
        else:
            buttons.append(ft.IconButton(
                ft.Icons.PLAYLIST_ADD, icon_size=19,
                tooltip="Añadir a una playlist",
                on_click=lambda _e, p=path:
                    _open_add_to_playlist(p),
            ))
        return ft.Row(buttons, spacing=0)

    def _explorer_toggle_fav(path: str) -> None:
        toggle_favorite(path)
        _refresh_explorer()
        _np_sync()
        refresh_library()

    def _refresh_explorer() -> None:
        # Chips de filtro.
        explorer_chips.controls = [
            ft.TextButton(
                ("● " if explorer_state["filter"] == key else "")
                + label,
                on_click=lambda _e, k=key: _explorer_set_filter(k),
            )
            for key, label in _EXPLORER_FILTERS
        ]
        mode = explorer_state["filter"]
        query = explorer_state["query"].casefold().strip()
        rows: list = []
        if mode == "playlists":
            for playlist in library_store.list_playlists():
                rows.append(ft.Row(
                    [
                        ft.Icon(
                            ft.Icons.PLAYLIST_PLAY, color=GREEN
                        ),
                        ft.Text(
                            f"{playlist['name']} "
                            f"({len(playlist['tracks'])})",
                            size=14, weight=ft.FontWeight.BOLD,
                            expand=True,
                        ),
                        ft.IconButton(
                            ft.Icons.PLAY_ARROW, icon_size=22,
                            tooltip="Reproducir la playlist",
                            on_click=lambda _e, pl=playlist:
                                _play_playlist(pl),
                        ),
                    ],
                    spacing=4,
                ))
                for track in playlist["tracks"]:
                    rows.append(_explorer_row(
                        _entry_for_path(track),
                        playlist_id=playlist["id"],
                    ))
            if not rows:
                rows.append(ft.Text(
                    "Aún no tienes playlists: crea una abajo.",
                    size=12,
                ))
            explorer_column.controls = rows
            page.update()
            return
        entries = list(
            library_state.get("entries")
            or scan_library(state["folder"])
        )
        if query:
            entries = [
                e for e in entries
                if query in e["title"].casefold()
                or query in (e.get("artist") or "").casefold()
                or query in (e.get("album") or "").casefold()
            ]
        if mode == "fav":
            favorites = set(load_favorites())
            entries = [
                e for e in entries if e["path"] in favorites
            ]
        elif mode == "recent":
            def _mtime(entry):
                try:
                    return Path(entry["path"]).stat().st_mtime
                except OSError:
                    return 0

            entries.sort(key=_mtime, reverse=True)
        elif mode == "top":
            counts = library_store.play_counts()
            entries.sort(
                key=lambda e: -counts.get(e["path"], 0)
            )
        if mode == "artist":
            entries.sort(
                key=lambda e: (
                    (e.get("artist") or "~~~").casefold(),
                    e["title"].casefold(),
                )
            )
            last_artist = None
            for entry in entries[:80]:
                artist = entry.get("artist") or "Sin artista"
                if artist != last_artist:
                    rows.append(ft.Text(
                        f"🎤 {artist}", size=13,
                        weight=ft.FontWeight.BOLD,
                    ))
                    last_artist = artist
                rows.append(_explorer_row(entry))
        else:
            rows = [_explorer_row(e) for e in entries[:80]]
        if not entries:
            rows.append(ft.Text(
                "Nada por aquí con ese filtro.", size=12,
            ))
        elif len(entries) > 80:
            rows.append(ft.Text(
                f"…y {len(entries) - 80} más.", size=11,
            ))
        explorer_column.controls = rows
        page.update()

    def _explorer_set_filter(key: str) -> None:
        explorer_state["filter"] = key
        _refresh_explorer()

    def _explorer_on_search(event) -> None:
        explorer_state["query"] = event.control.value or ""
        _refresh_explorer()

    explorer_search.on_change = _explorer_on_search

    def _play_playlist(playlist: dict) -> None:
        tracks = [
            t for t in playlist["tracks"] if Path(t).is_file()
        ]
        if not tracks:
            log("📋 Esa playlist no tiene canciones disponibles.")
            return
        player_state["queue"] = tracks
        log(f"📋 Reproduciendo «{playlist['name']}» "
            f"({len(tracks)} canciones).")
        _play_queue_at(0)

    def _playlist_remove(playlist_id: str, path: str) -> None:
        library_store.remove_from_playlist(playlist_id, path)
        _refresh_explorer()
        _refresh_playlists_view()

    # --- Playlists locales --------------------------------------
    playlists_column = ft.Column(spacing=2)
    playlist_name_field = ft.TextField(
        label="Nombre de la playlist",
    )
    playlist_dialog_state: dict = {"mode": "create", "id": None}
    playlist_dialog = ft.AlertDialog(
        title=ft.Text("Playlist"),
        content=playlist_name_field,
        actions=[
            ft.TextButton("Cancelar"),
            ft.ElevatedButton("Guardar"),
        ],
    )

    def _open_playlist_dialog(
        mode: str, playlist_id: str = None, current: str = ""
    ) -> None:
        playlist_name_field.visible = True
        playlist_dialog_state.update(
            {"mode": mode, "id": playlist_id}
        )
        playlist_dialog.title = ft.Text({
            "create": "Nueva playlist",
            "rename": "Renombrar playlist",
            "save_queue": "Guardar la cola como playlist",
        }[mode])
        playlist_name_field.value = current
        page.open(playlist_dialog)

    def _save_playlist_dialog(_event=None) -> None:
        name = (playlist_name_field.value or "").strip()
        mode = playlist_dialog_state["mode"]
        try:
            if mode == "create":
                playlist = library_store.create_playlist(
                    name or "Nueva playlist"
                )
                log(f"📋 Playlist «{playlist['name']}» creada.")
            elif mode == "rename" and playlist_dialog_state["id"]:
                library_store.rename_playlist(
                    playlist_dialog_state["id"], name
                )
            elif mode == "save_queue":
                playlist = library_store.create_playlist(
                    library_store.unique_playlist_name(
                        name or "Mi mezcla"
                    )
                )
                for track in player_state["queue"]:
                    library_store.add_to_playlist(
                        playlist["id"], track
                    )
                log(f"📋 Cola guardada como "
                    f"«{playlist['name']}».")
            else:
                return
        except ValueError as exc:
            # Nombre duplicado: aviso claro y no se crea nada.
            page.close(playlist_dialog)
            _warn_playlist(str(exc))
            return
        page.close(playlist_dialog)
        _refresh_playlists_view()
        if explorer_state["filter"] == "playlists":
            _refresh_explorer()

    playlist_dialog.actions[0].on_click = (
        lambda _e: page.close(playlist_dialog)
    )
    playlist_dialog.actions[1].on_click = _save_playlist_dialog

    # Aviso claro cuando el nombre ya existe (v3.0.1).
    playlist_warn_text = ft.Text("")
    playlist_warn_dialog = ft.AlertDialog(
        title=ft.Text("Ese nombre ya existe"),
        content=playlist_warn_text,
        actions=[ft.TextButton("Entendido")],
    )
    playlist_warn_dialog.actions[0].on_click = (
        lambda _e: page.close(playlist_warn_dialog)
    )

    def _warn_playlist(message: str) -> None:
        playlist_warn_text.value = message
        log(f"⚠️ {message}")
        page.open(playlist_warn_dialog)

    add_to_playlist_state: dict = {"path": None}
    add_to_playlist_column = ft.Column(spacing=2, tight=True)
    add_to_playlist_dialog = ft.AlertDialog(
        title=ft.Text("Añadir a una playlist"),
        content=add_to_playlist_column,
        actions=[ft.TextButton("Cerrar")],
    )
    add_to_playlist_dialog.actions[0].on_click = (
        lambda _e: page.close(add_to_playlist_dialog)
    )

    def _open_add_to_playlist(path: str) -> None:
        add_to_playlist_state["path"] = path
        buttons = []
        for playlist in library_store.list_playlists():
            buttons.append(ft.TextButton(
                f"📋 {playlist['name']} "
                f"({len(playlist['tracks'])})",
                on_click=lambda _e, pl=playlist:
                    _add_to_playlist_chosen(pl),
            ))
        buttons.append(ft.TextButton(
            "＋ Nueva playlist con esta canción",
            on_click=lambda _e: _add_to_new_playlist(),
        ))
        add_to_playlist_column.controls = buttons
        page.open(add_to_playlist_dialog)

    def _add_to_playlist_chosen(playlist: dict) -> None:
        path = add_to_playlist_state.get("path")
        page.close(add_to_playlist_dialog)
        if path:
            library_store.add_to_playlist(playlist["id"], path)
            log(f"📋 Añadida a «{playlist['name']}».")
            _refresh_playlists_view()

    def _add_to_new_playlist() -> None:
        path = add_to_playlist_state.get("path")
        page.close(add_to_playlist_dialog)
        playlist = library_store.create_playlist(
            library_store.unique_playlist_name("Nueva playlist")
        )
        if path:
            library_store.add_to_playlist(playlist["id"], path)
        log(f"📋 Playlist «{playlist['name']}» creada con la "
            "canción.")
        _refresh_playlists_view()

    def _ask_delete_playlist(playlist: dict) -> None:
        playlist_dialog_state.update(
            {"mode": "delete", "id": playlist["id"]}
        )
        playlist_dialog.title = ft.Text(
            f"¿Borrar «{playlist['name']}»?"
        )
        playlist_name_field.value = ""
        playlist_name_field.visible = False
        page.open(playlist_dialog)

    def _refresh_playlists_view() -> None:
        rows = [ft.ElevatedButton(
            "＋ Nueva playlist",
            icon=ft.Icons.PLAYLIST_ADD,
            on_click=lambda _e: _open_playlist_dialog("create"),
        )]
        for playlist in library_store.list_playlists():
            rows.append(ft.Row(
                [
                    ft.IconButton(
                        ft.Icons.PLAY_ARROW, icon_size=22,
                        tooltip="Reproducir",
                        on_click=lambda _e, pl=playlist:
                            _play_playlist(pl),
                    ),
                    ft.Text(
                        f"{playlist['name']} "
                        f"({len(playlist['tracks'])})",
                        size=13, expand=True,
                    ),
                    ft.IconButton(
                        ft.Icons.QUEUE_MUSIC, icon_size=18,
                        tooltip="Añadir toda a la cola",
                        on_click=lambda _e, pl=playlist: [
                            add_to_queue(t) for t in pl["tracks"]
                        ],
                    ),
                    ft.IconButton(
                        ft.Icons.EDIT, icon_size=17,
                        tooltip="Renombrar",
                        on_click=lambda _e, pl=playlist:
                            _open_playlist_dialog(
                                "rename", pl["id"], pl["name"]
                            ),
                    ),
                    ft.IconButton(
                        ft.Icons.DELETE_OUTLINE, icon_size=17,
                        tooltip="Borrar playlist",
                        on_click=lambda _e, pl=playlist:
                            _ask_delete_playlist(pl),
                    ),
                ],
                spacing=0,
            ))
        playlists_column.controls = rows
        page.update()

    # El diálogo de playlist también confirma el borrado.
    def _playlist_dialog_save_router(_event=None) -> None:
        if playlist_dialog_state["mode"] == "delete":
            page.close(playlist_dialog)
            playlist_name_field.visible = True
            library_store.delete_playlist(
                playlist_dialog_state["id"]
            )
            log("📋 Playlist borrada.")
            _refresh_playlists_view()
            if explorer_state["filter"] == "playlists":
                _refresh_explorer()
            return
        playlist_name_field.visible = True
        _save_playlist_dialog()

    playlist_dialog.actions[1].on_click = (
        _playlist_dialog_save_router
    )

    # --- Cola editable ------------------------------------------
    np_queue_column = ft.Column(spacing=2)

    def _refresh_np_queue() -> None:
        rows = []
        queue = player_state["queue"]
        for index, path in enumerate(queue[:60]):
            is_current = index == player_state["index"]
            rows.append(ft.Row(
                [
                    ft.Text(
                        "▶" if is_current else f"{index + 1}",
                        size=12, width=24,
                        color=GREEN if is_current else None,
                    ),
                    ft.Text(
                        Path(path).stem, size=12, expand=True,
                    ),
                    ft.IconButton(
                        ft.Icons.ARROW_UPWARD, icon_size=15,
                        tooltip="Subir",
                        on_click=lambda _e, i=index:
                            _np_queue_move(i, -1),
                    ),
                    ft.IconButton(
                        ft.Icons.ARROW_DOWNWARD, icon_size=15,
                        tooltip="Bajar",
                        on_click=lambda _e, i=index:
                            _np_queue_move(i, 1),
                    ),
                    ft.IconButton(
                        ft.Icons.DELETE_OUTLINE, icon_size=15,
                        tooltip="Quitar de la cola",
                        on_click=lambda _e, i=index:
                            _np_queue_remove(i),
                    ),
                ],
                spacing=0,
            ))
        if not queue:
            rows.append(ft.Text(
                "La cola está vacía: reproduce algo o usa "
                "«Añadir a la cola».", size=12,
            ))
        np_queue_column.controls = rows

    def _np_queue_move(index: int, delta: int) -> None:
        queue = player_state["queue"]
        target = index + delta
        if 0 <= index < len(queue) and 0 <= target < len(queue):
            queue[index], queue[target] = (
                queue[target], queue[index]
            )
            if player_state["index"] == index:
                player_state["index"] = target
            elif player_state["index"] == target:
                player_state["index"] = index
            _refresh_np_queue()
            page.update()

    def _np_queue_remove(index: int) -> None:
        queue = player_state["queue"]
        if 0 <= index < len(queue):
            queue.pop(index)
            if index < player_state["index"]:
                player_state["index"] -= 1
            _refresh_np_queue()
            page.update()

    def _np_queue_clear(_event=None) -> None:
        current = player_state.get("current")
        if current and player_state["playing"]:
            player_state["queue"] = [current]
            player_state["index"] = 0
        else:
            player_state["queue"] = []
            player_state["index"] = -1
        _refresh_np_queue()
        page.update()

    # --- Wrapped local ------------------------------------------
    wrapped_text = ft.Text("", size=13, selectable=True)

    def _refresh_wrapped() -> None:
        try:
            data = library_store.wrapped(
                downloads_total=len(load_history())
            )
        except Exception:
            data = {}
        lines = [
            f"⏱ {data.get('total_minutes', 0)} minutos "
            f"escuchados · {data.get('total_plays', 0)} "
            f"reproducciones · {data.get('total_downloads', 0)} "
            "descargas",
            "",
            "🏆 Tus canciones top:",
        ]
        top_songs = data.get("top_songs") or []
        if top_songs:
            for i, song in enumerate(top_songs, start=1):
                artist = (
                    f" — {song['artist']}" if song["artist"] else ""
                )
                lines.append(
                    f"{i}. {song['title']}{artist} "
                    f"(×{song['count']})"
                )
        else:
            lines.append(
                "Todavía nada: escucha una canción más de "
                "30 segundos y aparecerá aquí."
            )
        lines.append("")
        lines.append("🎤 Tus artistas top:")
        top_artists = data.get("top_artists") or []
        if top_artists:
            for i, artist in enumerate(top_artists, start=1):
                lines.append(
                    f"{i}. {artist['artist']} "
                    f"(×{artist['count']})"
                )
        else:
            lines.append("Sin datos todavía.")
        wrapped_text.value = "\n".join(lines)
        page.update()

    # --- Radio / Mix local ---------------------------------------
    def _start_radio_mix(_event=None) -> None:
        import random as _random

        entries = list(
            library_state.get("entries")
            or scan_library(state["folder"])
        )
        if not entries:
            log("📻 No hay canciones en la biblioteca para "
                "el mix.")
            return
        favorites = set(load_favorites())
        last = library_store.last_played_map()
        tiers: dict = {0: [], 1: [], 2: []}
        for entry in entries:
            path = entry["path"]
            if path in favorites:
                tiers[0].append(path)
            elif path not in last:
                tiers[1].append(path)
            else:
                tiers[2].append(path)
        tiers[2].sort(key=lambda p: last.get(p, 0))
        mix: list = []
        for tier in (tiers[0], tiers[1], tiers[2]):
            _random.shuffle(tier)
            mix.extend(tier)
        player_state["queue"] = mix
        log(f"📻 Mix local listo: {len(mix)} canciones "
            "(favoritas y olvidadas primero).")
        _play_queue_at(0)

    # --- Sincronización de la vista ------------------------------
    def _darken(hex_color: str, factor: float) -> str:
        try:
            value = hex_color.lstrip("#")
            r, g, b = (
                int(value[i:i + 2], 16) for i in (0, 2, 4)
            )
            return "#{:02x}{:02x}{:02x}".format(
                int(r * factor), int(g * factor), int(b * factor)
            )
        except Exception:
            return "#1f2937"

    def _np_badge_text() -> str:
        current = player_state.get("current")
        if not current:
            return ""
        ext = Path(current).suffix.lstrip(".").upper()
        duration = player_state.get("duration_ms") or 0
        if duration:
            try:
                size = Path(current).stat().st_size
                kbps = size * 8 / (duration / 1000) / 1000
                return f"{ext} · {kbps:.0f} kbps"
            except OSError:
                pass
        return ext

    def _np_sync() -> None:
        if not np_refs.get("ready"):
            return
        np_play_button.icon = (
            ft.Icons.PAUSE_CIRCLE
            if player_state["playing"]
            else ft.Icons.PLAY_CIRCLE
        )
        np_shuffle_button.icon_color = (
            GREEN if player_state["shuffle"] else None
        )
        mode = player_state["loop_mode"]
        np_repeat_button.icon = (
            ft.Icons.REPEAT_ONE if mode == "one"
            else ft.Icons.REPEAT
        )
        np_repeat_button.icon_color = (
            GREEN if mode != "off" else None
        )
        np_repeat_button.tooltip = {
            "off": "Repetir: no",
            "all": "Repetir: todo",
            "one": "Repetir: esta canción",
        }[mode]
        current = player_state.get("current")
        np_fav_button.icon = (
            ft.Icons.FAVORITE
            if current and current in set(load_favorites())
            else ft.Icons.FAVORITE_BORDER
        )
        if current or player_state.get("stream") \
                or player_state["playing"]:
            if getattr(page, "bottom_appbar", None) is None:
                page.bottom_appbar = minibar_bar
            minibar_title.value = (
                player_state.get("title") or "Sin reproducción"
            )
            minibar_play.icon = (
                ft.Icons.PAUSE
                if player_state["playing"]
                else ft.Icons.PLAY_ARROW
            )
        _refresh_np_queue()

    def _np_on_track_changed() -> None:
        if not np_refs.get("ready"):
            return
        import base64

        current = player_state.get("current")
        stream = player_state.get("stream")
        gradient_top = _darken(GREEN, 0.45)
        if current and not stream:
            tags = read_audio_tags(current)
            np_title.value = (
                tags.get("title")
                or player_state.get("title")
                or Path(current).stem
            )
            np_artist.value = (
                tags.get("artist") or "Artista desconocido"
            )
            np_album.value = tags.get("album") or ""
            np_badge.value = _np_badge_text()
            cover = None
            color = None
            try:
                cover = cover_art.extract_cover_bytes(current)
                if cover:
                    color = cover_art.dominant_color(cover)
            except Exception:
                cover = None
            if cover:
                np_cover_image.src_base64 = (
                    base64.b64encode(cover).decode("ascii")
                )
                np_cover_image.visible = True
                np_cover_holder.content = np_cover_image
                if color:
                    gradient_top = "#{:02x}{:02x}{:02x}".format(
                        int(color[0] * 0.55),
                        int(color[1] * 0.55),
                        int(color[2] * 0.55),
                    )
            else:
                np_cover_image.visible = False
                np_cover_holder.content = np_cover_placeholder
        else:
            np_title.value = (
                player_state.get("title") or "Sin reproducción"
            )
            np_artist.value = (
                "Vista previa en línea" if stream else ""
            )
            np_album.value = ""
            np_badge.value = ""
            np_cover_image.visible = False
            np_cover_holder.content = np_cover_placeholder
        np_container.gradient = ft.LinearGradient(
            begin=ft.alignment.top_center,
            end=ft.alignment.bottom_center,
            colors=[gradient_top, "#000000"],
        )
        _np_load_lyrics()
        _np_refresh_bookmarks()
        _np_sync()
        page.update()

    # --- Montaje de la vista Reproductor -------------------------
    np_container = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [np_cover_holder],
                    alignment=ft.MainAxisAlignment.CENTER,
                ),
                np_title,
                np_artist,
                np_album,
                ft.Row(
                    [np_badge],
                    alignment=ft.MainAxisAlignment.CENTER,
                ),
                np_slider,
                ft.Row(
                    [np_time],
                    alignment=ft.MainAxisAlignment.END,
                ),
                ft.Row(
                    [
                        np_shuffle_button, np_prev_button,
                        np_play_button, np_next_button,
                        np_repeat_button,
                    ],
                    alignment=ft.MainAxisAlignment.CENTER,
                    spacing=2,
                ),
                ft.Row(
                    [
                        np_fav_button, np_bookmark_button,
                        np_sleep_dropdown, np_speed_dropdown,
                    ],
                    alignment=ft.MainAxisAlignment.CENTER,
                    wrap=True, spacing=6,
                ),
                ft.Text(
                    "🎤 Letra", size=14,
                    weight=ft.FontWeight.BOLD,
                ),
                np_lyrics_fetch_button,
                np_lyrics_list,
                ft.Text(
                    "🔖 Marcadores", size=14,
                    weight=ft.FontWeight.BOLD,
                ),
                np_bookmarks_column,
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=6,
        ),
        gradient=ft.LinearGradient(
            begin=ft.alignment.top_center,
            end=ft.alignment.bottom_center,
            colors=["#1f2937", "#000000"],
        ),
        border_radius=16,
        padding=16,
    )
    explorer_card = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Text(
                            "🧭 Explorador", size=16,
                            weight=ft.FontWeight.BOLD,
                            expand=True,
                        ),
                        ft.ElevatedButton(
                            "📻 Radio / Mix local",
                            icon=ft.Icons.RADIO,
                            on_click=_start_radio_mix,
                        ),
                    ],
                ),
                explorer_search,
                explorer_chips,
                explorer_column,
            ],
            spacing=8,
        ),
        bgcolor=CARD_BG,
        border=ft.border.all(1, CARD_BORDER),
        border_radius=14,
        padding=14,
    )
    playlists_card = ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    "📋 Mis playlists", size=16,
                    weight=ft.FontWeight.BOLD,
                ),
                playlists_column,
            ],
            spacing=8,
        ),
        bgcolor=CARD_BG,
        border=ft.border.all(1, CARD_BORDER),
        border_radius=14,
        padding=14,
    )
    np_queue_card = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Text(
                            "🎶 Cola de reproducción", size=16,
                            weight=ft.FontWeight.BOLD,
                            expand=True,
                        ),
                        ft.TextButton(
                            "Guardar como playlist",
                            icon=ft.Icons.SAVE,
                            on_click=lambda _e:
                                _open_playlist_dialog("save_queue"),
                        ),
                        ft.TextButton(
                            "Vaciar",
                            icon=ft.Icons.CLEAR_ALL,
                            on_click=_np_queue_clear,
                        ),
                    ],
                ),
                np_queue_column,
            ],
            spacing=8,
        ),
        bgcolor=CARD_BG,
        border=ft.border.all(1, CARD_BORDER),
        border_radius=14,
        padding=14,
    )
    wrapped_tile = section_tile(
        "Tu Wrapped", ft.Icons.INSIGHTS,
        [
            wrapped_text,
            ft.ElevatedButton(
                "Actualizar",
                icon=ft.Icons.REFRESH,
                on_click=lambda _e: _refresh_wrapped(),
            ),
        ],
    )
    player_tab_content = ft.Column(
        [
            np_container, explorer_card, playlists_card,
            np_queue_card, wrapped_tile,
        ],
        scroll=ft.ScrollMode.AUTO, expand=True, spacing=10,
    )

    # --- Mini-barra persistente ----------------------------------
    minibar_title = ft.Text(
        "", size=13, weight=ft.FontWeight.BOLD, expand=True,
    )
    minibar_play = ft.IconButton(
        ft.Icons.PLAY_ARROW, icon_size=26,
        on_click=_toggle_play,
    )

    def _goto_player_tab(_event=None) -> None:
        tabs = tabs_holder.get("tabs")
        if tabs is not None:
            tabs.selected_index = 3
            page.update()
        else:
            log("🎧 El reproductor completo está en el "
                "desplegable «Reproductor».")

    minibar_bar = ft.BottomAppBar(
        content=ft.Container(
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.MUSIC_NOTE, color=GREEN),
                    minibar_title,
                    minibar_play,
                    ft.IconButton(
                        ft.Icons.SKIP_NEXT, icon_size=24,
                        on_click=lambda _e: _next_track(),
                    ),
                ],
                spacing=4,
            ),
            on_click=_goto_player_tab,
            padding=ft.padding.symmetric(horizontal=8, vertical=2),
        ),
        bgcolor=CARD_BG,
    )

    np_refs["ready"] = True
    _np_load_lyrics()
    _refresh_playlists_view()
    _refresh_wrapped()
    _refresh_np_queue()

    # ------------------------------------------------------------------
    # Biblioteca e historial (Bloque 3): lista de canciones de la
    # carpeta con favoritos, editor de etiquetas, duplicados,
    # estadísticas, .m3u8 e historial buscable.
    # ------------------------------------------------------------------
    library_column = ft.Column([], spacing=4)
    library_stats_text = ft.Text("", size=12)
    library_state: dict = {
        "entries": [], "delete_path": None, "edit_path": None,
        "fav_only": False,
    }
    history_column = ft.Column([], spacing=4)
    history_search_field = ft.TextField(
        label="Buscar en el historial",
        hint_text="Canción, fecha, formato…",
        expand=True,
    )
    history_filter_dropdown = ft.Dropdown(
        label="Estado",
        value="",
        width=160,
        options=[
            ft.dropdown.Option("", "Todas"),
            ft.dropdown.Option("ok", "Descargadas"),
            ft.dropdown.Option("error", "Fallidas"),
        ],
    )

    edit_title_field = ft.TextField(label="Título")
    edit_artist_field = ft.TextField(label="Artista")
    edit_album_field = ft.TextField(label="Álbum")
    edit_year_field = ft.TextField(label="Año")
    edit_genre_field = ft.TextField(label="Género")
    edit_bpm_field = ft.TextField(label="BPM")
    edit_dialog = ft.AlertDialog(
        title=ft.Text("Editar etiquetas"),
        content=ft.Column(
            [
                edit_title_field, edit_artist_field, edit_album_field,
                ft.Row([edit_year_field, edit_bpm_field]),
                edit_genre_field,
            ],
            tight=True, width=340,
        ),
        actions=[
            ft.TextButton("Cancelar"),
            ft.TextButton("Guardar"),
        ],
    )
    delete_text = ft.Text("")
    delete_dialog = ft.AlertDialog(
        title=ft.Text("Borrar del disco"),
        content=delete_text,
        actions=[
            ft.TextButton("Cancelar"),
            ft.TextButton("Borrar"),
        ],
    )
    duplicates_column = ft.Column(
        [], spacing=6, scroll=ft.ScrollMode.AUTO, height=320, width=360
    )
    duplicates_dialog = ft.AlertDialog(
        title=ft.Text("Canciones duplicadas"),
        content=duplicates_column,
        actions=[ft.TextButton("Cerrar")],
    )
    for dialog in (edit_dialog, delete_dialog, duplicates_dialog):
        dialog.actions[0].on_click = (
            lambda _e, d=dialog: page.close(d)
        )
    edit_dialog.actions[1].on_click = lambda _e: _save_edit_tags()
    delete_dialog.actions[1].on_click = lambda _e: _confirm_delete()

    def refresh_library() -> None:
        def worker() -> None:
            entries = scan_library(state["folder"])
            favorites = set(load_favorites())
            if library_state.get("fav_only"):
                entries = [
                    e for e in entries if e["path"] in favorites
                ]
            library_state["entries"] = entries
            stats = library_stats(state["folder"])
            rows = []
            for entry in entries[:60]:
                path = entry["path"]
                subtitle = entry["artist"] or "Artista desconocido"
                subtitle += f" · {format_size(entry['size'])}"
                rows.append(ft.Row(
                    [
                        ft.IconButton(
                            ft.Icons.STAR
                            if path in favorites
                            else ft.Icons.STAR_BORDER,
                            icon_size=19,
                            tooltip="Favorito",
                            on_click=lambda _e, p=path:
                                _toggle_fav(p),
                        ),
                        ft.Column(
                            [
                                ft.Text(entry["title"], size=13),
                                ft.Text(subtitle, size=11),
                            ],
                            expand=True, spacing=0,
                        ),
                        ft.IconButton(
                            ft.Icons.PLAY_CIRCLE, icon_size=19,
                            tooltip="Escuchar",
                            on_click=lambda _e, p=path:
                                play_library_file(p),
                        ),
                        ft.IconButton(
                            ft.Icons.PLAYLIST_PLAY, icon_size=17,
                            tooltip="Reproducir siguiente",
                            on_click=lambda _e, p=path:
                                play_next(p),
                        ),
                        ft.IconButton(
                            ft.Icons.QUEUE_MUSIC, icon_size=17,
                            tooltip="Añadir a la cola",
                            on_click=lambda _e, p=path:
                                add_to_queue(p),
                        ),
                        ft.IconButton(
                            ft.Icons.EDIT, icon_size=17,
                            tooltip="Editar etiquetas",
                            on_click=lambda _e, p=path:
                                _open_edit_tags(p),
                        ),
                        ft.IconButton(
                            ft.Icons.FOLDER_OPEN, icon_size=17,
                            tooltip="Abrir su carpeta",
                            on_click=lambda _e, p=path:
                                _open_file_folder(p),
                        ),
                        ft.IconButton(
                            ft.Icons.DELETE_OUTLINE, icon_size=17,
                            tooltip="Borrar del disco",
                            on_click=lambda _e, p=path:
                                _ask_delete(p),
                        ),
                    ],
                    spacing=0,
                ))
            if len(entries) > 60:
                rows.append(ft.Text(
                    f"…y {len(entries) - 60} más (se muestran "
                    "las 60 primeras).", size=11,
                ))
            library_column.controls = rows
            duration_text = (
                format_duration(stats["total_duration"])
                if stats["total_duration"]
                else "—"
            )
            top = ", ".join(
                f"{name} ({n})"
                for name, n in stats["top_artists"][:3]
            )
            library_stats_text.value = (
                f"{stats['count']} canciones · "
                f"{format_size(stats['total_size'])} · "
                f"duración total {duration_text}"
                + (f" · Top: {top}" if top else "")
            )
            if not entries:
                library_stats_text.value = (
                    "Todavía no hay canciones en la carpeta."
                )
            page.update()

        threading.Thread(target=worker, daemon=True).start()

    def _toggle_fav(path: str) -> None:
        toggle_favorite(path)
        refresh_library()

    def _toggle_fav_filter() -> None:
        library_state["fav_only"] = not library_state.get(
            "fav_only"
        )
        refresh_library()

    def _open_file_folder(path: str) -> None:
        try:
            open_output_folder(str(Path(path).parent))
        except Exception:
            log("En el móvil, abre tu carpeta de música desde "
                "el reproductor o el explorador de archivos.")

    def _ask_delete(path: str) -> None:
        library_state["delete_path"] = path
        delete_text.value = (
            f"Se borrará «{Path(path).name}» del disco. "
            "No se puede deshacer."
        )
        page.open(delete_dialog)
        page.update()

    def _confirm_delete() -> None:
        page.close(delete_dialog)
        path = library_state.get("delete_path")
        if path:
            try:
                Path(path).unlink()
                log(f"🗑 Borrada: {Path(path).name}")
                favorites = load_favorites()
                if path in favorites:
                    favorites.remove(path)
                    save_favorites(favorites)
            except OSError as exc:
                log(f"⚠️ No se pudo borrar: {exc}")
        refresh_library()
        page.update()

    def _open_edit_tags(path: str) -> None:
        if Path(path).suffix.lower() != ".mp3":
            log("✏️ Solo se pueden editar las etiquetas de "
                "archivos MP3; convierte este con el conversor "
                "de Opciones si lo necesitas en MP3.")
            return
        tags = read_audio_tags(path)
        library_state["edit_path"] = path
        edit_title_field.value = tags.get("title", "")
        edit_artist_field.value = tags.get("artist", "")
        edit_album_field.value = tags.get("album", "")
        edit_year_field.value = tags.get("year", "")
        edit_genre_field.value = tags.get("genre", "")
        edit_bpm_field.value = (
            str(tags["bpm"]) if tags.get("bpm") else ""
        )
        page.open(edit_dialog)
        page.update()

    def _save_edit_tags() -> None:
        page.close(edit_dialog)
        path = library_state.get("edit_path")
        if not path:
            return
        tags = {
            "title": edit_title_field.value or "",
            "artist": edit_artist_field.value or "",
            "album": edit_album_field.value or "",
            "year": edit_year_field.value or "",
            "genre": edit_genre_field.value or "",
            "bpm": edit_bpm_field.value or "",
        }

        def worker() -> None:
            try:
                write_audio_tags(path, tags)
                log(f"✏️ Etiquetas guardadas: {Path(path).name}")
            except Exception as exc:
                log(f"⚠️ No se pudieron guardar las etiquetas: "
                    f"{exc}")
            refresh_library()

        threading.Thread(target=worker, daemon=True).start()

    def _show_duplicates() -> None:
        def worker() -> None:
            groups = find_duplicate_groups(
                scan_library(state["folder"])
            )
            controls = []
            if not groups:
                controls.append(ft.Text(
                    "No hay duplicados: cada título+artista "
                    "aparece una sola vez. 🎉"
                ))
            for group in groups:
                first = group[0]
                controls.append(ft.Text(
                    f"{first['title']} — "
                    f"{first['artist'] or 'sin artista'}",
                    size=13, weight=ft.FontWeight.BOLD,
                ))
                for entry in group:
                    controls.append(ft.Row([
                        ft.Text(
                            f"{entry['name']} "
                            f"({format_size(entry['size'])})",
                            size=11, expand=True,
                        ),
                        ft.TextButton(
                            "Borrar",
                            on_click=lambda _e, p=entry["path"]:
                                _delete_duplicate(p),
                        ),
                    ]))
            duplicates_column.controls = controls
            page.open(duplicates_dialog)
            page.update()

        threading.Thread(target=worker, daemon=True).start()

    def _delete_duplicate(path: str) -> None:
        try:
            Path(path).unlink()
            log(f"🗑 Copia duplicada borrada: {Path(path).name}")
        except OSError as exc:
            log(f"⚠️ No se pudo borrar la copia: {exc}")
        page.close(duplicates_dialog)
        refresh_library()
        _show_duplicates()

    def _generate_m3u8() -> None:
        def worker() -> None:
            try:
                target = write_m3u8(state["folder"])
                log(f"🎼 Lista creada: {target.name} "
                    "(para VLC o la radio del coche).")
            except Exception as exc:
                log(f"⚠️ No se pudo crear la lista .m3u8: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def refresh_history() -> None:
        entries = search_history(
            history_search_field.value or "",
            history_filter_dropdown.value or "",
        )
        rows = []
        for entry in entries[:40]:
            if entry.get("status") == "ok":
                text = (
                    f"✅ {entry.get('title', '')} · "
                    f"{entry.get('date', '')} · "
                    f"{entry.get('format', '')}"
                )
            else:
                text = (
                    f"✗ {entry.get('title', '')} · "
                    f"{entry.get('date', '')} · "
                    f"{entry.get('error', '')[:60]}"
                )
            rows.append(ft.Text(text, size=11))
        if not rows:
            rows.append(ft.Text(
                "Sin resultados en el historial.", size=11
            ))
        history_column.controls = rows
        page.update()

    history_search_field.on_submit = lambda _e: refresh_history()
    history_filter_dropdown.on_change = lambda _e: refresh_history()

    library_card = ft.Container(
        content=ft.Column(
            [
                ft.Row([
                    ft.Icon(ft.Icons.LIBRARY_MUSIC, color=GREEN),
                    ft.Text("Biblioteca", size=16,
                            weight=ft.FontWeight.BOLD),
                ]),
                library_stats_text,
                ft.Row([
                    ft.TextButton(
                        "Actualizar",
                        icon=ft.Icons.REFRESH,
                        on_click=lambda _e: refresh_library(),
                    ),
                    ft.TextButton(
                        "⭐ Solo favoritos",
                        on_click=lambda _e: _toggle_fav_filter(),
                    ),
                    ft.TextButton(
                        "Buscar duplicados",
                        icon=ft.Icons.CONTENT_COPY,
                        on_click=lambda _e: _show_duplicates(),
                    ),
                    ft.TextButton(
                        "Crear lista .m3u8",
                        icon=ft.Icons.PLAYLIST_PLAY,
                        on_click=lambda _e: _generate_m3u8(),
                    ),
                ], wrap=True),
                library_column,
            ],
            spacing=8,
        ),
        bgcolor=CARD_BG,
        border=ft.border.all(1, CARD_BORDER),
        border_radius=14,
        padding=14,
    )

    history_card = ft.Container(
        content=ft.Column(
            [
                ft.Row([
                    ft.Icon(ft.Icons.HISTORY, color=GREEN),
                    ft.Text("Historial de descargas", size=16,
                            weight=ft.FontWeight.BOLD),
                ]),
                ft.Row([history_search_field,
                        history_filter_dropdown]),
                history_column,
            ],
            spacing=8,
        ),
        bgcolor=CARD_BG,
        border=ft.border.all(1, CARD_BORDER),
        border_radius=14,
        padding=14,
    )

    # Controles de Opciones del Bloque 1: límite de velocidad,
    # solo Wi-Fi (móvil) y acción al terminar (PC).
    rate_dropdown = ft.Dropdown(
        label="Límite de velocidad de descarga",
        value=str(load_rate_limit_kbps()),
        options=[
            ft.dropdown.Option("0", "Sin límite"),
            ft.dropdown.Option("256", "256 KB/s"),
            ft.dropdown.Option("512", "512 KB/s"),
            ft.dropdown.Option("1024", "1 MB/s"),
            ft.dropdown.Option("2048", "2 MB/s"),
            ft.dropdown.Option("4096", "4 MB/s"),
        ],
        on_change=lambda _e: save_rate_limit_kbps(
            int(rate_dropdown.value or 0)
        ),
    )
    wifi_switch = ft.Switch(
        label="Solo Wi-Fi (móvil)",
        value=load_wifi_only(),
        on_change=lambda e: save_wifi_only(bool(e.control.value)),
    )
    finish_dropdown = ft.Dropdown(
        label="Al terminar la cola (PC)",
        value=load_finish_action(),
        options=[
            ft.dropdown.Option("", "No hacer nada"),
            ft.dropdown.Option("sound", "Reproducir un sonido"),
            ft.dropdown.Option("folder",
                               "Abrir la carpeta de música"),
        ],
        on_change=lambda _e: save_finish_action(
            finish_dropdown.value or ""
        ),
    )

    # El recortador mm:ss es un ajuste técnico: vive en
    # «Opciones avanzadas» (v2.0.3), no en la tarjeta del enlace.
    trim_block: list = []
    if not android_ui:
        trim_block = [
            ft.Text("Recortador de canciones", size=14,
                    weight=ft.FontWeight.BOLD),
            ft.Row([trim_start_field, trim_end_field]),
            hint("Rellena inicio y fin (mm:ss) para bajar solo "
                 "ese trozo de la próxima canción. Déjalo vacío "
                 "para la canción entera."),
        ]

    options_controls = []
    if not android_ui:
        options_controls.append(ft.Row([normalize_switch]))
    options_controls.extend(
        [
            ft.Row([sponsorblock_switch]),
            hint("Quita intros y outros que no son música usando "
                 "SponsorBlock. En el móvil se aplica solo cuando "
                 "es posible; si no, la descarga sigue igual."),
            ft.Row([skip_switch]),
            hint("Al descargar una playlist, las canciones que ya "
                 "están en tu carpeta se saltan: ideal para poner "
                 "una lista al día sin bajarlo todo otra vez."),
            ft.Row([clean_feat_switch]),
            hint("El limpiador de títulos ya quita la basura "
                 "típica (Official Video, [Lyrics], (4K)…); con "
                 "esto también quita las colaboraciones «feat.» "
                 "y «ft.» de los nombres."),
            organize_dropdown,
            hint("Las descargas nuevas se guardarán ya ordenadas "
                 "en subcarpetas, según los datos de cada canción."),
            ft.Row([reorganize_button]),
            ft.Text("Playlists recientes", size=14,
                    weight=ft.FontWeight.BOLD),
            recents_column,
        ]
    )
    # «Opciones avanzadas» (v2.0.3): todo lo técnico junto en un
    # desplegable cerrado por defecto — cookies, paralelismo,
    # programador, bitrate exacto, recortador, límite de
    # velocidad, acción al terminar, acabado de audio, conversor,
    # copia de seguridad y tema/diagnóstico.
    advanced_controls = [
        ft.Text("Cookies de YouTube (opcional)", size=14,
                weight=ft.FontWeight.BOLD),
        cookies_path_text,
        ft.Row([pick_cookies_button, clear_cookies_button]),
        hint("Si YouTube te bloquea con «confirma que no "
             "eres un robot», exporta las cookies de "
             "youtube.com a un archivo cookies.txt (con una "
             "extensión del navegador) y elígelo aquí."),
        *parallel_block,
        *scheduler_block,
        *bitrate_block,
        *trim_block,
        ft.Text("Límite de velocidad", size=14,
                weight=ft.FontWeight.BOLD),
        rate_dropdown,
        hint("Limita lo que baja la app para no saturar el "
             "Wi-Fi de casa. Se aplica a las descargas que "
             "empiecen a partir de ahora."),
        ft.Text("Copia de seguridad", size=14,
                weight=ft.FontWeight.BOLD),
        ft.Row([export_backup_button, import_backup_button]),
        hint("La copia guarda ajustes, playlists recientes, "
             "favoritos, historial y la lista de canciones "
             "ya descargadas. Se guarda como "
             "«tubeaudio-copia.json» en tu carpeta de música."),
        ft.Text("Tema y diagnóstico", size=14,
                weight=ft.FontWeight.BOLD),
        ft.Row([theme_dropdown, accent_dropdown]),
        hint("El tema y el acento se aplican al cerrar y "
             "reabrir la app."),
        ft.Row([diagnostics_button]),
        diagnostics_text,
    ]
    if android_ui:
        advanced_controls.append(ft.Row([wifi_switch]))
        advanced_controls.append(
            hint("Aviso honesto: esta versión de Flet no permite "
                 "saber si el móvil está en Wi-Fi o con datos, "
                 "así que la app te avisa al empezar la cola pero "
                 "no puede bloquearla sola.")
        )
    else:
        advanced_controls.append(
            ft.Text("Al terminar la cola", size=14,
                    weight=ft.FontWeight.BOLD)
        )
        advanced_controls.append(finish_dropdown)
        advanced_controls.append(
            ft.Text("Acabado de audio", size=14,
                    weight=ft.FontWeight.BOLD)
        )
        advanced_controls.append(ft.Row([trim_silence_switch]))
        advanced_controls.append(fade_dropdown)
        advanced_controls.append(
            hint("El acabado (silencios, fundidos e igualar "
                 "volumen) se aplica a las descargas convertidas "
                 "con ffmpeg.")
        )
        advanced_controls.append(
            ft.Text("Conversor de audios", size=14,
                    weight=ft.FontWeight.BOLD)
        )
        advanced_controls.append(
            ft.Row([convert_format_dropdown, convert_button])
        )
        advanced_controls.append(
            hint("Convierte audios que ya tienes en el disco a "
                 "otro formato, sin volver a descargarlos. El "
                 "original no se toca.")
        )

    folder_card = step_card(
        4, ft.Icons.FOLDER, "Dónde va la música",
        [
            folder_path_text,
            ft.Row([pick_folder_button, open_folder_button]),
            ft.Row([grant_access_button]),
            hint("Si cambias la carpeta, se queda guardada "
                 "para siempre, aunque cierres la app."),
            ft.Row([auto_update_switch]),
            hint("Con las actualizaciones automáticas "
                 "activadas, cuando salga una versión nueva "
                 "la app se actualiza y se reinicia sola, sin "
                 "que tengas que hacer nada."),
        ],
    )

    # Pantalla principal (v2.0.3): solo lo esencial a la vista
    # —buscar, pegar el enlace, calidad, descargar, la cola y el
    # reproductor—. Todo lo demás vive en desplegables cerrados
    # por defecto, y el registro sale de aquí: en PC tiene su
    # propia pestaña «Consola» y en el móvil, su desplegable.
    music_controls = [
            search_card,
            clipboard_banner,
            step_card(
                1, ft.Icons.LINK, "Pega el enlace de YouTube",
                [
                    ft.Row([url_field]),
                    ft.Row([paste_button]),
                    hint("En YouTube o YouTube Music: botón Compartir "
                         "→ Copiar enlace. Después vuelve aquí y pulsa "
                         "PEGAR EL ENLACE. Si el enlace lleva una "
                         "playlist, la app te preguntará qué quieres "
                         "descargar."),
                ],
            ),
            step_card(
                2, ft.Icons.HIGH_QUALITY, "Elige la calidad",
                quality_step_controls,
            ),
            step_card(
                3, ft.Icons.DOWNLOAD, "Pulsa el botón verde",
                [
                    ft.Row([download_button]),
                    ft.Row([retry_failed_button]),
                    progress_bar,
                    status_text,
                ],
            ),
            queue_card,
            player_card,
            *(
                [
                    section_tile(
                        "Reproductor", ft.Icons.PLAY_CIRCLE,
                        [player_tab_content],
                        expanded=True,
                    ),
                ]
                if android_ui
                else []
            ),
            section_tile(
                "Biblioteca", ft.Icons.LIBRARY_MUSIC,
                [library_card],
            ),
            section_tile(
                "Historial de descargas", ft.Icons.HISTORY,
                [history_card],
            ),
            section_tile(
                "Carpeta y actualizaciones", ft.Icons.FOLDER,
                [folder_card],
            ),
            section_tile(
                "Opciones", ft.Icons.TUNE, options_controls,
            ),
            section_tile(
                "Opciones avanzadas", ft.Icons.SETTINGS,
                advanced_controls,
            ),
            *(
                [
                    section_tile(
                        "Consola / Detalles", ft.Icons.TERMINAL,
                        [log_toolbar, log_list],
                    ),
                ]
                if android_ui
                else []
            ),
            ft.Divider(),
            ft.Text(LEGAL_FOOTER, size=11, italic=True),
    ]

    # Modo compacto (Bloque 6, solo PC): ventana pequeña siempre
    # visible en una esquina.
    compact_state = {"on": False}

    def _toggle_compact(_event=None) -> None:
        try:
            window = page.window
            if compact_state["on"]:
                window.width = 1100
                window.height = 820
                window.always_on_top = False
                compact_state["on"] = False
                log("🪟 Modo normal.")
            else:
                window.width = 460
                window.height = 720
                window.always_on_top = True
                compact_state["on"] = True
                log("🪟 Modo compacto: ventana pequeña siempre "
                    "encima. Pulsa el botón otra vez para volver.")
            page.update()
        except Exception:
            log("⚠️ El modo compacto es solo para PC.")

    # Ayuda para principiantes (v3.0.1): guía en palabras
    # sencillas, sin tecnicismos.
    def _help_block(icon, title: str, body: str):
        return ft.Row(
            [
                ft.Icon(icon, size=30, color=GREEN),
                ft.Column(
                    [
                        ft.Text(title, size=16,
                                weight=ft.FontWeight.BOLD),
                        ft.Text(body, size=14),
                    ],
                    spacing=2, expand=True,
                ),
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.START,
        )

    help_dialog = ft.AlertDialog(
        title=ft.Text("¿Cómo funciona TubeAudio?"),
        content=ft.Container(
            content=ft.Column(
                [
                    _help_block(
                        ft.Icons.MUSIC_NOTE,
                        "1. Bajar una canción",
                        "Ve a la pestaña «Música» y toca "
                        "«Canciones». Escribe el nombre de la "
                        "canción o del cantante, toca «Buscar» y "
                        "luego «Descargar» en la que quieras. En "
                        "unos segundos quedará guardada en tu "
                        "carpeta de música.",
                    ),
                    _help_block(
                        ft.Icons.ALBUM,
                        "2. Bajar un disco o una lista entera",
                        "En la misma pestaña toca «Álbumes / "
                        "Playlists», busca el disco y toca «Ver "
                        "canciones». Deja marcadas las que "
                        "quieras y pulsa el botón grande de "
                        "descargar: se bajan todas de una vez.",
                    ),
                    _help_block(
                        ft.Icons.PLAY_CIRCLE,
                        "3. Escuchar tu música sin internet",
                        "Todo lo que bajas se queda guardado en "
                        "el aparato. En la pestaña «Reproductor» "
                        "puedes escuchar tu música cuando "
                        "quieras, sin internet y sin gastar "
                        "datos.",
                    ),
                    _help_block(
                        ft.Icons.USB,
                        "4. Música en un USB para el coche",
                        "En el ordenador: abre la pestaña "
                        "«Formatear USB» para preparar un "
                        "pendrive y copiar tu música, o copia "
                        "la carpeta de música al pendrive tal "
                        "cual. Después solo hay que pinchar el "
                        "pendrive en el coche.",
                    ),
                    _help_block(
                        ft.Icons.SYSTEM_UPDATE,
                        "5. Si algo no va, o para actualizar",
                        "Cierra la app y ábrela otra vez: "
                        "muchas veces basta con eso. Para tener "
                        "la última versión, toca el botón de "
                        "actualizar de arriba y sigue los "
                        "pasos. Si sigue fallando, anota el "
                        "mensaje que sale en pantalla.",
                    ),
                ],
                spacing=14, scroll=ft.ScrollMode.AUTO,
            ),
            width=540, height=460,
        ),
        actions=[ft.TextButton("Cerrar")],
    )
    help_dialog.actions[0].on_click = (
        lambda _e: page.close(help_dialog)
    )
    help_button = ft.IconButton(
        ft.Icons.HELP_OUTLINE,
        tooltip="Ayuda",
        icon_size=26,
        on_click=lambda _e: page.open(help_dialog),
    )

    compact_button = ft.IconButton(
        ft.Icons.COMPRESS,
        tooltip="Modo compacto (PC)",
        on_click=_toggle_compact,
        visible=not android_ui,
    )

    header_row = ft.Row(
        [
            ft.Icon(ft.Icons.MUSIC_NOTE, size=42, color=GREEN),
            ft.Column(
                [
                    ft.Text(APP_NAME, size=30,
                            weight=ft.FontWeight.BOLD),
                    ft.Text("Descarga canciones de YouTube en MP3.",
                            size=14),
                ],
                spacing=0,
                expand=True,
            ),
            compact_button,
            help_button,
            update_button,
        ],
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    # Atajos de teclado (Bloque 6, PC): Ctrl+V pega y descarga,
    # Ctrl+Enter descarga lo que haya en el campo, y Espacio
    # pone en pausa/reanuda el reproductor (solo si no estás
    # escribiendo en los campos principales).
    if not android_ui:
        def _on_keyboard(event) -> None:
            key = (getattr(event, "key", "") or "").lower()
            if getattr(event, "ctrl", False) and key == "v":
                run_paste(None)
            elif getattr(event, "ctrl", False) and key == "enter":
                run_download()
            elif key == " " and not (
                (url_field.value or "").strip()
                or (search_field.value or "").strip()
            ):
                _toggle_play()

        page.on_keyboard_event = _on_keyboard

    page.clean()
    if android_ui:
        # HUD móvil: sin pestañas (nada de formatear USB) y scroll de
        # página normal, con los controles táctiles grandes.
        page.scroll = ft.ScrollMode.AUTO
        page.add(
            header_row,
            ft.Column(music_controls, spacing=14),
        )
    else:
        page.scroll = None
        # En su pestaña, el registro ocupa todo el alto (en la
        # columna de Música llevaba una altura fija de 160).
        log_list.height = None
        main_tabs = ft.Tabs(
                selected_index=0,
                expand=True,
                tabs=[
                    ft.Tab(
                        text="Música", icon=ft.Icons.MUSIC_NOTE,
                        content=ft.Column(
                            music_controls,
                            spacing=14,
                            scroll=ft.ScrollMode.AUTO,
                            expand=True,
                        ),
                    ),
                    ft.Tab(text="Formatear USB", icon=ft.Icons.USB,
                           content=usb_content),
                    # La consola, arriba y a un clic (v2.0.3):
                    # justo a la derecha de «Formatear USB», en
                    # vez de al final del todo de la pantalla.
                    ft.Tab(
                        text="Consola", icon=ft.Icons.TERMINAL,
                        content=ft.Column(
                            [
                                ft.Text(
                                    "Consola / Detalles", size=19,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                log_toolbar,
                                log_list,
                            ],
                            spacing=10,
                            expand=True,
                        ),
                    ),
                    # El reproductor completo (v3.0.0): 4ª
                    # pestaña, a la derecha de Consola.
                    ft.Tab(
                        text="Reproductor",
                        icon=ft.Icons.PLAY_CIRCLE,
                        content=player_tab_content,
                    ),
                ],
            )
        tabs_holder["tabs"] = main_tabs
        page.add(header_row, main_tabs)

    # Comprobación silenciosa de actualizaciones al arrancar.
    run_update_check(manual=False)
    if is_android_internal_folder(state["folder"]):
        log("📁 Sin el permiso de acceso completo, la música se "
            "guarda en la carpeta interna de la app. Si la quieres "
            "en la carpeta pública Música (visible en tu "
            "reproductor), activa «Acceso a todos los archivos» "
            "para TubeAudio en Ajustes → Aplicaciones → TubeAudio "
            "→ Permisos y reabre la app.")

    # Permiso de acceso a todos los archivos (solo Android): el
    # manifiesto lo declara, pero Android solo lo concede desde
    # Ajustes. Al arrancar, si la música quedó en la carpeta
    # interna, se comprueba el permiso con el PermissionHandler de
    # Flet y se pide: eso abre directamente la pantalla del
    # interruptor. Al volver (y al reanudar la app, y al pulsar
    # Descargar) la carpeta se re-comprueba sola, sin reiniciar.
    permission_handler = None
    if android_ui:
        try:
            from flet_permission_handler import (
                PermissionHandler,
                PermissionStatus,
                PermissionType,
            )

            permission_handler = PermissionHandler()
            page.overlay.append(permission_handler)
            page.update()
        except Exception:
            permission_handler = None

    def refresh_android_folder() -> None:
        if not android_ui:
            return
        new_folder = get_output_dir()
        if Path(new_folder) != Path(state["folder"]):
            state["folder"] = new_folder
            folder_path_text.value = str(new_folder)
            log(f"📁 Carpeta de descargas: {new_folder}")
            page.update()
        grant_access_button.visible = is_android_internal_folder(
            state["folder"]
        )
        page.update()

    def android_permission_flow() -> None:
        if permission_handler is None:
            return
        if not is_android_internal_folder(state["folder"]):
            return
        try:
            status = permission_handler.check_permission(
                PermissionType.MANAGE_EXTERNAL_STORAGE
            )
            if status == PermissionStatus.GRANTED:
                refresh_android_folder()
                return
            log("🔐 Activa «Acceso a todos los archivos» en la "
                "pantalla que se abre, para guardar la música en "
                "la carpeta pública Música.")
            permission_handler.request_permission(
                PermissionType.MANAGE_EXTERNAL_STORAGE
            )
        except Exception:
            return
        refresh_android_folder()

    if android_ui:
        def _on_lifecycle_change(event) -> None:
            value = getattr(
                getattr(event, "state", None), "value", ""
            )
            if str(value).lower() == "resumed":
                refresh_android_folder()
                _check_clipboard()

        page.on_app_lifecycle_state_change = _on_lifecycle_change
        threading.Thread(
            target=android_permission_flow, daemon=True
        ).start()

    if usb_supported():
        refresh_usb_list()

    # Cola que quedó sin terminar la vez anterior: se restaura y
    # se pregunta si retomarla (Bloque 1, reanudación inteligente).
    saved_queue = load_saved_queue()
    if saved_queue:
        for saved in saved_queue:
            queue_items.append({
                "id": _queue_seq["next"],
                "url": saved["url"],
                "playlist": saved["playlist"],
                "usb": saved["usb"],
                "subfolder": saved.get("subfolder"),
                "title": saved["url"],
                "status": "pending",
                "error": "",
                "cancel_event": threading.Event(),
                "range": saved.get("range"),
            })
            _queue_seq["next"] += 1
        refresh_queue_ui()
        page.open(resume_queue_dialog)

    # Vigilante del programador de descargas (solo PC).
    if not android_ui:
        threading.Thread(target=_scheduler_loop, daemon=True).start()

    # Biblioteca e historial iniciales (Bloque 3).
    refresh_library()
    refresh_history()
    # Explorador del reproductor (v3.0.0): primera carga.
    _refresh_explorer()

    # Portapapeles al abrir (Bloque 5); en Android también se
    # revisa al volver a la app (ver el ciclo de vida abajo).
    _check_clipboard()


def main(page: ft.Page) -> None:
    # Primer pintado inmediato: pase lo que pase después, la pantalla
    # nunca se queda en negro sin explicación.
    try:
        page.title = APP_NAME
        page.theme_mode = ft.ThemeMode.DARK
        page.add(ft.Text("Cargando TubeAudio…", size=16))
        page.update()
    except Exception:
        pass
    try:
        _build_ui(page)
    except Exception as exc:
        _show_startup_error(page, exc)


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    _app_fn = getattr(ft, "app", None)
    if _app_fn is not None:
        _app_fn(target=main)
    else:
        ft.run(main)
