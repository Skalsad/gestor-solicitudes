import unicodedata
from decimal import Decimal, InvalidOperation

from django.db import transaction
from openpyxl import load_workbook

from .models import PuntoTarifa, Tarifa


def normalizar_nombre(valor):
    if valor is None:
        return ""
    return " ".join(str(valor).strip().split())


def clave(valor):
    """Clave para comparar nombres sin importar mayúsculas ni tildes."""
    texto = unicodedata.normalize("NFKD", normalizar_nombre(valor))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return texto.casefold()


def convertir_valor(valor):
    """Convierte una celda de Excel en una tarifa válida."""
    if valor is None:
        return None

    if isinstance(valor, (int, float, Decimal)):
        try:
            precio = Decimal(str(valor))
        except InvalidOperation:
            return None
        return precio if precio.is_finite() and precio > 0 else None

    texto = str(valor).strip()
    if not texto or texto in {"-", "$ -"}:
        return None

    texto = texto.replace("$", "").replace(" ", "")

    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")

    try:
        precio = Decimal(texto)
    except InvalidOperation:
        return None

    return precio if precio.is_finite() and precio > 0 else None


def leer_matriz_excel(archivo):
    """Encuentra la matriz de tarifas en una hoja del libro Excel."""
    try:
        libro = load_workbook(archivo, data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError(
            "No se pudo abrir el archivo. Sube un Excel .xlsx válido."
        ) from exc

    try:
        for hoja in libro.worksheets:
            filas = list(hoja.iter_rows(values_only=True))

            for indice, fila in enumerate(filas):
                if not fila or clave(fila[0]) != "punto":
                    continue

                encabezados = [normalizar_nombre(valor) for valor in fila[1:]]

                while encabezados and not encabezados[-1]:
                    encabezados.pop()

                if not encabezados or any(not nombre for nombre in encabezados):
                    raise ValueError(
                        f"Hay encabezados vacíos en la hoja '{hoja.title}'."
                    )

                claves = [clave(nombre) for nombre in encabezados]
                if len(set(claves)) != len(claves):
                    raise ValueError(
                        f"Hay nombres de puntos repetidos en '{hoja.title}'."
                    )

                matriz = []
                for fila_datos in filas[indice + 1:]:
                    origen = normalizar_nombre(fila_datos[0] if fila_datos else "")

                    # Las notas que hay debajo de la matriz se ignoran.
                    if not origen or clave(origen) not in claves:
                        continue

                    matriz.append((origen, fila_datos[1:]))

                if not matriz:
                    raise ValueError(
                        f"No se encontraron filas de tarifas en '{hoja.title}'."
                    )

                origenes = [clave(origen) for origen, _ in matriz]
                if len(set(origenes)) != len(origenes):
                    raise ValueError(
                        f"Hay filas de origen duplicadas en '{hoja.title}'."
                    )

                faltan = [n for n in encabezados if clave(n) not in origenes]
                if faltan:
                    raise ValueError(
                        "Faltan filas de origen para: " + ", ".join(faltan) + "."
                    )

                return encabezados, matriz

        raise ValueError(
            "No se encontró una matriz cuyo primer encabezado sea 'Punto'."
        )
    finally:
        libro.close()


def preparar_datos(archivo):
    """Lee el Excel y devuelve (puntos, [(origen, destino, valor), ...])."""
    encabezados, filas = leer_matriz_excel(archivo)
    canonico = {clave(nombre): nombre for nombre in encabezados}

    datos = []
    for origen_nombre, valores in filas:
        origen = canonico[clave(origen_nombre)]

        if len(valores) > len(encabezados):
            extras = valores[len(encabezados):]
            if any(valor not in (None, "") for valor in extras):
                raise ValueError(
                    f"La fila '{origen_nombre}' tiene más columnas "
                    "que los encabezados."
                )

        for indice, destino in enumerate(encabezados):
            valor = valores[indice] if indice < len(valores) else None
            precio = convertir_valor(valor)

            if precio is not None:
                datos.append((origen, destino, precio))

    if not datos:
        raise ValueError("No se encontraron tarifas válidas para importar.")

    return encabezados, datos


@transaction.atomic
def importar_matriz_tarifas(archivo):
    encabezados, datos = preparar_datos(archivo)

    puntos = {}
    for nombre in encabezados:
        punto, _ = PuntoTarifa.objects.get_or_create(
            nombre=nombre,
            defaults={"activo": True},
        )
        puntos[nombre] = punto

    creadas = 0
    actualizadas = 0

    for origen, destino, precio in datos:
        _, creada = Tarifa.objects.update_or_create(
            origen=puntos[origen],
            destino=puntos[destino],
            defaults={"valor": precio, "activa": True},
        )
        if creada:
            creadas += 1
        else:
            actualizadas += 1

    return {
        "puntos": len(puntos),
        "creadas": creadas,
        "actualizadas": actualizadas,
        "tarifas_leidas": len(datos),
    }