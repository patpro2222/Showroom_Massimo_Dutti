#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sync_renders.py · Sincroniza la carpeta ./Renders/ con renders.json
===================================================================

¿Por qué existe?
  Un navegador no puede listar el contenido de una carpeta por seguridad.
  index.html lee el archivo "renders.json"; este script escanea la carpeta de
  renders y regenera ese índice por ti. Sin dependencias extra (Python 3.8+).

USO (desde la carpeta del proyecto)
  python sync_renders.py                 → genera renders.json una vez
  python sync_renders.py --watch         → lo regenera solo al detectar cambios
  python sync_renders.py --serve         → servidor local http://localhost:8000
                                           + regeneración automática (recomendado)
  python sync_renders.py --serve --open  → igual, y abre el navegador
  También puedes hacer doble clic en "iniciar_showroom.bat".

ESTRUCTURA DE LA CARPETA Renders/
  Renders/
  ├── Renders Generales/            → renders de la tienda completa (galería)
  │     01_fachada.png
  │     02_interior_escenario.png
  ├── Renders de Cada mueble/       → un "post" por mueble (carrusel lateral)
  │     muebles.txt                 → descripción, medidas y materiales (lo editas tú)
  │     Mesa_Exhibidora_120x60x90cm/      ← opción A: una carpeta por mueble
  │         render_1.png
  │         render_2.png
  │         ficha_tecnica.png       ← "ficha", "acot", "cota" o "plano" en el nombre
  │         acotaciones.pdf         ← los PDF se enlazan como ficha técnica
  │     Perchero_80x45x170cm.png    ← opción B: imagen suelta = un mueble
  └── KeyVisual.png                 → (opcional) imagen principal de la portada

MEDIDAS EN EL NOMBRE DEL ARCHIVO O CARPETA
  Formato: ancho x fondo x alto + unidad, por ejemplo  "Banca_150x45x45cm".
  También vale "1.2x0.6x0.9m" o "120 x 60 x 90". Si escribes medidas en
  muebles.txt, esas tienen prioridad.

muebles.txt
  Se crea solo. Cada vez que agregas un mueble nuevo, el script AÑADE su bloque
  al final (con las medidas del nombre ya escritas). Nunca borra ni cambia lo
  que tú escribiste. El orden de los bloques = orden de los posts en la web.

GALERÍA GENERAL
  Si editas "title" o "caption" de un render general dentro de renders.json,
  se conservan. Usa prefijos "01_", "02_" para ordenar.
"""

import argparse
import contextlib
import http.server
import json
import os
import re
import socket
import socketserver
import struct
import sys
import threading
import unicodedata
import webbrowser
from datetime import datetime
from functools import partial
from pathlib import Path

# ─── CONFIGURACIÓN ────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent          # carpeta del proyecto (donde está index.html)
RENDERS_DIR_NAMES = ["Renders", "renders"]      # se usa la primera que exista
# Subcarpetas: se reconocen por estas palabras clave (sin importar mayúsculas)
GENERALES_KEYWORDS = ["general"]                # "Renders Generales"
MUEBLES_KEYWORDS = ["mueble", "mobiliario"]     # "Renders de Cada mueble"
MUEBLES_TXT = "muebles.txt"                     # fichas editables dentro de la carpeta de muebles
INDEX_FILE = ROOT / "renders.json"              # índice que lee la página
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif"}
VIDEOS_DIR_NAMES = ["Videos", "videos", "Video", "video"]  # videos de fondo de la portada
VIDEO_EXT = {".mp4", ".webm", ".m4v", ".mov"}
DOC_EXT = {".pdf"}
FICHA_WORDS = ["ficha", "acot", "cota", "plano", "tecnic", "medida"]  # imagen = ficha técnica
KEYVISUAL_WORDS = ["keyvisual", "key visual", "key_visual", "key-visual"]
WATCH_INTERVAL = 2.0                            # segundos entre revisiones en --watch
# ──────────────────────────────────────────────────────────────────────────────

MEASURE_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*[x×X]\s*(\d+(?:[.,]\d+)?)(?:\s*[x×X]\s*(\d+(?:[.,]\d+)?))?\s*(mm|cm|m)?(?![a-z])",
    re.IGNORECASE,
)

TXT_HEADER = """\
# ====================================================================
#  FICHAS DE MUEBLES · Showroom Massimo Dutti
# ====================================================================
#  Cada bloque empieza con [nombre de la carpeta o archivo del mueble],
#  exactamente como está en esta carpeta (las medidas del nombre pueden
#  omitirse). Debajo, rellena los campos que quieras; los vacíos no se
#  muestran en la web.
#
#    nombre:      nombre visible (si se deja vacío, se usa el del archivo)
#    medidas:     ancho x fondo x alto + unidad   →  120 x 60 x 90 cm
#    materiales:  Roble natural, acero pulido, vidrio templado
#    productos:   qué se exhibe en el mueble
#    descripcion: texto breve (una o dos frases)
#    ficha:       (opcional) PDF o imagen de la ficha, ej. Acotaciones.pdf
#
#  • El orden de los bloques es el orden de los posts en la web.
#  • Las líneas que empiezan con # son comentarios.
#  • Al agregar un mueble nuevo, el script añade su bloque al final
#    solo; no toca lo que ya escribiste. Guarda y recarga la página.
# ====================================================================
"""

FIELD_ALIASES = {
    "nombre": "nombre", "titulo": "nombre", "name": "nombre",
    "medidas": "medidas", "dimensiones": "medidas", "medida": "medidas",
    "materiales": "materiales", "material": "materiales",
    "productos": "productos", "producto": "productos",
    "descripcion": "descripcion", "description": "descripcion",
    "ficha": "ficha", "ficha tecnica": "ficha", "acotaciones": "ficha",
    "categoria": "categoria",
}


# ───────────────────────────── utilidades ─────────────────────────────
def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def norm_key(s: str) -> str:
    """Clave para relacionar carpeta/archivo con su bloque del TXT (ignora medidas, acentos, _ y mayúsculas)."""
    s = strip_accents(Path(s).stem if Path(s).suffix.lower() in IMAGE_EXT | DOC_EXT else s).lower()
    s = MEASURE_RE.sub(" ", s)
    s = re.sub(r"^\d+[\s._-]+", "", s)          # prefijo de orden "01_"
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def pretty_name(raw: str) -> str:
    s = MEASURE_RE.sub(" ", Path(raw).stem if Path(raw).suffix else raw)
    s = re.sub(r"^\d+[\s._-]+", "", s)
    s = " ".join(s.replace("_", " ").replace("-", " ").split())
    return s[:1].upper() + s[1:] if s else raw


def title_from(name: str) -> str:
    return " ".join(Path(name).stem.replace("_", " ").replace("-", " ").split())


def parse_measures(text: str):
    """'120x60x90cm' → {'valores': [120, 60, 90], 'unidad': 'cm', 'texto': '120 × 60 × 90 cm'}"""
    if not text:
        return None
    m = MEASURE_RE.search(text)
    if not m:
        return {"texto": text.strip()} if text.strip() else None
    vals = [v.replace(",", ".") for v in m.groups()[:3] if v]
    nums = [float(v) if "." in v else int(v) for v in vals]
    nums = [int(n) if isinstance(n, float) and n.is_integer() else n for n in nums]  # 80.0 → 80
    unit = (m.group(4) or "cm").lower()
    return {"valores": nums, "unidad": unit, "texto": " × ".join(str(n) for n in nums) + f" {unit}"}


def name_measures(name: str):
    """Medidas tomadas de un nombre de archivo/carpeta: solo si de verdad hay números (120x60...)."""
    m = parse_measures(name)
    return m if m and "valores" in m else None


def image_size(path: Path):
    """Ancho y alto de PNG/JPEG/WebP/GIF sin librerías externas. None si no puede."""
    try:
        with path.open("rb") as f:
            head = f.read(32)
            if head.startswith(b"\x89PNG\r\n\x1a\n"):
                return struct.unpack(">II", head[16:24])
            if head[:6] in (b"GIF87a", b"GIF89a"):
                return struct.unpack("<HH", head[6:10])
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                chunk = head[12:16]
                if chunk == b"VP8X":
                    w = int.from_bytes(head[24:27], "little") + 1
                    f.seek(27); h = int.from_bytes(f.read(3), "little") + 1
                    return w, h
                if chunk == b"VP8 ":
                    f.seek(26); w, h = struct.unpack("<HH", f.read(4))
                    return w & 0x3FFF, h & 0x3FFF
                if chunk == b"VP8L":
                    f.seek(21); b = f.read(4)
                    w = 1 + (((b[1] & 0x3F) << 8) | b[0])
                    h = 1 + (((b[3] & 0xF) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
                    return w, h
            if head[:2] == b"\xff\xd8":  # JPEG: recorre segmentos hasta SOFn
                f.seek(2)
                while True:
                    marker = f.read(2)
                    if len(marker) < 2 or marker[0] != 0xFF:
                        return None
                    if marker[1] in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                        f.read(3)
                        h, w = struct.unpack(">HH", f.read(4))
                        return w, h
                    length = struct.unpack(">H", f.read(2))[0]
                    f.seek(length - 2, 1)
    except Exception:
        pass
    return None


def web_path(p: Path) -> str:
    """Ruta relativa a index.html con barras normales."""
    return p.relative_to(ROOT).as_posix()


def image_item(p: Path, extra=None) -> dict:
    item = {"src": web_path(p), "file": p.name}
    size = image_size(p)
    if size:
        item["width"], item["height"] = size
    if extra:
        item.update(extra)
    return item


def is_ficha(name: str) -> bool:
    n = strip_accents(name).lower()
    return any(w in n for w in FICHA_WORDS)


def is_keyvisual(name: str) -> bool:
    n = strip_accents(name).lower()
    return any(w in n for w in KEYVISUAL_WORDS)


# ───────────────────────────── carpetas ─────────────────────────────
def find_renders_dir() -> Path:
    for name in RENDERS_DIR_NAMES:
        p = ROOT / name
        if p.is_dir():
            return p
    p = ROOT / RENDERS_DIR_NAMES[0]
    p.mkdir(exist_ok=True)
    return p


def find_subdir(renders_dir: Path, keywords, default_name: str) -> Path:
    for p in sorted(renders_dir.iterdir()):
        if p.is_dir() and any(k in strip_accents(p.name).lower() for k in keywords):
            return p
    p = renders_dir / default_name
    p.mkdir(exist_ok=True)
    return p


def list_images(folder: Path, recursive=False):
    it = folder.rglob("*") if recursive else folder.iterdir()
    files = [p for p in it if p.is_file() and p.suffix.lower() in IMAGE_EXT and not p.name.startswith(".")]
    return sorted(files, key=lambda p: natural_key(str(p.relative_to(folder))))


# ───────────────────────────── muebles.txt ─────────────────────────────
def read_txt(path: Path):
    """Devuelve lista ordenada de (clave_original, {campo: valor})."""
    blocks, current = [], None
    if not path.exists():
        return blocks
    for raw in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\[(.+)\]$", line)
        if m:
            current = (m.group(1).strip(), {})
            blocks.append(current)
            continue
        if current and ":" in line:
            k, v = line.split(":", 1)
            field = FIELD_ALIASES.get(strip_accents(k).strip().lower())
            if field:
                v = re.sub(r"\s*\(ancho x fondo x alto\)\s*$", "", v.strip(), flags=re.IGNORECASE)
                current[1][field] = v
    return blocks


def append_txt_blocks(path: Path, entries):
    """Añade al final los bloques de muebles nuevos (no reescribe nada existente)."""
    if not entries:
        return
    if not path.exists():  # archivo nuevo: UTF-8 con BOM para que el Bloc de notas lea bien los acentos
        path.write_text(TXT_HEADER, encoding="utf-8-sig", newline="\n")
    with path.open("a", encoding="utf-8", newline="\n") as f:
        for key, medidas in entries:
            f.write(f"\n[{key}]\n")
            f.write("nombre: \n")
            f.write(f"medidas: {medidas}\n")
            f.write("materiales: \n")
            f.write("productos: \n")
            f.write("descripcion: \n")
    print(f"[muebles] {len(entries)} bloque(s) nuevo(s) añadido(s) a {path.name}")


def resolve_ficha_path(value: str, folder: Path):
    """'ficha:' puede ser relativo a la carpeta del mueble, a la de muebles o al proyecto."""
    for base in (folder, folder.parent, ROOT):
        p = (base / value).resolve()
        if p.is_file() and ROOT in p.parents:
            return p
    return None


# ───────────────────────────── escaneo ─────────────────────────────
def scan_muebles(muebles_dir: Path):
    """Agrupa cada subcarpeta (o imagen suelta) como un mueble."""
    groups = []  # (clave_original, carpeta_base, [renders], [fichas_img], [docs])
    for p in sorted(muebles_dir.iterdir(), key=lambda x: natural_key(x.name)):
        if p.name.startswith(".") or p.name.lower() == MUEBLES_TXT:
            continue
        if p.is_dir():
            imgs = list_images(p, recursive=True)
            docs = sorted([d for d in p.rglob("*") if d.is_file() and d.suffix.lower() in DOC_EXT], key=lambda d: natural_key(d.name))
            renders = [i for i in imgs if not is_ficha(i.name)] or imgs[:1]
            fichas = [i for i in imgs if is_ficha(i.name) and i not in renders]
            if imgs or docs:
                groups.append((p.name, p, renders, fichas, docs))
        elif p.suffix.lower() in IMAGE_EXT and not is_ficha(p.name):
            # Imagen suelta: busca fichas sueltas con el mismo nombre base ("Mesa_ficha.png")
            base = norm_key(p.name)
            fichas = [q for q in list_images(muebles_dir) if is_ficha(q.name) and base and norm_key(q.name).startswith(base)]
            docs = [q for q in muebles_dir.iterdir() if q.is_file() and q.suffix.lower() in DOC_EXT and base and norm_key(q.name).startswith(base)]
            groups.append((p.name, muebles_dir, [p], fichas, docs))
    return groups


def build_muebles(muebles_dir: Path):
    txt_path = muebles_dir / MUEBLES_TXT
    blocks = read_txt(txt_path)
    txt_by_key = {norm_key(k): (i, v) for i, (k, v) in enumerate(blocks)}
    groups = scan_muebles(muebles_dir)

    new_blocks, muebles = [], []
    for raw_key, folder, renders, fichas, docs in groups:
        key = norm_key(raw_key)
        order, info = txt_by_key.get(key, (None, {}))
        # Medidas: TXT > nombre de carpeta/archivo > nombre del primer render
        from_name = name_measures(raw_key) or (name_measures(renders[0].name) if renders else None)
        medidas = parse_measures(info.get("medidas", "")) or from_name
        if order is None:
            txt_medidas = from_name["texto"].replace(" × ", " x ") if from_name and "valores" in from_name else ""
            new_blocks.append((Path(raw_key).stem if Path(raw_key).suffix.lower() in IMAGE_EXT else raw_key, txt_medidas))

        ficha_docs = [{"src": web_path(d), "file": d.name} for d in docs]
        ficha_imgs = [image_item(f, {"ficha": True}) for f in fichas]
        if info.get("ficha"):
            p = resolve_ficha_path(info["ficha"], folder if folder != muebles_dir else muebles_dir)
            if p is not None:
                if p.suffix.lower() in IMAGE_EXT:
                    ficha_imgs.append(image_item(p, {"ficha": True}))
                else:
                    ficha_docs.append({"src": web_path(p), "file": p.name})
            else:
                print(f"[muebles] aviso: no se encontró la ficha '{info['ficha']}' de [{raw_key}]")

        muebles.append({
            "id": re.sub(r"[^a-z0-9]+", "-", key).strip("-") or f"mueble-{len(muebles) + 1}",
            "clave": raw_key,
            "nombre": info.get("nombre") or pretty_name(raw_key),
            "medidas": medidas,
            "materiales": info.get("materiales", ""),
            "productos": info.get("productos", ""),
            "descripcion": info.get("descripcion", ""),
            "categoria": info.get("categoria", ""),
            "imagenes": [image_item(r) for r in renders] + ficha_imgs,
            "documentos": ficha_docs,
            "_orden": order if order is not None else 10_000 + len(muebles),
        })

    append_txt_blocks(txt_path, new_blocks)
    if not txt_path.exists():  # crea el TXT con instrucciones aunque aún no haya muebles
        txt_path.write_text(TXT_HEADER + "\n# Ejemplo (bórralo o úsalo de plantilla):\n# [Mesa_Exhibidora_120x60x90cm]\n"
                            "# nombre: Mesa exhibidora\n# medidas: 120 x 60 x 90 cm\n# materiales: Roble natural, acero negro\n"
                            "# productos: Accesorios de piel\n# descripcion: Mesa central para exhibir accesorios.\n", encoding="utf-8-sig")
        print(f"[muebles] creado {txt_path.relative_to(ROOT)}")

    found = {norm_key(g[0]) for g in groups}
    orphans = [k for k, _ in blocks if norm_key(k) not in found]
    if orphans:
        print(f"[muebles] {len(orphans)} mueble(s) del TXT aún sin render: {', '.join(orphans)}")
    # Los bloques del TXT sin imagen también se publican, marcados como "render pendiente"
    for i, (raw_key, info) in enumerate(blocks):
        if norm_key(raw_key) in found:
            continue
        docs, imgs = [], []
        if info.get("ficha"):
            p = resolve_ficha_path(info["ficha"], muebles_dir)
            if p is not None:
                (imgs if p.suffix.lower() in IMAGE_EXT else docs).append(
                    image_item(p, {"ficha": True}) if p.suffix.lower() in IMAGE_EXT else {"src": web_path(p), "file": p.name})
        muebles.append({
            "id": re.sub(r"[^a-z0-9]+", "-", norm_key(raw_key)).strip("-") or f"mueble-{len(muebles) + 1}",
            "clave": raw_key,
            "nombre": info.get("nombre") or pretty_name(raw_key),
            "medidas": parse_measures(info.get("medidas", "")) or name_measures(raw_key),
            "materiales": info.get("materiales", ""),
            "productos": info.get("productos", ""),
            "descripcion": info.get("descripcion", ""),
            "categoria": info.get("categoria", ""),
            "imagenes": imgs,
            "documentos": docs,
            "pendiente": True,
            "_orden": i,
        })

    muebles.sort(key=lambda m: m["_orden"])
    for m in muebles:
        del m["_orden"]
    return muebles


def load_previous_generales():
    try:
        data = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
        items = data.get("generales") or data.get("images") or []
        return {it.get("src"): it for it in items if isinstance(it, dict)}
    except Exception:
        return {}


def build_index(verbose=True) -> dict:
    renders_dir = find_renders_dir()
    generales_dir = find_subdir(renders_dir, GENERALES_KEYWORDS, "Renders Generales")
    muebles_dir = find_subdir(renders_dir, MUEBLES_KEYWORDS, "Renders de Cada mueble")
    prev = load_previous_generales()

    # Key Visual: imagen con "keyvisual" en el nombre (raíz de Renders o Generales)
    key_visual = None
    loose_root = list_images(renders_dir)
    for p in loose_root + list_images(generales_dir, recursive=True):
        if is_keyvisual(p.name):
            key_visual = image_item(p)
            break

    # Generales: carpeta de generales + imágenes sueltas en la raíz de Renders
    generales = []
    for p in list_images(generales_dir, recursive=True) + loose_root:
        if key_visual and web_path(p) == key_visual["src"]:
            continue
        old = prev.get(web_path(p), {})
        item = image_item(p, {
            "title": old.get("title") or title_from(p.name),
            "caption": old.get("caption", ""),
        })
        generales.append(item)

    muebles = build_muebles(muebles_dir)
    videos = scan_videos()

    data = {
        "_info": "Generado por sync_renders.py. En 'generales' puedes editar title/caption; los muebles se editan en muebles.txt.",
        "generated": datetime.now().isoformat(timespec="seconds"),
        "folders": {
            "generales": web_path(generales_dir) + "/",
            "muebles": web_path(muebles_dir) + "/",
            "mueblesTxt": web_path(muebles_dir / MUEBLES_TXT),
        },
        "keyVisual": key_visual,
        "generales": generales,
        "muebles": muebles,
        "videos": videos,
        "count": {"generales": len(generales), "muebles": len(muebles), "videos": len(videos)},
    }
    # Solo reescribe si cambió algo además de la fecha
    try:
        old = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
        old.pop("generated", None)
        changed = old != {k: v for k, v in data.items() if k != "generated"}
    except Exception:
        changed = True
    if changed:
        INDEX_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        if verbose:
            print(f"[renders] {len(generales)} render(s) generales · {len(muebles)} mueble(s) → {INDEX_FILE.name} actualizado")
    return data


def find_videos_dir():
    for name in VIDEOS_DIR_NAMES:
        p = ROOT / name
        if p.is_dir():
            return p
    return None


def scan_videos():
    """Videos de fondo de la portada: carpeta Videos/ (orden natural por nombre)."""
    d = find_videos_dir()
    if not d:
        return []
    files = [p for p in d.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXT and not p.name.startswith(".")]
    files.sort(key=lambda p: natural_key(str(p.relative_to(d).with_suffix(""))))  # "LA PLAYA" antes que "LA PLAYA (1)"
    return [{"src": web_path(p), "file": p.name, "title": title_from(p.name), "bytes": p.stat().st_size} for p in files]


def signature(renders_dir: Path):
    """Huella de Renders/ y Videos/ (imágenes, PDF, videos y muebles.txt) para detectar cambios."""
    out = []
    dirs = [renders_dir] + ([find_videos_dir()] if find_videos_dir() else [])
    for d in dirs:
        for p in d.rglob("*"):
            if p.is_file():
                st = p.stat()
                out.append((str(p), st.st_size, int(st.st_mtime)))
    return tuple(sorted(out))


def watch_loop(stop: threading.Event):
    renders_dir = find_renders_dir()
    last = None
    while not stop.is_set():
        try:
            sig = signature(renders_dir)
            if sig != last:
                build_index()
                last = signature(renders_dir)  # incluye el TXT si se le añadieron bloques
        except Exception as e:  # p. ej. un archivo a medio copiar
            print(f"[renders] aviso: {e}")
        stop.wait(WATCH_INTERVAL)


# ───────────────────────────── servidor ─────────────────────────────
_build_lock = threading.Lock()


class Handler(http.server.SimpleHTTPRequestHandler):
    """Servidor estático que regenera renders.json justo antes de entregarlo."""

    # HTTP/1.1 = conexiones reutilizables (keep-alive). Con cientos de frames XR
    # evita abrir una conexión nueva por imagen, que en Windows puede ser lento.
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        if self.path.split("?")[0].lstrip("/") == INDEX_FILE.name:
            with _build_lock:
                build_index(verbose=False)
        super().do_GET()

    def send_head(self):
        """Soporte de 'Range' (respuestas parciales 206): necesario para que los
        navegadores reproduzcan, adelanten y repitan videos con fluidez."""
        rng = self.headers.get("Range")
        path = self.translate_path(self.path)
        if not rng or os.path.isdir(path) or not os.path.isfile(path):
            return super().send_head()
        m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
        if not m:
            return super().send_head()
        size = os.path.getsize(path)
        start = int(m.group(1)) if m.group(1) else max(0, size - int(m.group(2) or 0))
        end = int(m.group(2)) if m.group(1) and m.group(2) else size - 1
        if start >= size:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        end = min(end, size - 1)
        f = open(path, "rb")
        f.seek(start)
        self._range_left = end - start + 1
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(self._range_left))
        self.end_headers()
        return f

    def copyfile(self, source, outputfile):
        left = getattr(self, "_range_left", None)
        if left is None:
            return super().copyfile(source, outputfile)
        try:
            while left > 0:
                chunk = source.read(min(64 * 1024, left))
                if not chunk:
                    break
                outputfile.write(chunk)
                left -= len(chunk)
        finally:
            self._range_left = None

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")  # los cambios se ven al recargar
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def log_message(self, fmt, *args):
        pass  # silencioso; quita esta función para ver cada petición


def serve(port: int, open_browser: bool):
    stop = threading.Event()
    threading.Thread(target=watch_loop, args=(stop,), daemon=True).start()
    handler = partial(Handler, directory=str(ROOT))

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True
        request_queue_size = 128   # el visor pide muchos frames a la vez

    class DualStackServer(Server):
        address_family = socket.AF_INET6  # IPv6 + IPv4: "localhost" responde rápido

        def server_bind(self):
            with contextlib.suppress(Exception):
                self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            super().server_bind()

    try:
        try:
            httpd = DualStackServer(("::", port), handler)
        except OSError:
            httpd = Server(("", port), handler)
    except OSError:
        print(f"El puerto {port} está ocupado. Prueba: python sync_renders.py --serve --port {port + 1}")
        sys.exit(1)
    url = f"http://localhost:{port}/"
    print(f"Showroom disponible en {url}   (Ctrl+C para detener)")
    print("Agrega renders o edita muebles.txt y recarga la página.")
    if open_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
    finally:
        stop.set()
        httpd.server_close()


def main():
    ap = argparse.ArgumentParser(description="Sincroniza ./Renders/ con renders.json para el showroom.")
    ap.add_argument("--watch", action="store_true", help="vigila la carpeta y regenera al detectar cambios")
    ap.add_argument("--serve", action="store_true", help="servidor local + regeneración automática")
    ap.add_argument("--port", type=int, default=8000, help="puerto del servidor (por defecto 8000)")
    ap.add_argument("--open", action="store_true", help="abre el navegador al iniciar el servidor")
    args = ap.parse_args()

    try:  # evita errores de acentos/flechas en consolas Windows antiguas
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    os.chdir(ROOT)
    if args.serve:
        build_index()
        serve(args.port, args.open)
    elif args.watch:
        print("Vigilando la carpeta de renders… (Ctrl+C para salir)")
        stop = threading.Event()
        try:
            watch_loop(stop)
        except KeyboardInterrupt:
            stop.set()
    else:
        data = build_index()
        print(f"[renders] Listo: {data['count']['generales']} generales · {data['count']['muebles']} muebles.")


if __name__ == "__main__":
    main()
