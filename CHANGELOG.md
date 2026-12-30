# Changelog

## [3.0.6] - 2026-12-30

### Fixed
- **El rescate por otra versión no se disparaba en los álbumes**: en la v3.0.5 el rescate solo existía en la rama de «playlist entera en una sola llamada», pero la app baja los álbumes canción a canción como elementos separados de la cola, y esa rama no tenía rescate: la pista agotaba los métodos y moría sin más. Ahora el rescate vive en **las dos ramas** (playlist entera y canción suelta), se activa con cualquier error que contenga 403, Forbidden, «unable to download video data» o «Requested format is not available», busca solo por el título si la pista no trae artista, y **registra cada paso en la Consola**: «🔎 Buscando otra versión para: …», «🔁 Reintentando con otra versión de la canción: …» o «⚠️ No se encontraron otras subidas válidas para: …». Nada falla en silencio.
- **Pegar un enlace de playlist no bajaba la playlist**: el flujo nuevo es exacto en 3 pasos. Si el enlace trae vídeo y lista, primero pregunta «Solo esta canción» o «Playlist completa»; después muestra el diálogo de nombre con el título real de la playlist de YouTube ya sugerido; y al confirmar extrae las pistas reales y las mete en la cola apuntando a una carpeta con ese nombre, creando además la playlist local en el Reproductor con las canciones descargadas (nunca vacía). El enlace puro de playlist entra directo en el paso del nombre. «Solo esta canción» encola únicamente ese vídeo, sin carpeta ni lista.

## [3.0.5] - 2026-12-30

### Fixed
- **HTTP Error 403: Forbidden que agotaba todos los intentos**: tras un 403, los reintentos con otros clientes reutilizaban la caché de firmas de yt-dlp, que puede ser justo lo que YouTube está rechazando. Ahora, tras un 403, los siguientes intentos van **sin caché de firmas** y con una pausa de 2 segundos antes de cambiar de método.
- **Respaldo por otra versión (solo álbumes y playlists)**: si una pista concreta agota todos los clientes y formatos con 403 o con «Requested format is not available», la app busca automáticamente otra subida del mismo tema (título + artista), salta la subida que acaba de fallar y descarga la alternativa, avisando en la Consola («🔁 Reintentando con otra versión de la canción»). La pista ya no muere por culpa de una sola subida bloqueada.

### Notes
- El motor de descargas (yt-dlp) queda con la última versión estable disponible (2026.12.12) como mínimo obligatorio: como es un mínimo y no una versión clavada, cada compilación nueva instala automáticamente la más reciente que exista en ese momento.

## [3.0.4] - 2026-12-30

### Fixed
- **«Requested format is not available» al descargar canciones sueltas de un álbum**: algunas pistas (Topic o con formatos limitados según el cliente que responda) no ofrecen el formato pedido y la descarga moría, y el método de respaldo volvía a pedir el mismo formato estricto. Ahora la descarga tiene una escalera de respaldo por capas: si salta ese error, se reintenta con el mismo cliente relajando el formato (`bestaudio*/best*` y por último `best` sin restricciones; ffmpeg convierte después al formato elegido, así que el contenedor de origen da igual), y si YouTube bloquea o no devuelve formatos, se rota el cliente de reproducción (android/web, ios/mweb, tv_embedded) repitiendo la cadena de formatos con cada uno. La Consola avisa de cada cambio de método. Y como ya pasaba con las listas, una pista que agota todos los intentos no frena el álbum: queda registrada como fallida con su error exacto y el resto sigue (con su botón de «Reintentar solo fallidas»).

## [3.0.3] - 2026-12-30

### Fixed
- **Buscador de Álbumes / Playlists reescrito (por fin encuentra los discos)**: la búsqueda usaba un filtro de YouTube que la plataforma ignora (con `EgIQAQ`, y encima doblemente codificado), así que YouTube devolvía vídeos sueltos y la app los descartaba todos: de ahí el «Sin resultados» con discos conocidísimos. Ahora se usa el filtro de playlists correcto (`sp=EgIQAw`), verificado en vivo con «A Night at the Opera» de Queen y «Por si mañana no estoy» de Omar Courtz. El lector de resultados acepta las formas actuales de YouTube (entradas planas sin contador, IDs de playlist PL y álbumes oficiales de YouTube Music OLAK5uy_...), ordena primero lo oficial (álbumes OLAK, canales «- Topic» y el canal del propio artista) y manda al fondo las listas enanas. Si la búsqueda directa no trae nada, reintenta sola añadiendo «album» y «full album». Cuando YouTube no dice cuántas canciones tiene una lista, la tarjeta ya no la descarta ni inventa un 0: invita a pulsar «Ver canciones». Y si una búsqueda falla o devuelve cero, la Consola cuenta la URL consultada, cuántas entradas brutas llegaron y el error exacto: nada de fallos silenciosos.

### Added
- **Enlaces directos en la pestaña de Álbumes**: pegar un enlace de playlist o álbum de YouTube / YouTube Music abre directamente su vista previa.
- **«Seleccionar todas / Ninguna»** en la vista previa de un álbum/playlist.

## [3.0.2] - 2026-12-30

### Fixed
- **Actualizador de Windows, arreglo definitivo del arranque y el reinicio**: al actualizar de la v3.0.0 a la v3.0.1 la app se cerraba y el ayudante ni siquiera arrancaba (no se creaba `tubeaudio_update.log`), porque PowerShell se lanzaba desacoplado desde Python justo antes de salir y moría con el proceso padre; ejecutado a mano, el mismo script actualizaba perfectamente. Ahora Python genera un lanzador intermedio `%TEMP%\launch_tubeaudio_update.cmd` y lo abre de forma totalmente independiente (`os.startfile`, o `cmd /c start` con grupo nuevo y sin ventana); el .cmd llama a PowerShell por su ruta completa (`%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe`), Python deja constancia en `%TEMP%\tubeaudio_launcher.log` y espera 1,5 s reales antes de cerrar la app. Dentro del ayudante: anota al arrancar la hora, el PID esperado y las rutas; tras una copia correcta (< 8) espera 5 s, relanza con la carpeta de trabajo, comprueba a los 2 s que la app está en marcha y, si no lo está, la relanza con explorer.exe (todo anotado en el registro). Los temporales, incluido el .cmd, solo se limpian al final de una actualización buena. Nota: el salto a esta versión desde la v3.0.1 lo sigue lanzando el actualizador antiguo de la v3.0.1, así que puede tocar instalar la v3.0.2 a mano una última vez; a partir de ella, las actualizaciones ya usan el lanzador nuevo.

## [3.0.1] - 2026-12-30

### Added
- **Botón de Ayuda (?)** en la cabecera: guía paso a paso en palabras sencillas (bajar una canción, bajar un disco entero, escuchar sin internet, pasar la música a un USB para el coche y qué hacer si algo falla), sin tecnicismos.
- **Buscador en 2 pestañas**: «Canciones» (canciones sueltas) y «Álbumes / Playlists» (discos y listas enteras con búsqueda plana). Las listas se abren en una vista previa con casillas por canción, botón grande «Descargar todo a la cola» y opciones de crear la carpeta del álbum y una lista en el Reproductor con sus canciones.

### Changed
- **Modo de fábrica «Coche (MP3)»**: en una instalación nueva la app ya sale en MP3 (el formato que leen todas las radios de coche) y la tarjeta de calidad muestra bien visible la etiqueta del modo activo («🚗 Coche (MP3)»).
- **Resultados de canciones ordenados por relevancia**: primero las coincidencias de título/artista y el audio oficial; los directos de horas, los conciertos no pedidos y los vídeos ultracortos tipo Short quedan al fondo.

### Fixed
- **Playlists locales sin duplicados**: ya no se pueden crear ni renombrar dos listas con el mismo nombre; la app avisa con un mensaje claro. Crear o modificar una lista refresca la vista al instante (ya lo hacía; ahora también al crear la lista automática de un álbum).
- **Actualizador de Windows, segunda vuelta**: además de todo lo de la 3.0.0 (cierre de procesos de la carpeta destino, registro en `%TEMP%\tubeaudio_update.log`, códigos de copia < 8 / ≥ 8, aviso en pantalla si falla y relanzado con carpeta de trabajo o explorer.exe), el ayudante ahora espera además a que el ejecutable de destino quede realmente libre (apertura en exclusiva, hasta 15 s) antes de copiar, que era el bloqueo que podía sobrevivir al cierre de procesos.

## [3.0.0] - 2026-12-28

TubeAudio deja de ser «un descargador con reproductor» y pasa a ser una suite completa: el descargador profesional de siempre, el gestor/organizador/USB, y un reproductor de música completo estilo Spotify/SoundCloud en Windows, macOS y Android.

### Added
- **Nueva pestaña «Reproductor»** (4ª, junto a Música · Formatear USB · Consola; en el móvil, desplegable abierto tras el reproductor):
  - **Reproduciendo ahora** a pantalla completa: carátula grande (la incrustada en la canción: MP3, M4A, FLAC y Opus), fondo degradado con el color predominante de la portada —extraído con código propio en Python puro, sin dependencias nuevas pesadas: PNG decodificado con zlib y JPEG por sus coeficientes DC—, título/artista/álbum, distintivo de formato y bitrate estimado, barra de progreso táctil, y botones grandes de aleatorio, anterior, reproducir/pausar, siguiente y repetir (No / Todo / Una; el botón del mini-reproductor recorre los mismos tres estados).
  - **Velocidad de reproducción** ×0.75–×1.5 con `playback_rate` de flet-audio (si un dispositivo no lo soporta, avisa una vez en la Consola y sigue a velocidad normal).
  - **Mini-barra persistente abajo** en todas las pestañas mientras suena algo, con título, reproducir/pausar y siguiente; pulsarla lleva a la pestaña Reproductor (en PC).
- **Letras sincronizadas (karaoke .lrc)**: detecta el .lrc junto a la canción (o el incrustado con marcas de tiempo), resalta la línea que suena en el color de acento y más grande, con auto-scroll, y pulsar un verso salta a ese segundo. Sin .lrc, botón para buscar la letra sincronizada en línea (LRCLIB) y guardarla junto a la canción.
- **Playlists locales** en JSON persistente (mismo directorio de la v2.0.3, escritura atómica): crear, renombrar, borrar, añadir/quitar canciones, reproducir enteras o añadirlas a la cola, y guardar la cola actual como playlist.
- **Cola de reproducción editable**: «Reproducir siguiente» y «Añadir a la cola» desde la biblioteca, el explorador y las playlists; vista de la cola con subir/bajar/quitar y vaciar.
- **Marcadores por canción** (estilo SoundCloud privado): «＋ Marcador» en cualquier segundo con nota corta; aparecen listados bajo el reproductor y saltan a ese segundo con un toque. Guardados en `bookmarks.json`.
- **Sleep Timer con fundido real**: 15/30/45/60 min o «al acabar esta canción»; el volumen baja en rampa durante los últimos 15 segundos antes de pausar y se restaura después.
- **Radio / Mix local**: cola automática que prioriza favoritas y canciones que llevan mucho sin escucharse (o nunca).
- **«Tu Wrapped» en cualquier momento**: cada escucha de más de 30 s (o completada) se anota en `stats.json`; el panel muestra Top 10 canciones, Top 5 artistas, minutos totales y descargas totales.
- **Explorador** dentro de la pestaña: buscador local instantáneo por título/artista/álbum y filtros Todas, ♥ Favoritas, Playlists, Recientes, Más escuchadas y Por artista, con corazón en cada fila y en el Reproduciendo ahora.
- Arquitectura modular nueva: `library_store.py` (playlists/marcadores/estadísticas), `lrc.py` (letras) y `cover_art.py` (carátulas y color), con la persistencia atómica de siempre.

### Fixed
- Actualizador en Windows: al actualizar, `TubeAudio.exe` no se sobrescribía y la app vieja se relanzaba en silencio (el ejecutable lo mantenía bloqueado el proceso anfitrión que corre desde la carpeta de instalación, ERROR 32, y la copia fallaba sin dejar rastro). El ayudante PowerShell ahora cierra todo proceso que corra desde la carpeta destino antes de copiar, localiza él mismo la carpeta con el nuevo TubeAudio.exe, registra la copia y su código en `%TEMP%\tubeaudio_update.log` (éxito < 8, error ≥ 8), avisa con un MessageBox si la copia falla sin tocar nada, relanza con la carpeta de trabajo explícita (respaldo: explorer.exe) y solo limpia cuando la copia terminó bien.
- **Blindaje total de ffmpeg/ffprobe (el error «Unable to embed using ffprobe & ffmpeg; ffprobe not found» al descargar un .m4a en Windows)**: yt-dlp incrusta carátula y metadatos con ffprobe, y la app no lo buscaba en ningún sitio —el zip auto-descargado de Windows lo traía y la extracción lo tiraba, y en macOS la fuente ni lo incluía (y su endpoint «getrelease» ha muerto con un 410)—.
  - Los builds de Windows y macOS **empaquetan ffmpeg Y ffprobe** en `src/bin/` (BtbN en Windows; ffbinaries-prebuilt 6.1 en macOS), y el workflow **falla si alguno de los dos no quedó dentro del artefacto**.
  - Helper único `get_ffmpeg_dir()`: carpeta empaquetada (`sys._MEIPASS`, `bin/` del bundle, junto al ejecutable), caché de la app o PATH; se pasa como `ffmpeg_location` a yt-dlp y a todo el postprocesado propio (conversión, recortes, fundidos, normalización). La auto-descarga de respaldo ahora baja la pareja completa.
  - **Degradación elegante**: si falta ffprobe, la descarga ya no se marca fallida: se apaga el incrustado de ffmpeg, el archivo se conserva, las etiquetas y la carátula se escriben con el respaldo interno (**mutagen**, Python puro: MP3, M4A, FLAC y Opus) y la Consola avisa con un mensaje claro.
  - De regalo: la biblioteca ahora también lee las etiquetas de FLAC y Opus (antes solo MP3/M4A), y las carátulas incrustadas en Opus se extraen para la vista del reproductor.

## [2.0.3] - 2026-12-28

### Fixed
- Android: los ajustes (tema, color de acento, carpeta y el resto de opciones) no se guardaban al cerrar la app. La configuración vivía en `~/.tubeaudio`, una ruta que en la app empaquetada de Android no persiste entre arranques. Ahora se guarda en el directorio de datos propio de la app (`FLET_APP_STORAGE_DATA`), con guardado inmediato y atómico en cada cambio; la configuración antigua se migra sola en el primer arranque y en PC la ruta es la de siempre.
- Reproductor: pulsar ▶ en una canción o en una vista previa no siempre la hacía sonar (había que pulsar Play otra vez). El Audio nace ahora con `autoplay=True` y el arranque tiene `play()` con `resume()` de respaldo; al cambiar de canción, la posición y la duración se reinician para que el deslizador no se desincronice. Se mantiene la regla de la v2.0.2: ningún Audio sin fuente en `page.overlay` al arrancar.
- Actualizador en Windows: al actualizar, la pantalla se quedaba en blanco con el error de «ya hay un proceso iniciado». El ayudante es ahora un PowerShell totalmente desacoplado que espera a que el proceso actual desaparezca del todo antes de copiar los archivos y relanzar la app una sola vez; en macOS el script hace la misma espera. Sin instancias duplicadas y sin que el usuario tenga que cerrar ni reabrir nada a mano.

### Changed
- Interfaz mucho más limpia: la pantalla principal muestra solo lo esencial (buscar, pegar el enlace, calidad y perfiles rápidos, descargar, la cola y el reproductor). Biblioteca, Historial, Carpeta y actualizaciones, Opciones y Opciones avanzadas son desplegables cerrados por defecto. En «Opciones avanzadas» vive todo lo técnico: cookies.txt, descargas en paralelo, programador, bitrate exacto de MP3, recortador mm:ss, límite de velocidad, acción al terminar, acabado de audio, conversor por lotes, copia de seguridad y tema/diagnóstico.
- El registro (Detalles) sale del final de la pantalla: en PC es la pestaña «Consola», justo a la derecha de «Formatear USB», con el registro filtrable y sus acciones de copiar/guardar .txt; en el móvil va en el desplegable «Consola / Detalles».

## [2.0.2] - 2026-12-28

### Fixed
- Android: franja roja «Audio must have either "src" or "src_base64" specified» al arrancar. El control Audio ya no se crea ni se añade a page.overlay al abrir la app: nace solo cuando pulsas Play, ya con su archivo o URL puestos, y se retira y libera al terminar la cola, al acabar una vista previa o si algo falla (con un aviso normal en el registro, nunca una franja roja).
- Auditoría completa de la interfaz en Flet 0.28.3: desplegables con valores siempre dentro de sus opciones (el límite de velocidad guardado se ajusta a las opciones válidas, también al restaurar una copia), miniaturas solo con URL real, y creación de carpetas de datos protegida ante errores de permisos.

## [2.0.1] - 2026-12-28

### Fixed
- Android: franja roja «Unknown control: audio» al abrir la app. El control Audio del núcleo de Flet está obsoleto y su parte nativa vive en el paquete oficial flet-audio, que no estaba en las dependencias: el APK se compilaba sin él. Se añade `flet-audio==0.1.0` a pyproject.toml y el reproductor usa `flet_audio.Audio`; si el control no estuviera disponible, el reproductor se desactiva en silencio en vez de romper la interfaz.
- Detector de portapapeles: el banner «Enlace copiado detectado» solo salta con enlaces de sitios de audio/vídeo soportados (YouTube, SoundCloud, Bandcamp, Vimeo, Dailymotion, Twitch, Mixcloud…); antes saltaba con cualquier URL, por ejemplo una de GitHub.

## [2.0.0] - 2026-12-28

La gran actualización: cola de descargas completa, procesado de audio con ffmpeg, biblioteca con metadatos, reproductor integrado, multi-plataforma y temas. En Android no hay ffmpeg: se sigue guardando el audio original de YouTube, y las funciones de conversión avisan limpiamente en vez de fallar.

### Added
- Cola de descargas: varios enlaces de golpe (uno por línea), pausar/reanudar, cancelar y reordenar por canción, 1-3 descargas en paralelo, cola guardada que se ofrece retomar al reabrir, límite de velocidad, programador por hora y acción al terminar (sonido o abrir carpeta) en PC, y modo «Solo Wi-Fi» con aviso honesto en Android (Flet no permite detectar el tipo de red).
- Blindaje de descargas: reintentos con clientes alternativos ante bloqueos de YouTube (403/429/«not a bot»), retardos suaves entre canciones, cookies.txt opcional en Opciones y botón «Reintentar solo fallidas» con el error exacto de cada canción (las playlists se descargan canción a canción; no se usa ignoreerrors para no perder ese error).
- Audio y procesado (PC/Mac): formatos MP3 (bitrate 128/192/256/320), M4A, Opus, FLAC y WAV; recorte de silencios de los extremos; fundidos de 1-2 s; perfiles rápidos (Coche/USB, Móvil ligero, Máxima calidad); conversor por lotes de audios ya en disco; recortador manual mm:ss; verificación de integridad de cada archivo (tamaño y decodificación); BPM leído de la etiqueta cuando existe.
- Biblioteca: escaneo con estadísticas (canciones, peso, duración, artistas top), favoritos con estrella y filtro, editor de etiquetas ID3 para MP3, detector de duplicados por título+artista con aviso al descargar y diálogo de limpieza, listas .m3u8 automáticas, sincronización de la biblioteca a USB (solo lo nuevo, nombres FAT32) e historial de descargas buscable por texto y estado.
- Reproductor integrado: escucha tus descargas sin salir de la app (reproducir/pausar, siguiente/anterior, progreso, volumen, aleatorio, repetir, temporizador de apagado de 15/30/60 min), vista previa en streaming de 30 segundos de los resultados del buscador y editor de letras .lrc junto a cada canción.
- Descubrimiento: buscador con filtro de duración, detector de enlaces en el portapapeles al abrir o volver a la app, enlaces de SoundCloud, Bandcamp y demás sitios soportados por yt-dlp, importación de listas .txt (enlaces o nombres de canciones) y copia de seguridad/restauración en JSON (ajustes, recientes, favoritos, historial y archive.txt).
- Interfaz y diagnóstico: temas Oscuro/Claro/AMOLED y color de acento, modo compacto y atajos de teclado en PC (Ctrl+V, Ctrl+Enter, Espacio), panel «Comprobar sistema» (yt-dlp, ffmpeg, conexión, espacio, permiso de Android) y registro filtrable por errores/avisos, copiable y guardable en .txt.
- Android: botón «Conceder acceso a archivos» junto al aviso de permisos, que abre directamente la pantalla de «Acceso a todos los archivos» y re-comprueba la carpeta al volver.

### Changed
- El antiguo formato «WebM» pasa a ser «Opus» convertido (los ajustes guardados se migran solos).
- Todo el tráfico de descargas pasa por la cola, incluidos el buscador, las playlists recientes y los reintentos.

## [1.6.6] - 2026-12-28

### Fixed
- Android: la app ya pide el permiso de «Acceso a todos los archivos» al arrancar (en la v1.6.5 solo estaba declarado en el manifiesto, y ese permiso nunca se concede solo: hay que llevar al usuario a su pantalla de Ajustes). Se usa la extensión oficial flet-permission-handler 0.1.0 (PermissionType.MANAGE_EXTERNAL_STORAGE sobre el plugin permission_handler 11.x): si la carpeta pública Música no es escribible, al abrir la app se comprueba el permiso y se abre directamente la pantalla del interruptor. Al volver de Ajustes —y también al reanudar la app o al pulsar Descargar— la carpeta se re-comprueba sola y la app se pasa a la pública sin reiniciar. Verificado además sobre el APK compilado de la v1.6.5: su AndroidManifest.xml sí llevaba MANAGE_EXTERNAL_STORAGE, READ_MEDIA_AUDIO y WRITE_EXTERNAL_STORAGE, y la firma era la fija de la v1.6.4.

### Added
- Dependencia nueva: flet-permission-handler==0.1.0 (extensión oficial de Flet; requiere flet>=0.25.2). Solo se usa en Android; en Windows y macOS no se toca nada.

## [1.6.5] - 2026-12-28

### Added
- Organización automática en subcarpetas (todas las plataformas): selector persistente en «Opciones» («Organizar archivos en carpetas»: sin subcarpetas, por playlist, por artista o por artista/álbum). Las descargas nuevas se archivan solas según los metadatos de yt-dlp (nombres saneados con sanitize_filename y «Desconocido» si falta el artista o el álbum), y el botón «Reorganizar carpeta ahora» recoloca los audios que ya están en la carpeta leyendo sus etiquetas (ID3 en MP3, átomos de iTunes en M4A), sin sobrescribir nunca. En modo USB/coche no se organiza nada: manda su estructura plana.

### Changed
- Android: la carpeta por defecto vuelve a ser la pública Música/TubeAudio cuando se puede escribir en ella. El manifiesto del APK declara MANAGE_EXTERNAL_STORAGE, READ_MEDIA_AUDIO y WRITE_EXTERNAL_STORAGE mediante la tabla tool.flet.android.permission de Flet 0.28.3 (sustituye a las antiguas claves permission.internet/storage). Con «Acceso a todos los archivos» activado en Ajustes, la música va a la carpeta pública y aparece en el reproductor; sin el permiso, la app usa su carpeta interna, avisa al arrancar de cómo activarlo y se pasa sola a la pública en cuanto el permiso aparece. Los errores de permisos al descargar incluyen esa ruta de Ajustes en el aviso.

## [1.6.4] - 2026-12-28

### Added
- Firma fija del APK de Android: el workflow refirma el APK con apksigner usando un keystore fijo guardado en GitHub Secrets (ANDROID_KEYSTORE_BASE64, ANDROID_KEYSTORE_PASSWORD, ANDROID_KEY_ALIAS, ANDROID_KEY_PASSWORD), de modo que todas las releases comparten la misma firma y Android permite actualizar encima sin desinstalar. Si los Secrets no están configurados, el paso se salta y la build sigue como antes.
- Botón «Copiar enlace de descarga» en el diálogo de actualización de Android, para pegar el enlace en Chrome cuando el navegador se queda al 100% (Flet 0.28.3 no permite elegir la app que abre un enlace).
- Limpieza automática al arrancar (Android) de los APK temporales de actualización en la caché interna, y aviso en el diálogo para borrar el APK anterior de la carpeta Descargas.

### Fixed
- Android: la carpeta de descargas por defecto pasa a ser la carpeta de datos de la app, porque el almacenamiento compartido (/storage/emulated/0/Music) está bloqueado por Scoped Storage y fallaba con [Errno 1] Operation not permitted. Si la carpeta guardada no acepta escritura, la app se pasa sola a la interna (con archivo de prueba) y guarda el cambio; los errores de permisos al descargar muestran un aviso claro para pulsar «Cambiar carpeta». Sin cambios en Windows/macOS.

## [1.6.3] - 2026-12-28

### Added
- Playlists inteligentes: desaparece el interruptor de lista. Si el enlace es una playlist pura se descarga entera; si es una canción con lista pegada, la app pregunta «Solo esta canción» o «Playlist entera»; si es una canción suelta, descarga directa.
- Búsqueda dentro de la app: busca en YouTube sin salir a copiar enlaces, con los 5 primeros resultados (miniatura, canal y duración) y botón «Descargar» en cada uno, respetando los ajustes de formato/calidad de cada plataforma.
- Nombres de archivo limpios en todas las plataformas: se quita la basura típica de YouTube —(Official Video), [Lyrics], (En Vivo), [HD]…— y se eliminan emojis y caracteres conflictivos (pensado también para radios de coche).
- «Igualar volumen» (solo PC, activado por defecto): segunda pasada de ffmpeg con loudnorm (-14 LUFS) tras convertir a MP3, para que todas las canciones suenen al mismo volumen.
- «Recortar partes sin música (intros/outros)» (activado por defecto): SponsorBlock con la categoría music_offtopic (SponsorBlock + ModifyChapters). En Android se desactiva solo porque allí no hay ffmpeg para cortar, sin romper la descarga.
- «Saltar canciones ya descargadas» (activado por defecto): al descargar playlists se usa el archivo de control ~/.tubeaudio/archive.txt para no bajar dos veces la misma canción, y la tarjeta «Opciones» guarda las playlists recientes con botón «Sincronizar» en un clic.
- Sincronizar al USB del coche (solo Windows): interruptor en la pestaña «Formatear USB» para descargar directamente al USB elegido en MP3 192 con nombres limpios; las playlists crean su carpeta con las pistas numeradas (01 - Título.mp3). Nunca usa la unidad C:.
- Enlaces de YouTube Music: se aceptan canciones, álbumes y listas de music.youtube.com; la limpieza conserva solo el vídeo y la lista y elimina parámetros basura (si=, feature=, etc.). Los dominios que no son de YouTube ya no se reescriben.
- En PC, selector de formato y calidad en la pestaña «Música»: formato MP3 (192 kbps en máxima calidad, 128 en ahorro de espacio), M4A o WebM/Opus con el audio original de YouTube sin recodificar (con metadatos, y miniatura en M4A), y modo «Máxima calidad» / «Ahorro de espacio». La elección se guarda en settings.json (claves audio_format y quality_mode) y se recupera al reabrir la app. Sustituye a las antiguas tarjetas de 320/192/128.
- En Android, interfaz táctil propia: sin pestañas ni selectores de MP3, selector de calidad del audio original (máxima o ligera), controles más grandes y botón «DESCARGAR MÚSICA». El formato de escritorio se ignora en Android: se sigue guardando el audio original sin ffmpeg.

## [1.6.2] - 2026-12-27

### Fixed
- Android: el módulo de formatear USB queda fuera del APK (la app solo lo importa en Windows y el workflow lo excluye antes de compilar el APK), porque es una función exclusiva de PC. Sin cambios funcionales en escritorio respecto a la 1.6.1. (La 1.6.1 se quedó sin APK porque Maven Central devolvió 429 «Too Many Requests» al descargar las herramientas de Kotlin de Gradle; fallo externo y temporal, ajeno al código.)

## [1.6.1] - 2026-12-27

### Added
- Segunda pestaña «Formatear USB» (solo Windows): lista únicamente memorias USB extraíbles (los discos de sistema y C: quedan excluidos siempre, con doble comprobación antes de formatear), permite elegir nombre y formato (FAT32/exFAT/NTFS, con paso automático a exFAT en USB de más de 32 GB), pide confirmación clara enseñando todo lo que se va a borrar y formatea con Format-Volume de PowerShell en segundo plano. En macOS y Android la pestaña muestra un aviso de que la función es solo para PC Windows. La app pasa a navegación por pestañas (ft.Tabs): «Música» y «Formatear USB», con la cabecera y el botón de actualizaciones siempre visibles.

## [1.6.0] - 2026-12-27

### Added
- Auto-actualización desde GitHub Releases (módulo nuevo src/updater.py, solo biblioteca estándar): comprobación silenciosa al arrancar y botón «Buscar actualizaciones» en la cabecera. Si hay versión nueva, un diálogo ofrece «Actualizar ahora»: en Windows y macOS descarga el .zip de la Release y un script temporal sustituye la instalación y relanza la app (sin tocar ~/.tubeaudio); en Android abre la descarga del APK en el navegador. La versión vive en updater.VERSION y en pyproject.toml, y deben coincidir.
- Ajuste persistente «Actualizaciones automáticas» (clave auto_update en ~/.tubeaudio/settings.json, activado por defecto) con interruptor en la interfaz: si está activado y la app está empaquetada, la actualización se descarga y se aplica sola al arrancar, sin preguntar; en modo desarrollo o Android se muestra el diálogo como antes.

## [1.5.1] - 2026-12-27

### Fixed
- La build de macOS no llegaba nunca a fabricarse: desde noviembre de 2026 el pool de máquinas macOS arm64 de GitHub está saturado y cancela los trabajos sin asignarles máquina (pasó en la v1.4.0, la v1.4.1 y dos veces en la v1.5.0, cuya release quedó sin archivo de Mac). La build de Mac pasa al pool Intel (macos-15-intel), que asigna máquina en segundos; la .app resultante funciona en todos los Mac (en Apple Silicon, vía Rosetta 2). Además, un workflow nuevo (retry-starved) relanza solo los trabajos a los que GitHub no dio máquina, hasta 5 intentos, para que esto se arregle solo en el futuro.

## [1.5.0] - 2026-12-27

### Changed
- Interfaz mucho más visual: pasos en tarjetas grandes con número e icono, campo de enlace enorme, botón «PEGAR EL ENLACE» que trae el enlace del portapapeles con un toque y botón de descarga más grande. Pensada para quien no sabe mucho de informática (petición de Héctor tras probarla su tío).
- La calidad por defecto ahora es siempre la máxima (320 kbps), y la calidad se elige con tres tarjetas tocables con la máxima ya seleccionada.

### Fixed
- La carpeta elegida no se guardaba: al cerrar y reabrir la app volvía la de por defecto. Ahora la elección se guarda (en ~/.tubeaudio/settings.json) y se respeta en cada arranque.
- La carpeta por defecto pasa a ser la carpeta de Música del sistema (antes Descargas/TubeAudio), y cambiarla ya no exige escribir la ruta: hay un botón «Cambiar carpeta» que abre el selector de carpetas del sistema.

## [1.4.1] - 2026-12-26

### Fixed
- macOS: el archivo de la Release nunca llegaba a colgarse. El .zip se creaba con `zip -r`, que sigue los enlaces simbólicos del paquete .app y duplica su contenido hasta pasar de 2 GiB, y GitHub rechaza los archivos de Release de más de 2 GiB («size must be less than 2147483648»). Ahora el .app se comprime con `ditto` (la herramienta propia de macOS), que conserva los enlaces y el tamaño real. La app no cambia: es el mismo código que la 1.4.0.

## [1.4.0] - 2026-12-25

### Added
- Interfaz paso a paso (1 · Pega el enlace, 2 · Elige la calidad, 3 · Pulsa el botón), botón de descarga grande y textos en lenguaje claro, pensada para quien no sabe mucho de informática.
- Botón «Abrir la carpeta de la música» que abre directamente la carpeta donde se guardan las canciones (en el móvil enseña la ruta).
- Limpieza automática de enlaces: si un enlace de vídeo trae una lista pegada (list=..., radios/mixes) y no se pidió la lista, se descarga solo la canción y se avisa; acepta enlaces youtu.be, Shorts, Live y music.youtube.com; si el enlace es solo de una lista, lo explica en vez de fallar en silencio.

## [1.3.0] - 2026-12-25

### Changed
- La app pasa a llamarse **TubeAudio** (antes SegoviaTubeMP3): nuevo nombre en la interfaz, en los paquetes de las tres plataformas, en los archivos de descarga (TubeAudio-Windows.zip, TubeAudio-macOS.zip) y en la carpeta de salida. El estudio sigue siendo Segovia Softworks.

## [1.2.2] - 2026-12-25

### Fixed
- La build de Windows avanzaba ya hasta compilar, pero CMake abortaba: la máquina windows-latest de GitHub trae Visual Studio 2026 y Flutter 3.29 solo conoce hasta VS2022 (su plantilla pide el generador "Visual Studio 16 2019"). El trabajo de Windows pasa a la máquina windows-2022, que trae Visual Studio 2022.

## [1.2.1] - 2026-12-25

### Fixed
- La build de Windows con `flet build` moría antes de compilar: la consola del runner usa cp1252 y la interfaz de progreso de Flet imprime un carácter ● que esa codificación no admite (UnicodeEncodeError). Se fuerza UTF-8 en el workflow con PYTHONUTF8=1 y PYTHONIOENCODING=utf-8.

## [1.2.0] - 2026-12-25

### Changed
- Empaquetado de escritorio: se abandona PyInstaller artesanal (la causa del bucle de procesos en Windows) y se pasa a `flet build` oficial para Windows, macOS y Android: la app va embebida en un ejecutable Flutter, sin procesos hijo de Python.
- Arranque blindado: la interfaz pinta un primer texto al instante y cualquier error al arrancar se muestra como texto en pantalla, en vez de pantalla negra (Android) o ningún ventana (Windows).
- ffmpeg en escritorio ya no depende del empaquetado: si no se encuentra, la app lo descarga una vez a ~/.tubeaudio/ffmpeg y lo reutiliza.

## [1.1.2] - 2026-12-25

### Fixed
- Windows/macOS: la app empaquetada creaba procesos sin fin y no abría ninguna ventana. Causa: Flet usa multiprocessing (spawn) para su servidor interno y al ejecutable de PyInstaller le faltaba `multiprocessing.freeze_support()`; cada proceso hijo volvía a ejecutar la app entera. Añadido al inicio de `desktop.py` (y de `main.py`).
- Empaquetado: PyInstaller ahora usa `--collect-all flet` para incluir los datos y el servidor `fletd` que Flet trae dentro del paquete; sin eso la app empaquetada no encuentra sus piezas internas.

## [1.1.1] - 2026-12-25

### Fixed
- Windows/macOS builds crashed at startup with "module 'flet' has no attribute 'app'": pip installed flet 1.2.0, which removed `ft.app`. Pinned flet to 0.28.3 (last stable 0.x) and made the launcher fall back to `ft.run` when `ft.app` is unavailable.

## [1.1.0] - 2026-12-25

### Added
- **ffmpeg incluido en las builds de escritorio**: el workflow descarga
  un ffmpeg estático (BtbN en Windows, evermeet.cx en macOS) y lo
  empaqueta dentro del .exe/.app con PyInstaller. Ya no hay que instalar
  ffmpeg para usar la app en Windows/macOS.
- **Descargas fáciles por GitHub Releases**: al publicar un tag, cada
  job adjunta su archivo (Windows .zip, macOS .zip, Android .apk) a la
  Release, además de los artifacts de siempre en Actions.
- Descubrimiento robusto de ffmpeg en `downloader.py`: ruta explícita,
  binario empaquetado junto a la app (`sys._MEIPASS`, carpeta del
  ejecutable, `ffmpeg/`, `assets/ffmpeg/`) y por último el PATH.

### Changed
- **Android sin ffmpeg**: en lugar de detenerse con un error, la app
  guarda el audio en su formato original (m4a/webm) y lo avisa en
  pantalla («Sin ffmpeg en el móvil: guardado en formato original…»).
  El workflow incluye un paso condicional que empaquetará un ffmpeg
  estático arm64 si algún día se añade en `assets/ffmpeg/ffmpeg`.

## [1.0.0] - 2026-12-25

### Added
- Cross-platform Flet UI (same codebase for Windows, macOS and Android).
- YouTube audio download to MP3 via yt-dlp + ffmpeg (128/192/320 kbps).
- Playlist support, progress bar, embedded thumbnail and metadata.
- GitHub Actions workflow building Windows (.exe), macOS (.app) and Android (APK) on every push to main.
