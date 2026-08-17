"""
Script puntual (no forma parte de la automatizacion semanal): descarga el
historico de 6 meses para las empresas del Ibex 35 que se acaban de anadir
a EMPRESAS y que todavia no tienen datos en operaciones_insiders.csv.

Escribe cada operacion en el CSV inmediatamente (append + flush), asi que
si se interrumpe a mitad no se pierde el progreso: al relanzarlo, la
deduplicacion por num_registro hace que se salte todo lo ya descargado y
continue solo con lo que falte.
"""
import csv
import sys
from datetime import date, datetime

import scraper_cnmv_pdmr as scraper

sys.stdout.reconfigure(encoding="utf-8")

NUEVAS_EMPRESAS = [
    "Amadeus IT", "Aena", "IAG", "Cellnex", "Banco Sabadell", "Endesa",
    "Bankinter", "Acciona", "Redeia", "Mapfre", "Merlin Properties",
    "Indra", "ArcelorMittal", "Unicaja", "Grifols", "Fluidra", "Enagás",
    "Logista", "Sacyr", "Acerinox", "Puig Brands", "Colonial", "Rovi",
    "Solaria", "Acciona Energía",
]

CSV_PATH = scraper.CSV_SALIDA
MESES_HISTORICO = 6


def cargar_num_registros_existentes(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        filas = list(csv.DictReader(f))
    return {f["num_registro"] for f in filas if f.get("num_registro")}


def main():
    fecha_limite = scraper.hace_meses(date.today(), MESES_HISTORICO)
    print(f"Descargando desde {fecha_limite.strftime('%d/%m/%Y')} hasta hoy para {len(NUEVAS_EMPRESAS)} empresas nuevas")

    num_registros_conocidos = cargar_num_registros_existentes(CSV_PATH)
    empresas_dict = dict(scraper.EMPRESAS)

    resumen = {}
    errores = {}
    total_nuevas = 0

    with open(CSV_PATH, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=scraper.CAMPOS_CSV)

        for nombre_empresa in NUEVAS_EMPRESAS:
            nif = empresas_dict.get(nombre_empresa)
            if not nif:
                print(f"\n=== {nombre_empresa} ===")
                print("  Sin NIF configurado, se omite")
                errores[nombre_empresa] = "sin NIF"
                continue

            print(f"\n=== {nombre_empresa} (nif={nif}) ===")
            total_empresa = 0
            page = 0
            try:
                while page < scraper.MAX_PAGINAS_POR_EMPRESA:
                    filas = scraper.obtener_filas_pagina(nif, page)
                    if not filas:
                        if page == 0:
                            print("  Sin ninguna notificacion en la CNMV (0 resultados)")
                        break
                    scraper.pausa()

                    alcanzado_limite = False
                    for fila in filas:
                        try:
                            fecha_fila = datetime.strptime(fila["fecha_notificacion"], "%d/%m/%Y").date()
                        except (ValueError, TypeError):
                            fecha_fila = None

                        if fecha_fila and fecha_fila < fecha_limite:
                            alcanzado_limite = True
                            break

                        if fila["num_registro"] in num_registros_conocidos:
                            continue

                        print(f"  {fila['num_registro']} - {fila['declarante']} ({fila['fecha_notificacion']})")
                        try:
                            datos_pdf = scraper.descargar_y_parsear_pdf(fila["url_pdf"])
                        except Exception as exc:
                            print(f"    AVISO: no se pudo procesar el PDF ({exc})")
                            datos_pdf = {}
                        scraper.pausa()

                        importe = scraper.calcular_importe(datos_pdf)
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
                        num_registros_conocidos.add(fila["num_registro"])
                        total_empresa += 1
                        total_nuevas += 1

                    if alcanzado_limite:
                        break
                    page += 1
            except Exception as exc:
                print(f"  ERROR procesando {nombre_empresa}: {exc}")
                errores[nombre_empresa] = str(exc)

            resumen[nombre_empresa] = total_empresa
            print(f"  Total {nombre_empresa}: {total_empresa} operaciones")

    print("\n" + "=" * 70)
    print("RESUMEN - EMPRESAS NUEVAS DEL IBEX 35")
    print("=" * 70)
    print(f"{'Empresa':25s} {'Operaciones (6 meses)':>22s}")
    print("-" * 70)
    for nombre_empresa in NUEVAS_EMPRESAS:
        n = resumen.get(nombre_empresa, 0)
        aviso = "  <-- 0 RESULTADOS" if n == 0 and nombre_empresa not in errores else ""
        if nombre_empresa in errores:
            aviso = f"  <-- ERROR: {errores[nombre_empresa]}"
        print(f"{nombre_empresa:25s} {n:>22d}{aviso}")
    print("-" * 70)
    print(f"Total operaciones nuevas añadidas en esta ejecucion: {total_nuevas}")


if __name__ == "__main__":
    main()
