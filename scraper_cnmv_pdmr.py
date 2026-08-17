"""
Scraper de operaciones de personas con responsabilidades de direccion (PDMR)
de la CNMV para una lista de empresas cotizadas.

Para cada empresa, recorre el listado paginado de
https://www.cnmv.es/portal/consultas/directivos-resultado (mas reciente
primero), descarga el PDF de cada notificacion y extrae los datos de la
operacion, limitando la consulta a los ultimos MESES_HISTORICO meses.
Guarda todo en un unico CSV (operaciones_insiders.csv) con una columna
adicional que identifica la empresa consultada.
"""
import calendar
import csv
import random
import re
import sys
import time
from datetime import date, datetime
from io import BytesIO

import pdfplumber
import requests
from bs4 import BeautifulSoup

sys.stdout.reconfigure(encoding="utf-8")

# Empresa -> NIF tal como lo acepta el buscador de la CNMV
# (Denominacion Social / LEI equivalen a este NIF en el formulario web)
# Ibex 35 completo, segun ficha oficial de BME (bolsasymercados.es),
# datos a 19/12/2025, sin cambios en las revisiones de 23/03/2026 y
# 22/06/2026. NIFs verificados uno a uno contra directivos-resultado.aspx.
EMPRESAS = [
    ("Telefónica", "A28015865"),
    ("Banco Santander", "A39000013"),
    ("BBVA", "A48265169"),
    ("Iberdrola", "A-48010615"),
    ("Inditex", "A-15075062"),
    ("Repsol", "A78374725"),
    ("CaixaBank", "A08663619"),
    ("Naturgy", "A08015497"),
    ("ACS", "A-28004885"),
    # Ferrovial se traslado a Paises Bajos en 2023 (ahora Ferrovial SE /
    # N.V.). Desde entonces ya no reporta operaciones PDMR a la CNMV, sino
    # al regulador holandes (AFM). El NIF antiguo solo tiene historico
    # hasta abril de 2023, asi que se omite de esta consulta.
    ("Ferrovial", None),
    ("Amadeus IT", "A-84236934"),
    ("Aena", "A86212420"),
    ("IAG", "A85845535"),
    ("Cellnex", "A64907306"),
    ("Banco Sabadell", "A08000143"),
    ("Endesa", "A-28023430"),
    ("Bankinter", "A28157360"),
    ("Acciona", "A08001851"),
    ("Redeia", "A-78003662"),
    ("Mapfre", "A08055741"),
    ("Merlin Properties", "A86977790"),
    ("Indra", "A-28599033"),
    # Entidad matriz domiciliada en Luxemburgo. Tiene NIF valido en la CNMV
    # pero su ultima notificacion PDMR registrada es de mayo de 2020: es
    # posible que las operaciones de sus insiders se reporten al regulador
    # luxemburgues (CSSF) en vez de a la CNMV. Se mantiene en la lista por
    # si retoma notificaciones, pero es normal que de 0 resultados.
    ("ArcelorMittal", "N0181056C"),
    ("Unicaja", "A93139053"),
    ("Grifols", "A58389123"),
    ("Fluidra", "A-17728593"),
    ("Enagás", "A-28294726"),
    ("Logista", "A87008579"),
    ("Sacyr", "A-28013811"),
    ("Acerinox", "A-28250777"),
    ("Puig Brands", "A66674904"),
    ("Colonial", "A-28027399"),
    ("Rovi", "A-28041283"),
    ("Solaria", "A83511501"),
    ("Acciona Energía", "A85483311"),
]

MESES_HISTORICO = 6
CSV_SALIDA = "operaciones_insiders.csv"
PAUSA_MIN = 1.0
PAUSA_MAX = 2.0
MAX_PAGINAS_POR_EMPRESA = 300  # limite de seguridad, evita bucles infinitos

BASE_LISTADO = "https://www.cnmv.es/portal/consultas/directivos-resultado.aspx"
HEADERS = {"User-Agent": "Mozilla/5.0"}

CAMPOS_CSV = [
    "empresa_consulta",
    "fecha_notificacion",
    "empresa",
    "declarante",
    "cargo",
    "motivo",
    "num_registro",
    "isin",
    "instrumento",
    "naturaleza_operacion",
    "fecha_operacion",
    "lugar",
    "volumen",
    "precio_unitario",
    "divisa",
    "importe_total",
    "url_pdf",
]

sesion = requests.Session()
sesion.headers.update(HEADERS)


def pausa():
    time.sleep(random.uniform(PAUSA_MIN, PAUSA_MAX))


def hace_meses(fecha, meses):
    mes = fecha.month - meses
    anio = fecha.year
    while mes <= 0:
        mes += 12
        anio -= 1
    dia = min(fecha.day, calendar.monthrange(anio, mes)[1])
    return date(anio, mes, dia)


def obtener_filas_pagina(nif, page):
    resp = sesion.get(BASE_LISTADO, params={"nif": nif, "lang": "es", "page": page}, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    filas = []
    for row in soup.select('li[id$="elementoPrimerNivel"]'):
        fecha_el = row.select_one('li[id$="liFechaRegistro"]')
        fecha = fecha_el.get_text(strip=True) if fecha_el else None

        empresa_el = row.select_one('a[id$="hlTituloCabecera"] span')
        empresa = empresa_el.get_text(strip=True) if empresa_el else None

        declarante_el = row.select_one('span[id$="descripcionSubtituloCabecera"]')
        declarante_raw = declarante_el.get_text(strip=True) if declarante_el else ""
        declarante = declarante_raw.split(":", 1)[-1].strip() if ":" in declarante_raw else declarante_raw

        pdf_link_el = row.select_one('a[id$="subtituloRegistroEnlace"]')
        pdf_url = pdf_link_el["href"] if pdf_link_el else None

        num_registro = None
        for li in row.find_all("li"):
            texto = li.get_text(strip=True)
            if texto.startswith("Número de registro") or texto.startswith("Numero de registro"):
                num_registro = texto.split(":", 1)[-1].strip()
                break

        if pdf_url:
            filas.append(
                {
                    "fecha_notificacion": fecha,
                    "empresa": empresa,
                    "declarante": declarante,
                    "num_registro": num_registro,
                    "url_pdf": pdf_url,
                }
            )
    return filas


def campo_tras_etiqueta(texto, patron_etiqueta):
    lineas = texto.splitlines()
    for i, linea in enumerate(lineas):
        if re.search(patron_etiqueta, linea, re.IGNORECASE):
            for siguiente in lineas[i + 1:]:
                siguiente = siguiente.strip()
                if siguiente:
                    return siguiente
    return None


def descargar_y_parsear_pdf(url):
    resp = sesion.get(url, timeout=30)
    resp.raise_for_status()

    with pdfplumber.open(BytesIO(resp.content)) as pdf:
        pagina1 = pdf.pages[0]
        pagina2 = pdf.pages[1] if len(pdf.pages) > 1 else pdf.pages[0]

        texto1 = pagina1.extract_text() or ""

        cargo = campo_tras_etiqueta(texto1, r"Cargo\s*-\s*posici")

        motivo = None
        if re.search(r"\[\s*[√xX]\s*\]\s*Persona con responsabilidad", texto1):
            motivo = "Persona con responsabilidad de direccion (PDMR)"
        elif re.search(r"\[\s*[√xX]\s*\]\s*Persona estrechamente", texto1):
            motivo = "Persona estrechamente vinculada"

        operacion = {}
        tablas = pagina2.extract_tables()
        if tablas:
            tabla = tablas[0]
            fila_datos = tabla[1] if len(tabla) > 1 else None
            if fila_datos and len(fila_datos) >= 8:
                celdas = [c.strip() if c else c for c in fila_datos]
                operacion = {
                    "isin": celdas[0],
                    "instrumento": celdas[1],
                    "naturaleza_operacion": celdas[2],
                    "fecha_operacion": celdas[3],
                    "lugar": celdas[4],
                    "volumen": celdas[5],
                    "precio_unitario": celdas[6],
                    "divisa": celdas[7],
                }

        return {"cargo": cargo, "motivo": motivo, **operacion}


def calcular_importe(operacion):
    try:
        vol = float(operacion["volumen"].replace(",", "."))
        precio = float(operacion["precio_unitario"].replace(",", "."))
        return round(vol * precio, 2)
    except (KeyError, TypeError, ValueError):
        return None


def procesar_empresa(nombre_empresa, nif, fecha_limite, writer, f):
    print(f"\n=== {nombre_empresa} (nif={nif}) ===")

    total_filas = 0
    page = 0
    while page < MAX_PAGINAS_POR_EMPRESA:
        filas = obtener_filas_pagina(nif, page)
        if not filas:
            print(f"  Pagina {page}: sin mas notificaciones, fin del listado")
            break

        pausa()

        alcanzado_limite = False
        for fila in filas:
            try:
                fecha_fila = datetime.strptime(fila["fecha_notificacion"], "%d/%m/%Y").date()
            except (ValueError, TypeError):
                fecha_fila = None

            if fecha_fila and fecha_fila < fecha_limite:
                alcanzado_limite = True
                break

            print(f"  Pagina {page}: {fila['num_registro']} - {fila['declarante']} ({fila['fecha_notificacion']})")
            try:
                datos_pdf = descargar_y_parsear_pdf(fila["url_pdf"])
            except Exception as exc:
                print(f"    AVISO: no se pudo procesar el PDF ({exc})")
                datos_pdf = {}
            pausa()

            importe = calcular_importe(datos_pdf)

            registro = {
                "empresa_consulta": nombre_empresa,
                "fecha_notificacion": fila["fecha_notificacion"],
                "empresa": fila["empresa"],
                "declarante": fila["declarante"],
                "cargo": datos_pdf.get("cargo"),
                "motivo": datos_pdf.get("motivo"),
                "num_registro": fila["num_registro"],
                "isin": datos_pdf.get("isin"),
                "instrumento": datos_pdf.get("instrumento"),
                "naturaleza_operacion": datos_pdf.get("naturaleza_operacion"),
                "fecha_operacion": datos_pdf.get("fecha_operacion"),
                "lugar": datos_pdf.get("lugar"),
                "volumen": datos_pdf.get("volumen"),
                "precio_unitario": datos_pdf.get("precio_unitario"),
                "divisa": datos_pdf.get("divisa"),
                "importe_total": importe,
                "url_pdf": fila["url_pdf"],
            }
            writer.writerow(registro)
            f.flush()
            total_filas += 1

        if alcanzado_limite:
            print(f"  Notificacion anterior a {fecha_limite.strftime('%d/%m/%Y')}: fin de la consulta para esta empresa")
            break

        page += 1

    print(f"  Total {nombre_empresa}: {total_filas} operaciones")
    return total_filas


def main():
    fecha_limite = hace_meses(date.today(), MESES_HISTORICO)
    print(f"Descargando operaciones desde {fecha_limite.strftime('%d/%m/%Y')} hasta hoy")

    with open(CSV_SALIDA, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CAMPOS_CSV)
        writer.writeheader()

        total_general = 0
        for nombre_empresa, nif in EMPRESAS:
            if not nif:
                print(f"\n=== {nombre_empresa} ===")
                print("  Sin NIF activo en la CNMV (ver comentario en EMPRESAS) - se omite")
                continue
            total_general += procesar_empresa(nombre_empresa, nif, fecha_limite, writer, f)

    print(f"\nListo. {total_general} operaciones guardadas en {CSV_SALIDA}")


if __name__ == "__main__":
    main()
