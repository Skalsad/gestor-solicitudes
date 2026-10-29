
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.urls import path

from .models import (
    Empresa,
    PuntoTarifa,
    Tarifa,
    CentroCostos,
    Vehiculo,
    Conductor,
    Solicitud,
    ReglasTarifa,
    PerfilUsuario,
)
from .views_tarifas import importar_tarifas_view


@admin.register(Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "tipo", "activa", "creada")
    list_filter = ("tipo", "activa")
    search_fields = ("codigo", "nombre")
    ordering = ("nombre",)


@admin.register(PuntoTarifa)
class PuntoTarifaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "activo")
    list_filter = ("activo",)
    search_fields = ("nombre",)
    ordering = ("nombre",)


@admin.register(Tarifa)
class TarifaAdmin(admin.ModelAdmin):
    list_display = ("origen", "destino", "valor", "activa", "actualizada")
    list_filter = ("activa", "origen", "destino")
    search_fields = ("origen__nombre", "destino__nombre")
    list_select_related = ("origen", "destino")
    ordering = ("origen__nombre", "destino__nombre")


@admin.register(CentroCostos)
class CentroCostosAdmin(admin.ModelAdmin):
    list_display = ("nombre", "codigo", "presupuesto_mensual", "activo")
    list_filter = ("activo",)
    search_fields = ("nombre", "codigo")
    ordering = ("nombre",)


@admin.register(Vehiculo)
class VehiculoAdmin(admin.ModelAdmin):
    list_display = (
        "placa",
        "empresa_operadora",
        "tipo",
        "capacidad",
        "aire_acondicionado",
        "es_emergencia",
        "activo",
    )
    list_filter = (
        "empresa_operadora",
        "tipo",
        "activo",
        "aire_acondicionado",
        "es_emergencia",
    )
    search_fields = ("placa", "empresa_operadora__nombre", "empresa_operadora__codigo")
    list_select_related = ("empresa_operadora",)
    ordering = ("placa",)


@admin.register(Conductor)
class ConductorAdmin(admin.ModelAdmin):
    list_display = ("usuario", "vehiculo", "telefono", "disponible")
    list_filter = ("disponible",)
    search_fields = (
        "usuario__username",
        "usuario__first_name",
        "usuario__last_name",
        "telefono",
        "vehiculo__placa",
    )
    list_select_related = ("usuario", "vehiculo")


@admin.register(Solicitud)
class SolicitudAdmin(admin.ModelAdmin):
    change_list_template = "admin/solicitudes/solicitud/change_list.html"

    list_display = (
        "id",
        "empresa_solicitante",
        "empresa_prestadora",
        "solicitante",
        "centro_costos",
        "punto_origen",
        "punto_destino",
        "fecha_hora",
        "conductor",
        "estado",
        "costo_total",
    )
    list_filter = (
        "empresa_solicitante",
        "empresa_prestadora",
        "estado",
        "tipo_vehiculo",
        "es_emergencia",
        "requiere_aire",
        "centro_costos",
    )
    search_fields = (
        "origen",
        "destino",
        "solicitante__username",
        "solicitante__first_name",
        "solicitante__last_name",
        "empresa_solicitante__nombre",
        "empresa_prestadora__nombre",
        "conductor__usuario__username",
        "conductor__vehiculo__placa",
    )
    list_select_related = (
        "empresa_solicitante",
        "empresa_prestadora",
        "solicitante",
        "centro_costos",
        "conductor",
        "conductor__usuario",
        "conductor__vehiculo",
        "tarifa",
        "punto_origen",
        "punto_destino",
    )
    ordering = ("-fecha_hora",)

    def get_urls(self):
        urls = super().get_urls()
        urls_personalizadas = [
            path(
                "importar-tarifas/",
                self.admin_site.admin_view(importar_tarifas_view),
                name="solicitudes_importar_tarifas",
            ),
        ]
        return urls_personalizadas + urls


@admin.register(ReglasTarifa)
class ReglasTarifaAdmin(admin.ModelAdmin):
    list_display = (
        "__str__",
        "minutos_espera_gratis",
        "valor_minuto_espera",
        "adicional_zonas_distintas",
        "adicional_cambio_municipio",
        "adicional_santander",
    )

    def has_add_permission(self, request):
        return not ReglasTarifa.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


User = get_user_model()


class PerfilInline(admin.StackedInline):
    model = PerfilUsuario
    can_delete = False
    max_num = 1
    verbose_name_plural = "Perfil (rol y empresa)"


admin.site.unregister(User)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    inlines = [PerfilInline]
    list_display = BaseUserAdmin.list_display + ("perfil_resumen",)

    @admin.display(description="Perfil")
    def perfil_resumen(self, obj):
        perfil = getattr(obj, "perfil", None)
        if perfil is None:
            return "—"
        return f"{perfil.get_rol_display()} · {perfil.empresa or 'sin empresa'}"
