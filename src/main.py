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

import threading
import traceback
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


def _build_ui(page: ft.Page) -> None:
    # Importación diferida a propósito: si downloader (o algo suyo) falla
    # al importar, el error se captura y se muestra en pantalla.
    from downloader import (
        ANDROID_QUALITIES,
        ANDROID_QUALITY_LIGHT,
        ANDROID_QUALITY_MAX,
        DEFAULT_ANDROID_QUALITY,
        DownloadError,
        classify_youtube_url,
        download,
        format_duration,
        get_output_dir,
        is_android,
        is_android_internal_folder,
        load_audio_format,
        load_auto_update,
        load_cookies_path,
        load_normalize_audio,
        load_organize_mode,
        load_quality_mode,
        load_recent_playlists,
        load_remove_non_music,
        load_skip_downloaded,
        open_output_folder,
        reorganize_folder,
        save_audio_format,
        save_auto_update,
        save_cookies_path,
        save_normalize_audio,
        save_organize_mode,
        save_output_dir,
        save_quality_mode,
        save_recent_playlist,
        save_remove_non_music,
        save_skip_downloaded,
        search_videos,
    )
    from updater import (
        VERSION,
        UpdateError,
        can_self_update,
        check_for_update,
        cleanup_update_cache,
        download_and_apply_update,
    )

    page.title = APP_NAME
    page.theme_mode = ft.ThemeMode.DARK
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

    folder_path_text = ft.Text(
        str(state["folder"]), size=13, selectable=True,
    )

    progress_bar = ft.ProgressBar(value=0, visible=False, height=10)
    status_text = ft.Text(
        "Listo: pega un enlace arriba y pulsa el botón verde de abajo.",
        size=16,
    )
    log_list = ft.ListView(expand=True, spacing=4, auto_scroll=True, height=160)

    def log(message: str) -> None:
        log_list.controls.append(ft.Text(message, size=12))
        page.update()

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

    # ------------------------------------------------------------------
    # Formato y calidad en escritorio: dos desplegables que se
    # guardan en settings.json al cambiarlos.
    # ------------------------------------------------------------------
    def on_format_change(_event) -> None:
        state["audio_format"] = format_dropdown.value or "mp3"
        save_audio_format(state["audio_format"])
        page.update()

    def on_quality_mode_change(_event) -> None:
        state["quality_mode"] = quality_mode_dropdown.value or "max"
        save_quality_mode(state["quality_mode"])
        page.update()

    format_dropdown = ft.Dropdown(
        label="Formato",
        value=state["audio_format"],
        expand=True,
        options=[
            ft.dropdown.Option("mp3", "MP3 (compatible con coches y todo)"),
            ft.dropdown.Option("m4a", "M4A (audio original)"),
            ft.dropdown.Option("webm", "WebM/Opus (máxima eficiencia)"),
        ],
        on_change=on_format_change,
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

    def start_download(download_playlist: bool, url_override=None) -> None:
        url = (
            url_override
            if url_override is not None
            else (url_field.value or "")
        ).strip()
        if android_ui:
            # Por si el permiso de acceso llegó con la app abierta.
            refresh_android_folder()
        output_dir = Path(state["folder"])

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

        download_button.disabled = True
        progress_bar.visible = True
        progress_bar.value = 0
        status_text.value = "Empezando…"
        page.update()

        def worker() -> None:
            try:
                result = download(
                    url=url,
                    output_dir=output_dir,
                    download_playlist=download_playlist,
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
                    usb_drive=usb_letter,
                )
                if getattr(result, "converted_to_mp3", True):
                    status_text.value = "✅ ¡Hecho! Canción guardada."
                else:
                    note = (
                        getattr(result, "format_note", "")
                        or "Sin ffmpeg en el móvil: guardado en formato original."
                    )
                    status_text.value = f"✅ {note}"
                    log(note)
                log(f"Guardado en: {result.output_dir}")
                for file_path in result.files:
                    log(f"• {Path(file_path).name}")
                failures = getattr(result, "failures", None) or []
                if failures:
                    state["last_failures"] = failures
                    log(f"⚠️ {len(failures)} canción(es) fallaron:")
                    for failure in failures:
                        log(f"✗ {failure.get('title')}: "
                            f"{failure.get('error')}")
                    log("Pulsa «Reintentar solo fallidas» para "
                        "probar otra vez solo esas.")
                    retry_failed_button.visible = True
                else:
                    state["last_failures"] = []
                    retry_failed_button.visible = False
                if not result.files:
                    log("No se anotó ningún archivo; revisa la carpeta de salida.")
                if download_playlist and getattr(
                    result, "playlist_count", None
                ):
                    save_recent_playlist(
                        getattr(result, "title", ""), url
                    )
                    refresh_recents()
            except DownloadError as exc:
                status_text.value = "⚠️ No se pudo descargar."
                log(f"Error: {exc}")
            except Exception as exc:  # red de seguridad de la UI
                status_text.value = "⚠️ Error inesperado."
                log(f"Error inesperado: {exc}")
            finally:
                progress_bar.visible = False
                download_button.disabled = False
                page.update()

        # La descarga va en otro hilo para no congelar la interfaz.
        threading.Thread(target=worker, daemon=True).start()

    def run_retry_failed(_event=None) -> None:
        pending = list(state.get("last_failures") or [])
        if not pending:
            return
        retry_failed_button.visible = False
        download_button.disabled = True
        progress_bar.visible = True
        page.update()

        def worker() -> None:
            still_failing: list[dict] = []
            for item in pending:
                item_url = (item.get("url") or "").strip()
                if not item_url:
                    still_failing.append(item)
                    continue
                log(f"Reintentando: {item.get('title') or item_url}")
                try:
                    result = download(
                        url=item_url,
                        output_dir=Path(state["folder"]),
                        download_playlist=False,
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
                    )
                    for file_path in result.files:
                        log(f"• {Path(file_path).name}")
                except Exception as exc:
                    still_failing.append({**item, "error": str(exc)})
                    log(f"⚠️ Sigue fallando "
                        f"«{item.get('title')}»: {exc}")
            state["last_failures"] = still_failing
            retry_failed_button.visible = bool(still_failing)
            progress_bar.visible = False
            download_button.disabled = False
            if still_failing:
                status_text.value = (
                    f"⚠️ Quedan {len(still_failing)} sin descargar."
                )
            else:
                status_text.value = "✅ ¡Hecho! Ya están todas."
            page.update()

        threading.Thread(target=worker, daemon=True).start()

    retry_failed_button.on_click = run_retry_failed

    def _playlist_choice(download_playlist: bool):
        def handler(_event) -> None:
            page.close(playlist_dialog)
            start_download(download_playlist)

        return handler

    playlist_dialog = ft.AlertDialog(
        title=ft.Text("Este enlace pertenece a una playlist"),
        content=ft.Text("¿Qué quieres descargar?"),
        actions=[
            ft.TextButton(
                "Solo esta canción", on_click=_playlist_choice(False)
            ),
            ft.ElevatedButton(
                "Playlist entera", on_click=_playlist_choice(True)
            ),
        ],
    )

    def run_download(_event=None) -> None:
        url = (url_field.value or "").strip()
        if not url:
            status_text.value = (
                "Primero pega un enlace o busca una canción arriba."
            )
            page.update()
            return
        kind = classify_youtube_url(url)
        if kind == "playlist":
            start_download(True)
        elif kind == "song_with_list":
            page.open(playlist_dialog)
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
    search_status = ft.Text("", size=13)
    search_results_column = ft.Column([], spacing=8)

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
                ft.ElevatedButton(
                    "Descargar", icon=ft.Icons.DOWNLOAD,
                    on_click=lambda _e, u=item["url"]:
                        _download_search_result(u),
                ),
            ]
        )

    def run_search() -> None:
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
                results = search_videos(query)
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
        ]
    else:
        quality_step_controls = [
            ft.Row([format_dropdown, quality_mode_dropdown], spacing=10),
            hint("MP3 sirve para todo. M4A y WebM guardan el audio "
                 "original de YouTube sin recodificar."),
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
            organize_dropdown,
            hint("Las descargas nuevas se guardarán ya ordenadas "
                 "en subcarpetas, según los datos de cada canción."),
            ft.Row([reorganize_button]),
            ft.Text("Cookies de YouTube (opcional)", size=14,
                    weight=ft.FontWeight.BOLD),
            cookies_path_text,
            ft.Row([pick_cookies_button, clear_cookies_button]),
            hint("Si YouTube te bloquea con «confirma que no "
                 "eres un robot», exporta las cookies de "
                 "youtube.com a un archivo cookies.txt (con una "
                 "extensión del navegador) y elígelo aquí."),
            ft.Text("Playlists recientes", size=14,
                    weight=ft.FontWeight.BOLD),
            recents_column,
        ]
    )

    music_controls = [
            search_card,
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
            step_card(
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
            ),
            step_card(
                5, ft.Icons.TUNE, "Opciones",
                options_controls,
            ),
            ft.Text("Detalles", size=14, weight=ft.FontWeight.BOLD),
            log_list,
            ft.Divider(),
            ft.Text(LEGAL_FOOTER, size=11, italic=True),
    ]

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
            update_button,
        ],
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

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
        page.add(
            header_row,
            ft.Tabs(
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
                ],
            ),
        )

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

        page.on_app_lifecycle_state_change = _on_lifecycle_change
        threading.Thread(
            target=android_permission_flow, daemon=True
        ).start()

    if usb_supported():
        refresh_usb_list()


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
