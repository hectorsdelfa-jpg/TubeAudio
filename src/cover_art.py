"""
cover_art.py — Carátulas incrustadas y color predominante.

Solo biblioteca estándar (nada de Pillow: sus wheels no están
garantizados en la compilación de Android de Flet, y un fallo
ahí tumbaría la release entera).

- extract_cover_bytes(path): la imagen incrustada en un MP3
  (frame APIC de ID3v2), un M4A (átomo covr) o un FLAC (bloque
  PICTURE), o None si no hay o algo falla.
- dominant_color(data): color medio aproximado de una imagen
  PNG (decodificada con zlib) o JPEG (muestreo de los
  coeficientes DC de cada bloque, que equivalen al color medio
  de ese bloque). Devuelve (r, g, b) o None: la interfaz degrada
  a un degradado con el color de acento, sin errores.

Todo va envuelto en try/except: una carátula rara jamás debe
romper el reproductor.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# Extracción de la carátula
# ---------------------------------------------------------------------------

def _id3_frames(data: bytes):
    """Itera (frame_id, payload) de un tag ID3v2.3/v2.4."""
    if len(data) < 10 or data[:3] != b"ID3":
        return
    version = data[3]
    size = 0
    for byte in data[6:10]:
        size = (size << 7) | (byte & 0x7F)
    pos = 10
    end = min(len(data), 10 + size)
    while pos + 10 <= end:
        frame_id = data[pos:pos + 4].decode("latin-1", "replace")
        if not frame_id.strip("\x00"):
            break
        if version == 4:
            frame_size = 0
            for byte in data[pos + 4:pos + 8]:
                frame_size = (frame_size << 7) | (byte & 0x7F)
        else:
            frame_size = struct.unpack(
                ">I", data[pos + 4:pos + 8]
            )[0]
        payload = data[pos + 10:pos + 10 + frame_size]
        if len(payload) < frame_size:
            break
        yield frame_id, payload
        pos += 10 + frame_size


def _cover_from_mp3(path: Path) -> Optional[bytes]:
    data = path.read_bytes()
    for frame_id, payload in _id3_frames(data):
        if frame_id != "APIC" or len(payload) < 4:
            continue
        encoding = payload[0]
        rest = payload[1:]
        mime_end = rest.find(b"\x00")
        if mime_end < 0:
            continue
        rest = rest[mime_end + 1:]
        if not rest:
            continue
        rest = rest[1:]  # tipo de imagen
        if encoding in (1, 2):  # UTF-16: terminador de 2 bytes
            idx = 0
            while idx + 1 < len(rest):
                if rest[idx] == 0 and rest[idx + 1] == 0:
                    break
                idx += 2
            image = rest[idx + 2:]
        else:
            desc_end = rest.find(b"\x00")
            if desc_end < 0:
                continue
            image = rest[desc_end + 1:]
        if image:
            return bytes(image)
    return None


def _walk_boxes(data: bytes, start: int, end: int, depth: int = 0):
    """Itera átomos MP4 (tipo, inicio_del_contenido, fin)."""
    pos = start
    while pos + 8 <= end:
        size = struct.unpack(">I", data[pos:pos + 4])[0]
        box_type = data[pos + 4:pos + 8]
        header = 8
        if size == 1 and pos + 16 <= end:
            size = struct.unpack(">Q", data[pos + 8:pos + 16])[0]
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            break
        yield box_type, pos + header, pos + size
        pos += size


def _find_box(data: bytes, start: int, end: int, wanted: bytes,
              depth: int = 0):
    """Busca un átomo por nombre descendiendo por contenedores."""
    containers = {b"moov", b"udta", b"ilst", b"trak", b"mdia",
                  b"minf", b"stbl"}
    for box_type, content_start, box_end in _walk_boxes(
        data, start, end, depth
    ):
        if box_type == wanted:
            return content_start, box_end
        if box_type == b"meta":
            # meta lleva 4 bytes de versión/banderas antes de
            # sus hijos.
            found = _find_box(
                data, content_start + 4, box_end, wanted, depth + 1
            )
            if found:
                return found
        elif box_type in containers and depth < 8:
            found = _find_box(
                data, content_start, box_end, wanted, depth + 1
            )
            if found:
                return found
    return None


def _cover_from_m4a(path: Path) -> Optional[bytes]:
    data = path.read_bytes()
    found = _find_box(data, 0, len(data), b"covr")
    if not found:
        return None
    start, end = found
    for box_type, content_start, box_end in _walk_boxes(
        data, start, end
    ):
        if box_type == b"data" and box_end - content_start > 8:
            # data: 4 bytes de tipo + 4 de locale, luego la
            # imagen en sí.
            return bytes(data[content_start + 8:box_end])
    return None


def _cover_from_flac(path: Path) -> Optional[bytes]:
    data = path.read_bytes()
    if data[:4] != b"fLaC":
        return None
    pos = 4
    while pos + 4 <= len(data):
        block_type = data[pos] & 0x7F
        is_last = bool(data[pos] & 0x80)
        length = int.from_bytes(data[pos + 1:pos + 4], "big")
        body = data[pos + 4:pos + 4 + length]
        if block_type == 6 and len(body) >= 8:
            # PICTURE: tipo(4) + len mime(4) + mime + len desc(4)
            # + desc + ancho/alto/profundidad/colores(16) +
            # len imagen(4) + imagen.
            try:
                mime_len = struct.unpack(">I", body[4:8])[0]
                cursor = 8 + mime_len
                desc_len = struct.unpack(
                    ">I", body[cursor:cursor + 4]
                )[0]
                cursor += 4 + desc_len + 16
                image_len = struct.unpack(
                    ">I", body[cursor:cursor + 4]
                )[0]
                image = body[cursor + 4:cursor + 4 + image_len]
                if image:
                    return bytes(image)
            except Exception:
                return None
        if is_last:
            break
        pos += 4 + length
    return None


def _cover_from_opus(path: Path) -> Optional[bytes]:
    """METADATA_BLOCK_PICTURE del comentario Vorbis de un Opus."""
    import base64

    data = path.read_bytes()
    # Reensambla los paquetes Ogg (páginas «OggS» con su tabla
    # de segmentos; un paquete continúa mientras el segmento
    # mida 255).
    packets = []
    current = bytearray()
    pos = 0
    while pos + 27 <= len(data) and data[pos:pos + 4] == b"OggS":
        seg_count = data[pos + 26]
        seg_table = data[pos + 27:pos + 27 + seg_count]
        cursor = pos + 27 + seg_count
        for seg_len in seg_table:
            current.extend(data[cursor:cursor + seg_len])
            cursor += seg_len
            if seg_len < 255:
                packets.append(bytes(current))
                current = bytearray()
        pos = cursor
        if len(packets) >= 2:
            break
    for packet in packets:
        # El paquete de comentarios de Opus usa el formato
        # Vorbis pero con la magia «OpusTags» (8 bytes).
        if packet.startswith(b"OpusTags"):
            body = packet[8:]
        elif packet.startswith(b"\x03vorbis"):
            body = packet[7:]
        else:
            continue
        vendor_len = struct.unpack("<I", body[:4])[0]
        cursor = 4 + vendor_len
        count = struct.unpack("<I", body[cursor:cursor + 4])[0]
        cursor += 4
        for _ in range(count):
            item_len = struct.unpack(
                "<I", body[cursor:cursor + 4]
            )[0]
            cursor += 4
            item = body[cursor:cursor + item_len]
            cursor += item_len
            if item.upper().startswith(b"METADATA_BLOCK_PICTURE="):
                raw = base64.b64decode(item.split(b"=", 1)[1])
                # Estructura FLAC Picture sobre el bloque.
                mime_len = struct.unpack(">I", raw[4:8])[0]
                inner = 8 + mime_len
                desc_len = struct.unpack(
                    ">I", raw[inner:inner + 4]
                )[0]
                inner += 4 + desc_len + 16
                image_len = struct.unpack(
                    ">I", raw[inner:inner + 4]
                )[0]
                image = raw[inner + 4:inner + 4 + image_len]
                if image:
                    return bytes(image)
    return None


def extract_cover_bytes(path) -> Optional[bytes]:
    """La carátula incrustada del audio, o None."""
    try:
        target = Path(path)
        suffix = target.suffix.lower()
        if suffix == ".mp3":
            return _cover_from_mp3(target)
        if suffix in (".m4a", ".mp4", ".aac"):
            return _cover_from_m4a(target)
        if suffix == ".flac":
            return _cover_from_flac(target)
        if suffix == ".opus":
            return _cover_from_opus(target)
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Color predominante
# ---------------------------------------------------------------------------

def _png_pixels(data: bytes):
    """(ancho, alto, [(r,g,b), ...] muestreados) de un PNG."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    width = height = None
    color_type = bit_depth = None
    palette = b""
    idat = bytearray()
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        chunk_type = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        if chunk_type == b"IHDR":
            width, height = struct.unpack(">II", chunk[:8])
            bit_depth = chunk[8]
            color_type = chunk[9]
        elif chunk_type == b"PLTE":
            palette = bytes(chunk)
        elif chunk_type == b"IDAT":
            idat.extend(chunk)
        elif chunk_type == b"IEND":
            break
        pos += 8 + length + 4
    if width is None or bit_depth != 8:
        return None
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        return None
    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    pixels = []
    prev = bytearray(stride)
    cursor = 0
    step = max(1, min(width, height) // 24)
    for y in range(height):
        if cursor >= len(raw):
            break
        filter_type = raw[cursor]
        cursor += 1
        line = bytearray(raw[cursor:cursor + stride])
        cursor += stride
        for x in range(stride):
            left = line[x - channels] if x >= channels else 0
            up = prev[x]
            up_left = prev[x - channels] if x >= channels else 0
            if filter_type == 1:
                line[x] = (line[x] + left) & 0xFF
            elif filter_type == 2:
                line[x] = (line[x] + up) & 0xFF
            elif filter_type == 3:
                line[x] = (line[x] + (left + up) // 2) & 0xFF
            elif filter_type == 4:
                p = left + up - up_left
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - up_left)
                predictor = (
                    left if (pa <= pb and pa <= pc)
                    else up if pb <= pc else up_left
                )
                line[x] = (line[x] + predictor) & 0xFF
        if y % step == 0:
            for x in range(0, width, step):
                base = x * channels
                if color_type == 3:
                    idx = line[base] * 3
                    if idx + 2 < len(palette):
                        pixels.append((
                            palette[idx], palette[idx + 1],
                            palette[idx + 2],
                        ))
                elif channels >= 3:
                    pixels.append(
                        (line[base], line[base + 1], line[base + 2])
                    )
                else:
                    gray = line[base]
                    pixels.append((gray, gray, gray))
        prev = line
    return width, height, pixels


class _BitReader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def read(self, count: int) -> int:
        value = 0
        for _ in range(count):
            byte_index = self.pos // 8
            if byte_index >= len(self.data):
                raise EOFError
            bit = (self.data[byte_index] >> (7 - self.pos % 8)) & 1
            value = (value << 1) | bit
            self.pos += 1
        return value


# Tablas Huffman estándar JPEG (luminancia y crominancia, DC).
_STD_DC_LUM_BITS = [0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0]
_STD_DC_LUM_VALS = list(range(12))
_STD_DC_CHR_BITS = [0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0]
_STD_DC_CHR_VALS = list(range(12))


def _build_huffman(bits, vals):
    table = {}
    code = 0
    index = 0
    for length in range(1, 17):
        for _ in range(bits[length - 1]):
            table[(length, code)] = vals[index]
            index += 1
            code += 1
        code <<= 1
    return table


def _decode_symbol(reader: _BitReader, table) -> int:
    code = 0
    for length in range(1, 17):
        code = (code << 1) | reader.read(1)
        if (length, code) in table:
            return table[(length, code)]
    raise ValueError("símbolo Huffman inválido")


def dominant_color(data: bytes):
    """(r, g, b) medio aproximado de la imagen, o None."""
    if not data:
        return None
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            result = _png_pixels(data)
            if result and result[2]:
                pixels = result[2]
                count = len(pixels)
                return (
                    sum(p[0] for p in pixels) // count,
                    sum(p[1] for p in pixels) // count,
                    sum(p[2] for p in pixels) // count,
                )
            return None
        if data[:2] == b"\xff\xd8":
            return _jpeg_dc_average(data)
    except Exception:
        return None
    return None


def _jpeg_dc_average(data: bytes):
    """Color medio de un JPEG baseline sin decodificarlo entero.

    El coeficiente DC de cada bloque 8x8 es 8 veces la media de
    las muestras del bloque (ya desplazadas -128), dividido por
    el paso de cuantización DC. Recorrer el flujo Huffman
    saltando los coeficientes AC da, por MCU, el color medio de
    esa zona: más que suficiente para teñir el fondo del
    reproductor. Cualquier desviación del formato esperado
    devuelve None y la interfaz usa el degradado por defecto.
    """
    pos = 2
    huff = {}
    quant00 = {}
    components = []
    table_sel = {}
    scan_data = None
    width = height = 0
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        length = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        segment = data[pos + 4:pos + 2 + length]
        if marker == 0xDA:  # SOS
            count = segment[0]
            for i in range(count):
                cid = segment[1 + i * 2]
                sel = segment[2 + i * 2]
                table_sel[cid] = (sel >> 4, sel & 0x0F)
            scan_data = data[pos + 2 + length:]
            break
        if marker == 0xDB:  # DQT
            cursor = 0
            while cursor < len(segment):
                precision = segment[cursor] >> 4
                table_id = segment[cursor] & 0x0F
                if precision:
                    quant00[table_id] = struct.unpack(
                        ">H", segment[cursor + 1:cursor + 3]
                    )[0]
                    cursor += 1 + 128
                else:
                    quant00[table_id] = segment[cursor + 1]
                    cursor += 1 + 64
        elif marker == 0xC4:  # DHT
            cursor = 0
            while cursor < len(segment):
                key = (segment[cursor] >> 4, segment[cursor] & 0x0F)
                bits = list(segment[cursor + 1:cursor + 17])
                total = sum(bits)
                vals = list(segment[cursor + 17:cursor + 17 + total])
                huff[key] = _build_huffman(bits, vals)
                cursor += 17 + total
        elif marker == 0xC0:  # SOF0
            height, width = struct.unpack(">HH", segment[1:5])
            count = segment[5]
            components = []
            for i in range(count):
                components.append({
                    "id": segment[6 + i * 3],
                    "h": segment[7 + i * 3] >> 4,
                    "v": segment[7 + i * 3] & 0x0F,
                    "tq": segment[8 + i * 3],
                })
        pos += 2 + length
    if scan_data is None or len(components) < 3:
        return None

    clean = bytearray()
    i = 0
    while i < len(scan_data):
        byte = scan_data[i]
        if byte == 0xFF and i + 1 < len(scan_data) \
                and scan_data[i + 1] == 0x00:
            clean.append(0xFF)
            i += 2
        elif byte == 0xFF:
            break
        else:
            clean.append(byte)
            i += 1
    reader = _BitReader(bytes(clean))
    h_max = max(c["h"] for c in components)
    v_max = max(c["v"] for c in components)
    mcu_x = (width + 8 * h_max - 1) // (8 * h_max)
    mcu_y = (height + 8 * v_max - 1) // (8 * v_max)

    def decode_dc(table) -> int:
        category = _decode_symbol(reader, table)
        if category == 0:
            return 0
        value = reader.read(category)
        if value < (1 << (category - 1)):
            value -= (1 << category) - 1
        return value

    def skip_block_ac(ac_table) -> None:
        for _ in range(63):
            symbol = _decode_symbol(reader, ac_table)
            run = symbol >> 4
            size = symbol & 0x0F
            if size == 0:
                if run != 15:
                    return  # EOB
                continue  # ZRL: 16 ceros
            reader.read(size)

    predictors = [0] * len(components)
    totals = [0.0, 0.0, 0.0]
    blocks = 0
    mcu_total = mcu_x * mcu_y
    if mcu_total > 8192:
        return None
    for _index in range(mcu_total):
        dc_values = []
        for ci, comp in enumerate(components):
            dc_tab_id, ac_tab_id = table_sel.get(comp["id"], (0, 0))
            dc_table = huff.get((0, dc_tab_id))
            ac_table = huff.get((1, ac_tab_id))
            if dc_table is None or ac_table is None:
                return None
            block_dc = predictors[ci]
            for _block in range(comp["h"] * comp["v"]):
                block_dc = predictors[ci] + decode_dc(dc_table)
                predictors[ci] = block_dc
                skip_block_ac(ac_table)
            dc_values.append((block_dc, comp["tq"]))
        if len(dc_values) >= 3:
            means = []
            for value, tq in dc_values[:3]:
                step = quant00.get(tq, 1) or 1
                means.append(value * step / 8 + 128)
            y_val, cb_val, cr_val = means
            totals[0] += y_val + 1.402 * (cr_val - 128)
            totals[1] += y_val - 0.34414 * (cb_val - 128) \
                - 0.71414 * (cr_val - 128)
            totals[2] += y_val + 1.772 * (cb_val - 128)
            blocks += 1
    if not blocks:
        return None
    return tuple(
        max(0, min(255, int(round(total / blocks))))
        for total in totals
    )
