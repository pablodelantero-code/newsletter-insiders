# Insiders Ibex — Newsletter de Insider Trading (Ibex 35 / Mercado Continuo)

Newsletter semanal en español que analiza las operaciones de compra/venta de
directivos y consejeros (*insider trading*) de empresas cotizadas españolas,
a partir de las notificaciones PDMR ("Personas con Responsabilidades de
Dirección") que estas empresas están obligadas a reportar a la CNMV.

## Qué es y por qué existe

La CNMV publica estas operaciones de forma pública y gratuita, pero en un
formato pensado para cumplimiento regulatorio (listados paginados + PDFs
individuales por notificación), no para lectura. No existe hoy una
newsletter en español dedicada específicamente a explicar esta señal de
forma accesible y periódica.

Este proyecto automatiza el proceso completo:

1. **Recolección** — scraping del listado PDMR de la CNMV para un conjunto
   de empresas seguidas, y extracción de los datos de cada operación desde
   el PDF de la notificación.
2. **Selección** — de todas las operaciones de la semana, identifica cuáles
   son relevantes según importe, cargo del insider, tipo de operación y
   patrones de compras/ventas repetidas.
3. **Redacción** — genera un borrador de newsletter en Markdown con esas
   operaciones, listo para revisión manual.

Es un proyecto en fase de automatización progresiva: primero se automatizó
el recolector, después la selección de qué es relevante. La redacción fina
y la decisión de publicar siguen siendo manuales.

## Instalación

Requiere Python 3.10+.

```bash
pip install -r requirements.txt
```

## Scripts

### `scraper_cnmv_pdmr.py` — carga inicial completa

Descarga el histórico completo (últimos ~6 meses) de operaciones PDMR para
todas las empresas definidas en `EMPRESAS`, y **sobrescribe**
`operaciones_insiders.csv` desde cero. Pensado para la primera ejecución del
proyecto o para reconstruir el CSV histórico si hiciera falta.

```bash
python scraper_cnmv_pdmr.py
```

### `backfill_ibex35.py` — backfill puntual de empresas nuevas

Script de un solo uso: cuando se añaden empresas nuevas a la lista
`EMPRESAS` de `scraper_cnmv_pdmr.py`, descarga su histórico y lo **añade**
(append, sin duplicar por `num_registro`) a `operaciones_insiders.csv`, sin
tocar los datos ya existentes de las demás empresas.

```bash
python backfill_ibex35.py
```

### `generar_newsletter_semanal.py` — ejecución semanal (el script principal)

Automatización de la rutina semanal:

1. Descarga solo las operaciones **nuevas** desde la última ejecución
   (evita re-descargar lo ya conocido, comparando por `num_registro`).
2. Actualiza `operaciones_insiders.csv` de forma incremental — cada
   operación nueva se escribe en el momento en que se encuentra, así que si
   la CNMV falla a mitad de proceso no se pierde lo ya scrapeado en esa
   ejecución.
3. Selecciona las operaciones más relevantes de la semana (importe, cargo,
   tipo de operación, patrones repetidos, varios insiders a la vez) y
   genera un borrador `newsletter_AAAA-MM-DD.md`.

```bash
python generar_newsletter_semanal.py

# Por defecto, si ya se generó una newsletter esta semana (semana ISO), no
# hace nada — pensado para lanzarse desde una tarea programada "al iniciar
# sesión" sin hora fija, sin generar duplicados si el equipo se enciende
# varias veces la misma semana. Para forzar una regeneración:
python generar_newsletter_semanal.py --forzar
```

`ejecutar_newsletter.bat` es un wrapper para lanzar este script desde el
Programador de tareas de Windows, con log a `log_ejecuciones.txt`.

### `test_pdmr_pdf.py`

Script de prueba/depuración: descarga un único PDF de notificación PDMR y
muestra por consola los campos extraídos, para verificar que el parseo
sigue funcionando si la CNMV cambia el formato del documento.

## Flujo de datos

```
CNMV (listado PDMR paginado + PDF por notificación)
        │  scraping (requests + BeautifulSoup) y parseo de PDF (pdfplumber)
        ▼
operaciones_insiders.csv   (histórico deduplicado por num_registro)
        │  selección por importe, cargo, tipo de operación y patrones
        ▼
newsletter_AAAA-MM-DD.md   (borrador en Markdown)
```

## ⚠️ Esto es un borrador, no un sistema de envío automático

`generar_newsletter_semanal.py` **no publica ni envía nada**. Su única
salida es un archivo Markdown local para revisión manual antes de
publicarlo donde corresponda (email, redes, etc.). No hay integración con
ningún proveedor de envío de correo ni credenciales de ningún tipo en este
repositorio.

## Fuente de datos

Todos los datos provienen de las notificaciones PDMR públicas de la
[CNMV](https://www.cnmv.es/) (Comisión Nacional del Mercado de Valores),
que las empresas cotizadas están legalmente obligadas a publicar. No se
accede a ninguna fuente privada ni se hace scraping de datos no públicos.
