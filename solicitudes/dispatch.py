from datetime import timedelta

from django.db.models import Count, Q, Exists, OuterRef
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from .models import (
    Conductor,
    Empresa,
    NotificacionSupervisor,
    OfertaConductor,
    PerfilUsuario,
    Solicitud,
)


ESTADOS_ACTIVOS = [
    Solicitud.Estado.ASIGNADA,
    Solicitud.Estado.ACEPTADA,
    Solicitud.Estado.EN_CAMINO,
    Solicitud.Estado.EN_CURSO,
]

def obtener_duracion_oferta(solicitud):
    duraciones = {
        Solicitud.Prioridad.NORMAL: 60,
        Solicitud.Prioridad.ALTA: 30,
        Solicitud.Prioridad.ALTISIMA: 15,
    }

    return duraciones.get(solicitud.prioridad, 60)


def _limites_mes_actual():
    hoy = timezone.localdate()
    inicio = hoy.replace(day=1)

    if inicio.month == 12:
        siguiente_mes = inicio.replace(
            year=inicio.year + 1, month=1
        )
    else:
        siguiente_mes = inicio.replace(month=inicio.month + 1)

    return inicio, siguiente_mes


def conductores_compatibles(solicitud, excluir_ofertados=True):
    """
    Busca conductores disponibles y compatibles.
    Distribuye servicios según la menor carga del mes.
    En emergencias, prioriza vehículos de emergencia.
    """
    inicio, siguiente_mes = _limites_mes_actual()

    # Busca otros servicios activos del conductor.
    # No cuenta la solicitud que estamos intentando asignar.
    otros_servicios_activos = Solicitud.objects.filter(
        conductor_id=OuterRef("pk"),
        estado__in=ESTADOS_ACTIVOS,
    ).exclude(pk=solicitud.pk)

    qs = (
        Conductor.objects.filter(
            disponible=True,
            vehiculo__isnull=False,
            vehiculo__activo=True,
            vehiculo__capacidad__gte=solicitud.num_pasajeros,
            vehiculo__tipo=solicitud.tipo_vehiculo,
        )
        .annotate(
            tiene_otro_servicio_activo=Exists(otros_servicios_activos)
        )
        .filter(tiene_otro_servicio_activo=False)
        .select_related(
            "usuario",
            "vehiculo",
            "vehiculo__empresa_operadora",
        )
    )

    if solicitud.requiere_aire:
        qs = qs.filter(vehiculo__aire_acondicionado=True)

    # Si la solicitud ya tiene transportadora, respetarla.
    if solicitud.empresa_prestadora_id:
        qs = qs.filter(
            vehiculo__empresa_operadora_id=solicitud.empresa_prestadora_id
        )
    else:
        aloha = Empresa.objects.filter(
            tipo=Empresa.Tipo.TRANSPORTADORA,
            activa=True,
        ).filter(
            Q(nombre__iexact="Aloha") | Q(codigo__iexact="ALOHA")
        ).first()

        if aloha is None:
            return qs.none()

        qs = qs.filter(
            vehiculo__empresa_operadora=aloha
        )

    if excluir_ofertados:
        qs = qs.exclude(
            ofertas_recibidas__solicitud=solicitud
        )

    qs = qs.annotate(
        servicios_mes=Count(
            "servicios",
            filter=(
                Q(servicios__fecha_hora__date__gte=inicio)
                & Q(servicios__fecha_hora__date__lt=siguiente_mes)
                & ~Q(servicios__estado=Solicitud.Estado.CANCELADA)
            ),
            distinct=True,
        )
    )

        # Las emergencias y las solicitudes Altísimas
    # dan preferencia a vehículos habilitados para emergencias.
    if (
        solicitud.es_emergencia
        or solicitud.prioridad == Solicitud.Prioridad.ALTISIMA
    ):
        qs = qs.order_by(
            "-vehiculo__es_emergencia",
            "servicios_mes",
            "usuario__first_name",
            "pk",
        )
    else:
        qs = qs.order_by(
            "servicios_mes",
            "usuario__first_name",
            "pk",
        )

    return qs.distinct()


@transaction.atomic
def crear_siguiente_oferta(solicitud_id, duracion_segundos=None):
    solicitud = Solicitud.objects.select_for_update().get(pk=solicitud_id)

    if solicitud.estado != Solicitud.Estado.APROBADA:
        return None

    if duracion_segundos is None:
        duracion_segundos = obtener_duracion_oferta(solicitud)

    if duracion_segundos < 1:
        raise ValueError("La duración de la oferta debe ser positiva.")

    ahora = timezone.now()

    # Primera ronda: conductores que nunca recibieron esta solicitud.
    conductor = conductores_compatibles(
        solicitud,
        excluir_ofertados=True,
    ).first()

    oferta_anterior = None

    # Segunda ronda: solo conductores cuya última oferta venció.
    if conductor is None:
        ofertas_vencidas = OfertaConductor.objects.filter(
            solicitud=solicitud,
            estado=OfertaConductor.Estado.VENCIDA,
        ).select_related("conductor")

        ids_vencidos = list(
            ofertas_vencidas.values_list("conductor_id", flat=True)
        )

        if ids_vencidos:
            candidatos = conductores_compatibles(
                solicitud,
                excluir_ofertados=False,
            ).filter(pk__in=ids_vencidos)

            conductor = candidatos.first()

            if conductor:
                oferta_anterior = ofertas_vencidas.filter(
                    conductor=conductor
                ).first()

    if conductor is None:
        # No hay nuevos conductores ni ofertas vencidas que puedan reintentarse.
        supervisores = PerfilUsuario.objects.filter(
            rol=PerfilUsuario.Rol.ADMINISTRADOR,
            usuario__is_active=True,
        ).select_related("usuario")

        for perfil in supervisores:
            NotificacionSupervisor.objects.get_or_create(
                usuario=perfil.usuario,
                solicitud=solicitud,
                defaults={
                    "mensaje": (
                        f"La solicitud #{solicitud.pk} agotó sus "
                        "conductores disponibles. Requiere revisión."
                    )
                },
            )

        return None

    vence_en = ahora + timedelta(seconds=duracion_segundos)

    if oferta_anterior:
        # Reutilizar la oferta vencida por la restricción única existente.
        oferta_anterior.estado = OfertaConductor.Estado.PENDIENTE
        oferta_anterior.creada = ahora
        oferta_anterior.vence_en = vence_en
        oferta_anterior.respondida_en = None
        oferta_anterior.save(
            update_fields=[
                "estado",
                "creada",
                "vence_en",
                "respondida_en",
            ]
        )
        oferta = oferta_anterior
    else:
        oferta = OfertaConductor.objects.create(
            solicitud=solicitud,
            conductor=conductor,
            estado=OfertaConductor.Estado.PENDIENTE,
            vence_en=vence_en,
        )

    
    solicitud.conductor = conductor
    solicitud.estado = Solicitud.Estado.ASIGNADA

    # Registrar el momento de la asignación automática.
    solicitud.asignada_en = ahora

    # Limpiar tiempos de un intento o conductor anterior.
    solicitud.aceptada_en = None
    solicitud.en_camino_en = None
    solicitud.llegada_en = None
    solicitud.iniciada_en = None
    solicitud.finalizada_en = None
    solicitud.minutos_llegada = None
    solicitud.minutos_espera = 0

    if solicitud.empresa_prestadora_id is None:
        solicitud.empresa_prestadora = conductor.vehiculo.empresa_operadora

    solicitud.save(
        update_fields=[
            "conductor",
            "estado",
            "empresa_prestadora",
            "asignada_en",
            "aceptada_en",
            "en_camino_en",
            "llegada_en",
            "iniciada_en",
            "finalizada_en",
            "minutos_llegada",
            "minutos_espera",
            "actualizada",
        ]
    )


    return oferta
