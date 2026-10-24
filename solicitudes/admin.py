from django.contrib import admin

from .models import CentroCostos, Conductor, Solicitud, Vehiculo


@admin.register(CentroCostos)
class CentroCostosAdmin(admin.ModelAdmin):
    list_display = ("nombre", "codigo", "presupuesto_mensual", "activo")


@admin.register(Vehiculo)
class VehiculoAdmin(admin.ModelAdmin):
    list_display = ("placa", "tipo", "capacidad", "aire_acondicionado", "es_emergencia", "activo")
    list_filter = ("tipo", "es_emergencia", "activo")


@admin.register(Conductor)
class ConductorAdmin(admin.ModelAdmin):
    list_display = ("usuario", "vehiculo", "telefono", "disponible")
    list_filter = ("disponible",)


@admin.register(Solicitud)
class SolicitudAdmin(admin.ModelAdmin):
    list_display = ("id", "solicitante", "centro_costos", "origen", "destino",
                    "fecha_hora", "estado", "conductor", "es_emergencia")
    list_filter = ("estado", "centro_costos", "tipo_vehiculo", "es_emergencia")
    search_fields = ("origen", "destino", "solicitante__username")