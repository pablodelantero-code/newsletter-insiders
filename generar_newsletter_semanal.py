"""
Automatizacion semanal completa: descarga las operaciones PDMR nuevas de
la ultima semana para las empresas seguidas, actualiza el CSV historico
sin duplicar filas, y genera un borrador de newsletter en markdown con
las operaciones mas relevantes segun los criterios acordados.

No publica nada. Solo genera el archivo para revision manual.

Pensado para lanzarse desde una tarea programada que se dispara "al
iniciar sesion" (sin hora fija, ya que el PC no siempre esta encendido a
una hora concreta). Para evitar que se ejecute varias veces si el PC se
enciende y apaga varias veces la misma semana, el propio script comprueba
un marcador con la semana ISO de la ultima ejecucion y no hace nada si ya
se genero la newsletter esta semana. Usa --forzar para saltarte esa
comprobacion y regenerar aunque ya se haya ejecutado esta semana.

Uso: python generar_newsletter_semanal.py [--forzar]
"""
import csv
import math
import os
import re
import sys
from datetime import date, datetime, timedelta

import scraper_cnmv_pdmr as scraper

MARCADOR_SEMANA = ".ultima_ejecucion_semana.txt"
DIAS_VENTANA_SEMANA = 7
MESES_LOOKBACK_PATRONES = 6  # profundidad historica para detectar patrones repetidos
CSV_HISTORICO = scraper.CSV_SALIDA  # "operaciones_insiders.csv"
CAMPOS_CSV = scraper.CAMPOS_CSV

MAX_OTROS_MOVIMIENTOS = 4
MAX_PATRONES = 3

MESES_ES = [
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


# --------------------------------------------------------------------------
# 1-2. Scraping incremental + actualizacion del CSV sin duplicar
# --------------------------------------------------------------------------

def cargar_csv_existente(path):
    if not os.path.exists(path):
        return [], set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        filas = list(csv.DictReader(f))
    registrados = {f["num_registro"] for f in filas if f.get("num_registro")}
    return filas, registrados


def abrir_csv_incremental(path):
    """Abre el CSV en modo append para escritura incremental (writerow +
    flush por fila, igual que backfill_ibex35.py). Si el archivo no existe
    todavia, escribe la cabecera primero."""
    existe = os.path.exists(path)
    f = open(path, "a", newline="", encoding="utf-8-sig")
    writer = csv.DictWriter(f, fieldnames=CAMPOS_CSV)
    if not existe:
        writer.writeheader()
        f.flush()
    return f, writer


def descargar_operaciones_nuevas(fecha_limite, num_registros_conocidos, writer, f):
    """Recorre el listado de cada empresa desde la pagina mas reciente hasta
    fecha_limite. Salta las filas cuyo num_registro ya este en el CSV.

    Cada operacion nueva se escribe en el CSV inmediatamente (writerow +
    flush) segun se encuentra, no al final: si la CNMV falla a mitad de
    proceso (timeout, cambio de HTML, error 5xx), lo ya scrapeado en esta
    ejecucion queda guardado en disco."""
    nuevas = []
    for nombre_empresa, nif in scraper.EMPRESAS:
        if not nif:
            continue

        print(f"\n=== {nombre_empresa} (nif={nif}) ===")
        page = 0
        while page < scraper.MAX_PAGINAS_POR_EMPRESA:
            filas = scraper.obtener_filas_pagina(nif, page)
            if not filas:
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
                    print(f"  {fila['num_registro']} - {fila['declarante']}: ya estaba en el CSV, se omite")
                    continue

                print(f"  Nueva: {fila['num_registro']} - {fila['declarante']} ({fila['fecha_notificacion']})")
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
                writer.writerow({campo: registro.get(campo) for campo in CAMPOS_CSV})
                f.flush()
                nuevas.append(registro)
                num_registros_conocidos.add(fila["num_registro"])

            if alcanzado_limite:
                break
            page += 1

    return nuevas


# --------------------------------------------------------------------------
# 3. Seleccion de operaciones relevantes y generacion de la newsletter
# --------------------------------------------------------------------------

def normalizar_nombre(nombre):
    return re.sub(r"\s+", " ", (nombre or "")).strip().upper()


CONECTORES_MINUSCULA = {"de", "del", "la", "las", "los", "y", "e", "a", "traves", "través"}


def _es_abreviatura_legal(token):
    """Detecta siglas societarias tipo S.L., S.A.U., S.L.U., N.V. para no
    tocarlas al normalizar (no son parte del nombre de la persona)."""
    limpio = token.rstrip(",")
    return bool(re.fullmatch(r"[A-Z]{1,4}(\.[A-Z]{1,4}){1,3}\.?", limpio))


def _capitalizar_palabra(palabra):
    # respeta guiones: "GARCIA-CARRANZA" -> "Garcia-Carranza"
    partes = palabra.split("-")
    return "-".join(p[:1].upper() + p[1:].lower() if p else p for p in partes)


def normalizar_nombre_visual(nombre_crudo):
    """Convierte un nombre de declarante tal como lo da la CNMV (a menudo
    en MAYUSCULAS y con espacios irregulares) a formato 'Nombre Apellido'
    estandar para mostrarlo en el texto de la newsletter: capitaliza cada
    palabra, deja en minuscula los conectores (de, del, la, las, los, y...)
    salvo si son la primera palabra, y no toca siglas societarias
    (S.L., S.A.U., etc.), que se dejan tal cual.

    No inventa tildes que no esten ya en el dato original: "GARCIA" se
    normaliza a "Garcia", no a "García", porque no hay forma fiable de
    saber si faltaba la tilde en el origen.
    """
    if not nombre_crudo:
        return nombre_crudo

    texto = re.sub(r"\s+", " ", nombre_crudo).strip()
    palabras = texto.split(" ")

    resultado = []
    for i, palabra in enumerate(palabras):
        tiene_coma = palabra.endswith(",")
        sin_coma = palabra.rstrip(",")

        if _es_abreviatura_legal(palabra):
            resultado.append(palabra)
        elif sin_coma.lower() in CONECTORES_MINUSCULA and i != 0:
            resultado.append(sin_coma.lower() + ("," if tiene_coma else ""))
        else:
            resultado.append(_capitalizar_palabra(sin_coma) + ("," if tiene_coma else ""))

    return " ".join(resultado)


def parsear_fecha(campo):
    try:
        return datetime.strptime(campo, "%d/%m/%Y").date()
    except (ValueError, TypeError):
        return None


def a_float(valor):
    if valor in (None, ""):
        return None
    try:
        return float(valor)
    except ValueError:
        try:
            return float(str(valor).replace(",", "."))
        except ValueError:
            return None


def peso_cargo(cargo):
    c = (cargo or "").upper()
    if any(k in c for k in ("CONSEJERO DELEGADO", "CHIEF EXECUTIVE", "PRESIDENTE EJECUTIVO", " CEO")):
        return 3.0
    if any(k in c for k in ("PRESIDENTE", "CHAIRMAN", "VICEPRESIDENTE")):
        return 2.5
    if any(k in c for k in ("DIRECTOR GENERAL", "SECRETARIO GENERAL", "DIRECTOR FINANCIERO", " CFO")):
        return 2.0
    if "CONSEJER" in c:
        return 1.5
    return 1.0


def peso_tipo_operacion(naturaleza):
    n = (naturaleza or "").upper()
    if n == "COMPRA":
        return 1.0
    if n == "VENTA":
        return 0.6
    return 0.1  # "Otros": mecanismos automaticos (dividendo flexible, vesting, etc.)


def construir_historial_patrones(todas_las_filas, fecha_desde):
    """declarante normalizado -> lista de operaciones reales (Compra/Venta,
    precio>0) desde fecha_desde, ordenadas por fecha de operacion."""
    historial = {}
    for fila in todas_las_filas:
        if (fila.get("naturaleza_operacion") or "").upper() not in ("COMPRA", "VENTA"):
            continue
        precio = a_float((fila.get("precio_unitario") or "").replace(",", "."))
        if not precio:
            continue
        fecha_op = parsear_fecha(fila.get("fecha_operacion"))
        if not fecha_op or fecha_op < fecha_desde:
            continue
        clave = normalizar_nombre(fila.get("declarante"))
        historial.setdefault(clave, []).append(fila)
    for clave in historial:
        historial[clave].sort(key=lambda f: parsear_fecha(f.get("fecha_operacion")) or date.min)
    return historial


def puntuar(fila, historial_patrones):
    importe = fila.get("_importe") or 0
    score_importe = math.log10(importe + 1)
    score = score_importe * peso_tipo_operacion(fila.get("naturaleza_operacion")) * peso_cargo(fila.get("cargo"))
    n_patron = len(historial_patrones.get(normalizar_nombre(fila.get("declarante")), []))
    if n_patron >= 2:
        score += min(n_patron, 6) * 0.5
    return score


def formatear_euros(importe):
    if importe is None:
        return "un importe no determinado"
    if abs(importe) >= 1_000_000:
        texto = f"{importe / 1_000_000:.2f}".replace(".", ",")
        return f"{texto}M€"
    texto = f"{importe:,.0f}".replace(",", ".")
    return f"{texto}€"


def formatear_volumen(vol):
    v = a_float((vol or "").replace(",", "."))
    if v is None:
        return vol or "?"
    return formatear_entero(v)


def formatear_entero(n):
    return f"{n:,.0f}".replace(",", ".")


def formatear_rango_semana(inicio, fin):
    if inicio.month == fin.month:
        return f"{inicio.day} al {fin.day} de {MESES_ES[fin.month]}"
    return f"{inicio.day} de {MESES_ES[inicio.month]} al {fin.day} de {MESES_ES[fin.month]}"


def construir_bullet_operacion(fila):
    empresa = fila["empresa_consulta"]
    declarante = normalizar_nombre_visual(fila["declarante"])
    cargo = fila.get("cargo") or "cargo no especificado"
    tipo = (fila.get("naturaleza_operacion") or "").capitalize()
    vol = formatear_volumen(fila.get("volumen"))
    importe = formatear_euros(fila.get("_importe"))
    return f"**{empresa}**: {declarante} ({cargo}) — {tipo} de **{vol} acciones** por **{importe}**"


def construir_headline(candidatos, historial_patrones):
    """Elige la operacion mas relevante. Si tiene patron repetido, narra la
    racha; si no, narra la operacion puntual."""
    top = candidatos[0]
    clave = normalizar_nombre(top["declarante"])
    nombre_visual = normalizar_nombre_visual(top["declarante"])
    patron = historial_patrones.get(clave, [])

    if len(patron) >= 3:
        importe_total = sum((a_float((p.get("importe_total"))) or 0) for p in patron)
        vol_total = sum((a_float((p.get("volumen") or "").replace(",", ".")) or 0) for p in patron)
        detalle = "; ".join(
            f"{p['fecha_operacion']}: {formatear_euros(a_float(p.get('importe_total')))}"
            for p in patron
        )
        titulo = f"🔥 El patrón de la semana: {nombre_visual} ({top['cargo'] or ''}) lleva {len(patron)} compras/ventas en los últimos {MESES_LOOKBACK_PATRONES} meses"
        cuerpo = (
            f"**{nombre_visual}**, {top.get('cargo') or 'directivo'} de **{top['empresa_consulta']}**, "
            f"ha vuelto a mover acciones esta semana ({(top.get('naturaleza_operacion') or '').lower()} de "
            f"{formatear_volumen(top.get('volumen'))} acciones por {formatear_euros(top.get('_importe'))}). "
            f"No sería noticia por sí sola si no fuera porque es la operación número **{len(patron)}** en los "
            f"últimos {MESES_LOOKBACK_PATRONES} meses:\n\n"
            f"- {detalle}\n\n"
            f"En total, **{formatear_euros(importe_total)}** y **{formatear_entero(vol_total)} acciones** "
            f"acumuladas en el periodo. Un patrón sostenido como este suele pesar más como señal de convicción "
            f"que una operación puntual, por grande que sea."
        )
    else:
        titulo = f"🔥 La operación de la semana: {nombre_visual} en {top['empresa_consulta']}"
        cuerpo = (
            f"{construir_bullet_operacion(top)}. "
            f"Es la operación más relevante de la semana según importe, cargo del insider y tipo de operación."
        )

    return titulo, cuerpo, top


def construir_seccion_patrones(candidatos_usados, historial_patrones, semana_declarantes):
    vistos = set()
    bullets = []
    for fila in semana_declarantes:
        clave = normalizar_nombre(fila["declarante"])
        if clave in vistos or fila["num_registro"] in candidatos_usados:
            continue
        patron = historial_patrones.get(clave, [])
        if len(patron) < 2:
            continue
        vistos.add(clave)
        importe_total = sum((a_float(p.get("importe_total")) or 0) for p in patron)
        bullets.append(
            f"- **{normalizar_nombre_visual(fila['declarante'])}** ({fila.get('cargo') or 'directivo'} de {fila['empresa_consulta']}) "
            f"ha operado **{len(patron)} veces** en los últimos {MESES_LOOKBACK_PATRONES} meses "
            f"(acumulado: {formatear_euros(importe_total)})."
        )
        if len(bullets) >= MAX_PATRONES:
            break
    return bullets


def construir_seccion_otros(candidatos, candidatos_usados):
    bullets = []
    for fila in candidatos:
        if fila["num_registro"] in candidatos_usados:
            continue
        bullets.append(f"- {construir_bullet_operacion(fila)}.")
        candidatos_usados.add(fila["num_registro"])
        if len(bullets) >= MAX_OTROS_MOVIMIENTOS:
            break
    return bullets


def construir_nota_margen(operaciones_otros):
    if not operaciones_otros:
        return None
    grupos = {}
    for fila in operaciones_otros:
        clave = (fila["empresa_consulta"], fila.get("fecha_operacion"))
        grupos.setdefault(clave, []).append(fila)

    lineas = [
        "Esta semana descartamos las siguientes operaciones porque no son decisiones "
        "activas de inversión (suelen corresponder a dividendo flexible, entregas de "
        "planes de retribución en acciones o vesting), aunque el importe o el número "
        "de insiders implicados llame la atención:",
        "",
    ]
    for (empresa, fecha_op), filas_grupo in grupos.items():
        declarantes = ", ".join(sorted({normalizar_nombre_visual(f["declarante"]) for f in filas_grupo}))
        importe_total = sum((a_float(f.get("importe_total")) or 0) for f in filas_grupo)
        n = len(filas_grupo)
        if n > 1:
            lineas.append(
                f"- **{empresa}** ({fecha_op}): {n} insiders a la vez — {declarantes}. "
                f"Importe conjunto: {formatear_euros(importe_total)}."
            )
        else:
            fila = filas_grupo[0]
            lineas.append(
                f"- **{empresa}** ({fecha_op}): {normalizar_nombre_visual(fila['declarante'])} ({fila.get('cargo') or 'directivo'}), "
                f"{formatear_euros(fila.get('_importe'))}."
            )
    return "\n".join(lineas)


def generar_newsletter(fecha_inicio_semana, fecha_fin_semana, todas_las_filas):
    for fila in todas_las_filas:
        fila["_importe"] = a_float(fila.get("importe_total"))

    semana = [
        f for f in todas_las_filas
        if (fecha_not := parsear_fecha(f.get("fecha_notificacion")))
        and fecha_inicio_semana <= fecha_not <= fecha_fin_semana
    ]

    fecha_desde_patrones = scraper.hace_meses(date.today(), MESES_LOOKBACK_PATRONES)
    historial_patrones = construir_historial_patrones(todas_las_filas, fecha_desde_patrones)

    reales = [f for f in semana if (f.get("naturaleza_operacion") or "").upper() in ("COMPRA", "VENTA")]
    otros = [f for f in semana if (f.get("naturaleza_operacion") or "").upper() not in ("COMPRA", "VENTA")]

    rango_texto = formatear_rango_semana(fecha_inicio_semana, fecha_fin_semana)

    lineas = [
        f"# 📊 Insiders Ibex — Semana del {rango_texto}",
        "",
        "*Lo que compran y venden los directivos del Ibex, explicado en 3 minutos.*",
        "",
        "---",
        "",
    ]

    if not reales and not otros:
        lineas.append("No se han encontrado notificaciones nuevas de operaciones de insiders esta semana.")
        lineas.append("")
        lineas.append("---")
        return "\n".join(lineas)

    candidatos_usados = set()

    if reales:
        reales.sort(key=lambda f: puntuar(f, historial_patrones), reverse=True)
        titulo, cuerpo, top = construir_headline(reales, historial_patrones)
        candidatos_usados.add(top["num_registro"])
        lineas += [f"## {titulo}", "", cuerpo, "", "*Fuente: CNMV*", "", "---", ""]

        bullets_patrones = construir_seccion_patrones(candidatos_usados, historial_patrones, reales)
        if bullets_patrones:
            lineas += ["## 📈 Patrones a vigilar", ""] + bullets_patrones + ["", "---", ""]

        bullets_otros = construir_seccion_otros(reales, candidatos_usados)
        if bullets_otros:
            lineas += ["## 👀 Otros movimientos destacados", ""] + bullets_otros + ["", "---", ""]

    nota = construir_nota_margen(otros)
    if nota:
        lineas += ["## 🔍 Nota al margen", "", nota, "", "---", ""]

    lineas += [
        "*¿Te ha parecido útil? Responde a este email o compártelo con alguien a",
        "quien le pueda interesar.*",
    ]
    return "\n".join(lineas)


# --------------------------------------------------------------------------
# Control de "una vez por semana" (para lanzarlo desde una tarea que se
# dispara al iniciar sesion, sin hora fija)
# --------------------------------------------------------------------------

def _identificador_semana(fecha):
    iso_anio, iso_semana, _ = fecha.isocalendar()
    return f"{iso_anio}-W{iso_semana:02d}"


def ya_se_ejecuto_esta_semana():
    if not os.path.exists(MARCADOR_SEMANA):
        return False
    try:
        with open(MARCADOR_SEMANA, encoding="utf-8") as f:
            guardado = f.read().strip()
    except OSError:
        return False
    return guardado == _identificador_semana(date.today())


def marcar_ejecutada_esta_semana():
    with open(MARCADOR_SEMANA, "w", encoding="utf-8") as f:
        f.write(_identificador_semana(date.today()))


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    hoy = date.today()

    forzar = "--forzar" in sys.argv or "--force" in sys.argv
    if not forzar and ya_se_ejecuto_esta_semana():
        print(
            f"La newsletter ya se genero esta semana ({_identificador_semana(hoy)}). "
            f"No se hace nada (usa --forzar para regenerarla de todas formas)."
        )
        return

    fecha_limite_semana = hoy - timedelta(days=DIAS_VENTANA_SEMANA)

    print(f"Buscando operaciones nuevas desde {fecha_limite_semana.strftime('%d/%m/%Y')} hasta hoy ({hoy.strftime('%d/%m/%Y')})")

    filas_existentes, num_registros_conocidos = cargar_csv_existente(CSV_HISTORICO)
    f, writer = abrir_csv_incremental(CSV_HISTORICO)
    try:
        filas_nuevas = descargar_operaciones_nuevas(fecha_limite_semana, num_registros_conocidos, writer, f)
    finally:
        f.close()

    todas_las_filas = filas_existentes + filas_nuevas
    contenido = generar_newsletter(fecha_limite_semana, hoy, todas_las_filas)

    nombre_archivo = f"newsletter_{hoy.isoformat()}.md"
    with open(nombre_archivo, "w", encoding="utf-8") as f:
        f.write(contenido)

    marcar_ejecutada_esta_semana()

    print("\n" + "=" * 60)
    print("RESUMEN")
    print("=" * 60)
    print(f"Operaciones nuevas encontradas: {len(filas_nuevas)}")
    print(f"Total operaciones en el CSV: {len(todas_las_filas)}")
    print(f"Borrador de newsletter generado: {nombre_archivo}")
    print("\nNada se ha publicado. Revisa el archivo antes de enviarlo.")


if __name__ == "__main__":
    main()
