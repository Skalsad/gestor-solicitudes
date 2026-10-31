from xml.sax.saxutils import escape

from django.http import HttpResponse
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
)

from datetime import date
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from .models import Empresa, Solicitud


CODIGO_TQ = "890300466-5"
CODIGO_ALOHA = "900703910-1"


def obtener_servicios_compartidos(fecha_inicio=None, fecha_fin=None):
    """
    Obtiene los servicios compartidos entre TecnoQuímicas y ALOHA.
    El rango de fechas se aplica sobre la fecha programada del servicio.
    """

    queryset = (
        Solicitud.objects.filter(
            empresa_solicitante__codigo=CODIGO_TQ,
            empresa_prestadora__codigo=CODIGO_ALOHA,
        )
        .select_related(
            "solicitante",
            "empresa_solicitante",
            "empresa_prestadora",
            "centro_costos",
            "conductor__usuario",
            "conductor__vehiculo",
        )
        .order_by("fecha_hora", "id")
    )

    if fecha_inicio:
        queryset = queryset.filter(fecha_hora__date__gte=fecha_inicio)

    if fecha_fin:
        queryset = queryset.filter(fecha_hora__date__lte=fecha_fin)

    return queryset


def obtener_duracion(inicio, fin):
    """
    Devuelve la duración entre dos fechas en minutos.
    Si falta alguna fecha, devuelve None.
    """
    if not inicio or not fin:
        return None

    segundos = (fin - inicio).total_seconds()

    if segundos < 0:
        return None

    return segundos / 60


def formato_duracion(minutos):
    """Convierte minutos en un texto legible."""
    if minutos is None:
        return "N/D"

    minutos = round(minutos)
    horas, minutos_restantes = divmod(minutos, 60)

    if horas:
        return f"{horas} h {minutos_restantes} min"

    return f"{minutos_restantes} min"


def obtener_datos_servicio(solicitud):
    """Prepara todos los datos de un servicio para los informes."""

    conductor = solicitud.conductor
    vehiculo = conductor.vehiculo if conductor else None

    tiempo_respuesta = obtener_duracion(
        solicitud.asignada_en,
        solicitud.aceptada_en,
    )

    tiempo_hacia_recogida = obtener_duracion(
        solicitud.en_camino_en,
        solicitud.llegada_en,
    )

    tiempo_espera = obtener_duracion(
        solicitud.llegada_en,
        solicitud.iniciada_en,
    )

    tiempo_recorrido = obtener_duracion(
        solicitud.iniciada_en,
        solicitud.finalizada_en,
    )

    tiempo_total = obtener_duracion(
        solicitud.asignada_en,
        solicitud.finalizada_en,
    )

    novedades = (solicitud.novedades_conductor or "").strip()

    return {
        "id": solicitud.id,
        "fecha_servicio": solicitud.fecha_hora,
        "origen": solicitud.origen,
        "destino": solicitud.destino,
        "solicitante": (
            solicitud.solicitante.get_full_name()
            or solicitud.solicitante.username
        ),
        "centro_costos": solicitud.centro_costos.nombre,
        "pasajeros": solicitud.num_pasajeros,
        "tipo_vehiculo": solicitud.get_tipo_vehiculo_display(),
        "emergencia": "Sí" if solicitud.es_emergencia else "No",
        "conductor": (
            conductor.usuario.get_full_name() or conductor.usuario.username
            if conductor else "Sin asignar"
        ),
        "vehiculo": vehiculo.placa if vehiculo else "N/D",
        "estado": solicitud.get_estado_display(),
        "estado_codigo": solicitud.estado,
        "asignada_en": solicitud.asignada_en,
        "aceptada_en": solicitud.aceptada_en,
        "en_camino_en": solicitud.en_camino_en,
        "llegada_en": solicitud.llegada_en,
        "iniciada_en": solicitud.iniciada_en,
        "finalizada_en": solicitud.finalizada_en,
        "tiempo_respuesta": tiempo_respuesta,
        "tiempo_hacia_recogida": tiempo_hacia_recogida,
        "tiempo_espera": tiempo_espera,
        "tiempo_recorrido": tiempo_recorrido,
        "tiempo_total": tiempo_total,
        "novedades": novedades,
        "tiene_novedad": bool(novedades),
        "costo_total": solicitud.costo_total,
        "es_facturable": (
            solicitud.estado == Solicitud.Estado.COMPLETADA
            and solicitud.costo_total is not None
        ),
    }


def promedio(valores):
    """Calcula el promedio ignorando valores no disponibles."""
    valores_validos = [valor for valor in valores if valor is not None]

    if not valores_validos:
        return None

    return sum(valores_validos) / len(valores_validos)


def obtener_resumen(servicios):
    """Calcula los indicadores generales del período."""

    servicios = list(servicios)
    datos = [obtener_datos_servicio(s) for s in servicios]

    total = len(datos)

    completados = [
        d for d in datos
        if d["estado_codigo"] == Solicitud.Estado.COMPLETADA
    ]

    pendientes = [
        d for d in datos
        if d["estado_codigo"] in (
            Solicitud.Estado.PENDIENTE,
            Solicitud.Estado.APROBADA,
            Solicitud.Estado.ASIGNADA,
            Solicitud.Estado.ACEPTADA,
            Solicitud.Estado.EN_CAMINO,
            Solicitud.Estado.EN_CURSO,
        )
    ]

    cancelados = [
        d for d in datos
        if d["estado_codigo"] == Solicitud.Estado.CANCELADA
    ]

    con_novedad = [d for d in datos if d["tiene_novedad"]]
    sin_novedad = [d for d in datos if not d["tiene_novedad"]]

    conductores = {
        d["conductor"]
        for d in datos
        if d["conductor"] != "Sin asignar"
    }

    total_facturable = sum(
        (
            d["costo_total"]
            for d in completados
            if d["costo_total"] is not None
        ),
        Decimal("0.00"),
    )

    porcentaje_completado = (
        (len(completados) / total * 100) if total else 0
    )

    return {
        "total_servicios": total,
        "completados": len(completados),
        "pendientes": len(pendientes),
        "cancelados": len(cancelados),
        "con_novedad": len(con_novedad),
        "sin_novedad": len(sin_novedad),
        "promedio_respuesta": promedio(
            [d["tiempo_respuesta"] for d in datos]
        ),
        "promedio_finalizacion": promedio(
            [d["tiempo_recorrido"] for d in completados]
        ),
        "promedio_servicios_conductor": (
            total / len(conductores) if conductores else 0
        ),
        "porcentaje_completado": porcentaje_completado,
        "total_facturable": total_facturable,
        "conductores": len(conductores),
        "datos": datos,
    }


def obtener_datos_por_conductor(datos):
    """Agrupa todos los servicios por conductor."""

    agrupados = {}

    for dato in datos:
        nombre = dato["conductor"]
        agrupados.setdefault(nombre, []).append(dato)

    return agrupados

def generar_excel(servicios):
    """
    Genera un Excel con resumen, detalle general
    y una hoja independiente para cada conductor.
    """

    resumen = obtener_resumen(servicios)
    datos = resumen["datos"]

    wb = Workbook()

    # Estilos
    encabezado = PatternFill(
        fill_type="solid",
        fgColor="1F4E78",
    )
    fuente_encabezado = Font(
        color="FFFFFF",
        bold=True,
    )
    fuente_titulo = Font(
        bold=True,
        size=14,
        color="1F4E78",
    )

    def preparar_hoja(ws, encabezados):
        ws.append(encabezados)

        for celda in ws[1]:
            celda.fill = encabezado
            celda.font = fuente_encabezado
            celda.alignment = Alignment(
                horizontal="center",
                vertical="center",
                wrap_text=True,
            )

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    def ajustar_columnas(ws):
        for columna in ws.columns:
            letra = get_column_letter(columna[0].column)
            longitud = max(
                len(str(celda.value or ""))
                for celda in columna
            )
            ws.column_dimensions[letra].width = min(
                max(longitud + 2, 12),
                40,
            )

    def fecha_texto(valor):
        if not valor:
            return "N/D"

        return timezone.localtime(valor).strftime(
            "%d/%m/%Y %H:%M"
        )

    def dinero_texto(valor):
        if valor is None:
            return "N/D"

        return float(valor)

    # -------------------------------------------------
    # HOJA 1: RESUMEN
    # -------------------------------------------------

    ws = wb.active
    ws.title = "Resumen"

    ws["A1"] = "INFORME DE SERVICIOS - TQ / ALOHA"
    ws["A1"].font = fuente_titulo

    indicadores = [
        ("Total de servicios", resumen["total_servicios"]),
        ("Servicios completados", resumen["completados"]),
        ("Servicios pendientes", resumen["pendientes"]),
        ("Servicios cancelados", resumen["cancelados"]),
        ("Servicios con novedades", resumen["con_novedad"]),
        ("Servicios sin novedades", resumen["sin_novedad"]),
        ("Conductores participantes", resumen["conductores"]),
        (
            "Promedio de respuesta (min)",
            resumen["promedio_respuesta"],
        ),
        (
            "Promedio de recorrido (min)",
            resumen["promedio_finalizacion"],
        ),
        (
            "Promedio de servicios por conductor",
            resumen["promedio_servicios_conductor"],
        ),
        (
            "Porcentaje de finalización",
            round(resumen["porcentaje_completado"], 2),
        ),
        (
            "Total facturable",
            dinero_texto(resumen["total_facturable"]),
        ),
    ]

    ws.append([])
    ws.append(["Indicador", "Resultado"])

    for celda in ws[3]:
        celda.fill = encabezado
        celda.font = fuente_encabezado

    for indicador in indicadores:
        ws.append(list(indicador))

    ws["A17"] = "Empresas incluidas"
    ws["A17"].font = Font(bold=True)
    ws["A18"] = "TecnoQuímicas"
    ws["B18"] = CODIGO_TQ
    ws["A19"] = "ALOHA"
    ws["B19"] = CODIGO_ALOHA

    ajustar_columnas(ws)

    # -------------------------------------------------
    # COLUMNAS DE DETALLE
    # -------------------------------------------------

    encabezados = [
        "ID",
        "Fecha del servicio",
        "Solicitante",
        "Centro de costos",
        "Origen",
        "Destino",
        "Pasajeros",
        "Tipo de vehículo",
        "Emergencia",
        "Conductor",
        "Placa",
        "Estado",
        "Asignada",
        "Aceptada",
        "En camino",
        "Llegada",
        "Inicio del recorrido",
        "Finalización",
        "Respuesta (min)",
        "Desplazamiento (min)",
        "Espera (min)",
        "Recorrido (min)",
        "Tiempo total (min)",
        "Tiene novedades",
        "Novedades del conductor",
        "Costo total",
        "Facturable",
    ]

    def fila_servicio(d):
        return [
            d["id"],
            fecha_texto(d["fecha_servicio"]),
            d["solicitante"],
            d["centro_costos"],
            d["origen"],
            d["destino"],
            d["pasajeros"],
            d["tipo_vehiculo"],
            d["emergencia"],
            d["conductor"],
            d["vehiculo"],
            d["estado"],
            fecha_texto(d["asignada_en"]),
            fecha_texto(d["aceptada_en"]),
            fecha_texto(d["en_camino_en"]),
            fecha_texto(d["llegada_en"]),
            fecha_texto(d["iniciada_en"]),
            fecha_texto(d["finalizada_en"]),
            round(d["tiempo_respuesta"], 2)
            if d["tiempo_respuesta"] is not None else "N/D",
            round(d["tiempo_hacia_recogida"], 2)
            if d["tiempo_hacia_recogida"] is not None else "N/D",
            round(d["tiempo_espera"], 2)
            if d["tiempo_espera"] is not None else "N/D",
            round(d["tiempo_recorrido"], 2)
            if d["tiempo_recorrido"] is not None else "N/D",
            round(d["tiempo_total"], 2)
            if d["tiempo_total"] is not None else "N/D",
            "Sí" if d["tiene_novedad"] else "No",
            d["novedades"] or "Sin novedades",
            dinero_texto(d["costo_total"]),
            "Sí" if d["es_facturable"] else "No",
        ]

    # -------------------------------------------------
    # HOJA 2: TODOS LOS SERVICIOS
    # -------------------------------------------------

    ws = wb.create_sheet("Todos los servicios")
    preparar_hoja(ws, encabezados)

    for dato in datos:
        ws.append(fila_servicio(dato))

    ajustar_columnas(ws)

    # -------------------------------------------------
    # HOJAS INDIVIDUALES POR CONDUCTOR
    # -------------------------------------------------

    agrupados = obtener_datos_por_conductor(datos)

    for indice, (nombre, servicios_conductor) in enumerate(
        agrupados.items(),
        start=1,
    ):
        nombre_hoja = f"Conductor {indice}"
        ws = wb.create_sheet(nombre_hoja)

        ws["A1"] = nombre
        ws["A1"].font = fuente_titulo

        preparar_hoja(ws, encabezados)

        for dato in servicios_conductor:
            ws.append(fila_servicio(dato))

        ajustar_columnas(ws)

    # -------------------------------------------------
    # GENERAR ARCHIVO EN MEMORIA
    # -------------------------------------------------

    archivo = BytesIO()
    wb.save(archivo)
    archivo.seek(0)

    return archivo


def generar_pdf(servicios):
    from io import BytesIO
    from xml.sax.saxutils import escape

    from django.utils import timezone

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        SimpleDocTemplate,
        Paragraph,
        Spacer,
        Table,
        TableStyle,
        PageBreak,
        KeepTogether,
    )

    buffer = BytesIO()

    documento = SimpleDocTemplate(
        buffer,
        pagesize=landscape(letter),
        rightMargin=1.2 * cm,
        leftMargin=1.2 * cm,
        topMargin=1.2 * cm,
        bottomMargin=1.2 * cm,
    )

    estilos = getSampleStyleSheet()

    titulo = ParagraphStyle(
        "TituloInforme",
        parent=estilos["Title"],
        fontSize=17,
        alignment=TA_CENTER,
        spaceAfter=8,
    )

    subtitulo = ParagraphStyle(
        "SubtituloInforme",
        parent=estilos["Heading2"],
        fontSize=11,
        spaceBefore=10,
        spaceAfter=6,
    )

    texto = ParagraphStyle(
        "TextoInforme",
        parent=estilos["BodyText"],
        fontSize=7,
        leading=9,
        alignment=TA_LEFT,
    )

    encabezado = ParagraphStyle(
        "EncabezadoTabla",
        parent=texto,
        textColor=colors.white,
        fontName="Helvetica-Bold",
    )

    def mostrar(valor):
        if valor is None or valor == "":
            return "N/D"

        if hasattr(valor, "strftime"):
            if timezone.is_aware(valor):
                valor = timezone.localtime(valor)
            return valor.strftime("%d/%m/%Y %H:%M")

        return str(valor)

    def parrafo(valor):
        return Paragraph(escape(mostrar(valor)), texto)

    def conductor_de(servicio):
        if not servicio.conductor:
            return "Sin asignar"

        usuario = servicio.conductor.usuario
        return usuario.get_full_name() or usuario.username

    def placa_de(servicio):
        if not servicio.conductor or not servicio.conductor.vehiculo:
            return "N/D"

        return servicio.conductor.vehiculo.placa

    elementos = [
        Paragraph("INFORME DE SERVICIOS", titulo),
        Paragraph("TECNОQUÍMICAS - ALOHA", subtitulo),
        Spacer(1, 8),
    ]

    servicios = list(servicios)

    completados = [
        s for s in servicios
        if s.estado == "completada" and s.costo_total is not None
    ]

    total_facturable = sum(
        (s.costo_total for s in completados),
        start=0,
    )

    elementos.append(Paragraph("RESUMEN GENERAL", subtitulo))

    resumen = [
        ["Indicador", "Resultado"],
        ["Total de servicios", str(len(servicios))],
        [
            "Servicios completados",
            str(sum(1 for s in servicios if s.estado == "completada")),
        ],
        [
            "Servicios cancelados",
            str(sum(1 for s in servicios if s.estado == "cancelada")),
        ],
        ["Servicios facturables", str(len(completados))],
        [
            "Total facturable",
            f"${total_facturable:,.2f}",
        ],
    ]

    tabla_resumen = Table(resumen, colWidths=[6 * cm, 6 * cm])
    tabla_resumen.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17365D")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))

    elementos.append(tabla_resumen)
    elementos.append(Spacer(1, 12))
    elementos.append(Paragraph("DETALLE DE SERVICIOS", subtitulo))

    encabezados = [
        "ID",
        "Fecha",
        "Origen",
        "Destino",
        "Conductor",
        "Placa",
        "Estado",
        "Costo",
    ]

    filas = [[
        Paragraph(escape(campo), encabezado)
        for campo in encabezados
    ]]

    for servicio in servicios:
        filas.append([
            parrafo(servicio.id),
            parrafo(servicio.fecha_hora),
            parrafo(servicio.origen),
            parrafo(servicio.destino),
            parrafo(conductor_de(servicio)),
            parrafo(placa_de(servicio)),
            parrafo(servicio.estado),
            parrafo(
                f"${servicio.costo_total:,.2f}"
                if servicio.costo_total is not None
                else "N/D"
            ),
        ])

    if not servicios:
        filas.append([
            Paragraph("No hay servicios para el periodo seleccionado.", texto),
            "", "", "", "", "", "", "",
        ])

    tabla_servicios = Table(
        filas,
        repeatRows=1,
        colWidths=[
            1.1 * cm,
            2.5 * cm,
            4.2 * cm,
            4.2 * cm,
            3.4 * cm,
            1.8 * cm,
            2.1 * cm,
            2.2 * cm,
        ],
    )

    tabla_servicios.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17365D")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
            colors.white,
            colors.HexColor("#EAF0F6"),
        ]),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))

    elementos.append(tabla_servicios)

    # Sección individual por conductor
    conductores = {}

    for servicio in servicios:
        nombre = conductor_de(servicio)
        conductores.setdefault(nombre, []).append(servicio)

    for nombre, servicios_conductor in conductores.items():
        elementos.append(PageBreak())
        elementos.append(
            Paragraph(
                f"INFORME INDIVIDUAL: {escape(nombre)}",
                subtitulo,
            )
        )

        datos = [[
            "ID",
            "Fecha",
            "Ruta",
            "Estado",
            "Inicio",
            "Finalización",
            "Novedades",
        ]]

        for servicio in servicios_conductor:
            ruta = f"{servicio.origen} - {servicio.destino}"

            datos.append([
                parrafo(servicio.id),
                parrafo(servicio.fecha_hora),
                parrafo(ruta),
                parrafo(servicio.estado),
                parrafo(servicio.iniciada_en),
                parrafo(servicio.finalizada_en),
                parrafo(servicio.novedades_conductor),
            ])

        tabla_conductor = Table(
            datos,
            repeatRows=1,
            colWidths=[
                1.2 * cm,
                2.7 * cm,
                6 * cm,
                2.2 * cm,
                3 * cm,
                3 * cm,
                5 * cm,
            ],
        )

        tabla_conductor.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17365D")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                colors.white,
                colors.HexColor("#EAF0F6"),
            ]),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))

        elementos.append(tabla_conductor)

    documento.build(elementos)

    buffer.seek(0)
    return buffer
