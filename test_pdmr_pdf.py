"""
Prueba: descarga un PDF de notificación PDMR de la CNMV y extrae los
campos principales de la operacion con pdfplumber.
"""
import re
import sys
from io import BytesIO

import pdfplumber
import requests

sys.stdout.reconfigure(encoding="utf-8")

PDF_URL = (
    "https://www.cnmv.es/webservices/verdocumento/ver"
    "?e=9NHMoBtrVKEIkFvIvlxg6e7UDQ%2b%2b3m6vKrnHhxTrYPP00jEuhbk%2bTc0vHNC%2bVxBv"
)


def download_pdf(url):
    headers = {"User-Agent": "Mozilla/5.0"}
    resp = requests.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    return BytesIO(resp.content)


def campo_tras_etiqueta(texto, patron_etiqueta):
    """Devuelve la primera linea no vacia que sigue a la linea que matchea el patron."""
    lineas = texto.splitlines()
    for i, linea in enumerate(lineas):
        if re.search(patron_etiqueta, linea, re.IGNORECASE):
            for siguiente in lineas[i + 1:]:
                siguiente = siguiente.strip()
                if siguiente:
                    return siguiente
    return None


def parse_pdmr_pdf(pdf_stream):
    with pdfplumber.open(pdf_stream) as pdf:
        pagina1 = pdf.pages[0]
        pagina2 = pdf.pages[1] if len(pdf.pages) > 1 else pdf.pages[0]

        texto1 = pagina1.extract_text() or ""

        declarante = campo_tras_etiqueta(texto1, r"Nombre y apellidos")
        cargo = campo_tras_etiqueta(texto1, r"Cargo\s*-\s*posici")
        emisor = campo_tras_etiqueta(texto1, r"^a\)\s*Identificaci")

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
            if fila_datos:
                celdas = [c.strip() if c else c for c in fila_datos]
                operacion = {
                    "isin": celdas[0],
                    "instrumento": celdas[1],
                    "naturaleza_operacion": celdas[2],
                    "fecha": celdas[3],
                    "lugar": celdas[4],
                    "volumen": celdas[5],
                    "precio_unitario": celdas[6],
                    "divisa": celdas[7],
                }

        return {
            "declarante": declarante,
            "cargo": cargo,
            "emisor": emisor,
            "motivo": motivo,
            **operacion,
        }


def importe_total(datos):
    try:
        vol = float(datos["volumen"].replace(",", "."))
        precio = float(datos["precio_unitario"].replace(",", "."))
        return vol * precio
    except (KeyError, TypeError, ValueError):
        return None


if __name__ == "__main__":
    pdf_stream = download_pdf(PDF_URL)
    datos = parse_pdmr_pdf(pdf_stream)

    print("=== Datos extraidos de la notificacion PDMR ===")
    print(f"Declarante (comprador/vendedor): {datos.get('declarante')}")
    print(f"Cargo: {datos.get('cargo')}")
    print(f"Motivo notificacion: {datos.get('motivo')}")
    print(f"Emisor: {datos.get('emisor')}")
    print(f"Tipo de operacion: {datos.get('naturaleza_operacion')}")
    print(f"Instrumento: {datos.get('instrumento')} (ISIN: {datos.get('isin')})")
    print(f"Fecha operacion: {datos.get('fecha')}")
    print(f"Lugar: {datos.get('lugar')}")
    print(f"Volumen: {datos.get('volumen')}")
    print(f"Precio unitario: {datos.get('precio_unitario')} {datos.get('divisa')}")

    importe = importe_total(datos)
    if importe is not None:
        print(f"Importe total (calculado): {importe:.2f} {datos.get('divisa')}")
    else:
        print("Importe total: no se pudo calcular")
