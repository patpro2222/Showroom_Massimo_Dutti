# Showroom XR · Máximo Duty

## Abrir
Doble clic en **`iniciar_showroom.bat`** → abre `http://localhost:8000`.
(Equivale a `python sync_renders.py --serve --open`.) No abras `index.html` con doble clic: la galería y el estado de descargas necesitan un servidor.

## Archivos
| Archivo | Para qué |
|---|---|
| `index.html` | Sitio completo (HTML + CSS + JS). |
| `sync_renders.py` | Escanea `Renders/` y regenera `renders.json`. |
| `renders.json` | Índice de la galería (no editar a mano salvo `title`/`caption`). |
| `iniciar_showroom.bat` | Servidor local + sincronización automática. |

## Tareas frecuentes (todo en `index.html`, bloque `<script>` superior)
- **Textos de marca / logo** → objeto `BRAND`. El logo actual es `MassimoDutti_Logo/MassimoDutti_Logo.svg`
  (se colorea solo: blanco en portada y footer, negro en la cabecera). Si lo cambias, ajusta `--logo-ratio` en `:root`.
  La carpeta `__MACOSX` son metadatos de macOS del zip; se puede borrar sin problema.
- **Colores y tipografías** → bloque `:root` al inicio del `<style>`.
- **Paleta y moodboard (Identidad)** → `BRAND.identity` (`palette`, `moodboard`, `materials`). Las fotos de
  materiales están en `assets/materiales/`; cada pieza del moodboard se coloca con `x, y, w, h` en %.
- **Añadir un modelo XR** → copia su carpeta de frames al proyecto y duplica un objeto en `XR_MODELS`
  (`folder`, `format`, `framesX`, `framesY`, `naming`, `startView`, `keyViews`).
- **Enlazar descargas** → campo `downloads` de cada modelo (o `PROJECT_DOWNLOADS`). `file: ""` = "Pendiente".
- **Renders de la tienda** → `Renders/Renders Generales/`. Prefijos `01_`, `02_` controlan el orden.
- **Portada (video)** → si la carpeta `Videos/` tiene videos (.mp4/.webm), se reproducen uno tras otro en
  bucle en lugar del carrusel. El sonido se activa con el primer clic/tecla (o el botón "Activar sonido"),
  baja al hacer scroll y se silencia y pausa al salir de la portada. Ajustes en `BRAND.hero.video`.
  Si no hay videos, se usa el carrusel de imágenes.
- **Portada (carrusel, respaldo)** → recorre todas las imágenes de `Renders/` (generales y muebles, sin fichas ni XR),
  5 s cada una. Las nuevas aparecen solas en ≤ 1 min. Ajustes en `BRAND.hero.slideshow`.
  Una imagen con "KeyVisual" en el nombre (o `BRAND.hero.background`) va primero.
- **Mobiliario (posts con ficha técnica)** → `Renders/Renders de Cada mueble/`:
  - Una **carpeta por mueble** (varios renders + ficha) o una **imagen suelta** por mueble.
  - Medidas en el nombre: `Mesa_Exhibidora_120x60x90cm` (ancho x fondo x alto).
  - Ficha técnica: imagen con "ficha", "acot", "cota" o "plano" en el nombre, o un PDF dentro de la carpeta.
  - `muebles.txt`: nombre, medidas, materiales, productos y descripción. Al agregar un mueble se añade su
    bloque solo; el orden de los bloques es el orden de los posts. **No pongas `#` delante de los bloques**
    (las líneas con `#` se ignoran). Un bloque sin imagen se muestra como "Render pendiente".
- Con el servidor del `.bat` todo se actualiza al recargar; con otro servidor, ejecuta `python sync_renders.py`.

## Notas sobre los frames actuales (todo dentro de `XR General/`)
- `XR General/XR/_temp_KeyShotXR_0` → XR 01: 180 PNG = 18 horizontales × 10 verticales (`1.png` … `180.png`).
- `XR General/XR 2/_temp_KeyShotXR_0` → XR 02: 324 JPG = 18 × 18.
- `XR General/XR 3/…` → XR 03: pendiente; ajusta `folder`, `format`, `framesX`, `framesY` en `XR_MODELS`.
- Numeración por filas: 1–18 = fila más baja (vista desde abajo), la última fila = vista superior.
- Las carpetas `Showroom.N` están incompletas; si KeyShot borra `_temp_…`, vuelve a exportar y cambia
  `folder` + `naming: { pattern: "{row}_{col}" }`.
