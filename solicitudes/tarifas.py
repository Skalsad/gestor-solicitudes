from decimal import Decimal

from .models import ReglasTarifa, Tarifa


def buscar_tarifa(origen, destino):
    """Devuelve la tarifa activa entre dos puntos, o None si no existe."""
    return Tarifa.objects.filter(origen=origen, destino=destino, activa=True).first()


def calcular_recargo_espera(minutos_totales, reglas=None):
    """Recargo por espera: se descuentan los minutos gratis y se cobra el resto."""
    reglas = reglas or ReglasTarifa.obtener()
    cobrables = max(0, int(minutos_totales) - reglas.minutos_espera_gratis)
    return Decimal(cobrables) * Decimal(reglas.valor_minuto_espera)