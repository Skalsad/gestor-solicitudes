from .dispatch import (
    crear_siguiente_oferta,
    conductores_compatibles as conductores_compatibles_despacho,
    obtener_duracion_oferta,
)

from functools import wraps

from datetime import date, timedelta
from datetime import date
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.dateparse import parse_date

from .reportes import (
    obtener_servicios_compartidos,
    obtener_resumen,
    generar_excel,
    generar_pdf,
)
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from django.db import transaction
from django.db.models import Count, Q

from .forms import SolicitudForm
from .models import (
    Conductor,
    Empresa,
    HistorialPrioridad,
    NotificacionSupervisor,
    OfertaConductor,
    PerfilUsuario,
    Solicitud,
)
from .dispatch import (
    crear_siguiente_oferta,
    conductores_compatibles as conductores_compatibles_despacho,
)
Rol = PerfilUsuario.Rol
Estado = Solicitud.Estado

ESTADOS_COLA = [Estado.PENDIENTE, Estado.APROBADA]
ESTADOS_ACTIVOS = [Estado.ASIGNADA, Estado.ACEPTADA, Estado.EN_CAMINO, Estado.EN_CURSO]
ESTADOS_CANCELABLES = ESTADOS_COLA + [Estado.ASIGNADA, Estado.ACEPTADA]

# acción del conductor: (estado en el que debe estar, estado al que pasa)
TRANSICIONES = {
    "aceptar": (Estado.ASIGNADA, Estado.ACEPTADA),
    "rechazar": (Estado.ASIGNADA, Estado.APROBADA),
    "en_camino": (Estado.ACEPTADA, Estado.EN_CAMINO),
    "llegue": (Estado.EN_CAMINO, Estado.EN_CAMINO),
    "iniciar": (Estado.EN_CAMINO, Estado.EN_CURSO),
    "finalizar": (Estado.EN_CURSO, Estado.COMPLETADA),
}


# ---------------------------------------------------------------- permisos

def rol_de(user):
    if user.is_superuser:
        return Rol.ADMINISTRADOR
    perfil = getattr(user, "perfil", None)
    return perfil.rol if perfil else None


def solo_roles(*roles):
    """Permite el acceso solo a los roles indicados."""
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            if rol_de(request.user) in roles:
                return vista(request, *args, **kwargs)
            raise PermissionDenied
        return login_required(envoltura)
    return decorador

def solo_administradores_aloha(vista):
    """Permite el acceso únicamente a administradores de ALOHA."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        perfil = getattr(request.user, "perfil", None)
        empresa = perfil.empresa if perfil else None

        if (
            rol_de(request.user) != Rol.ADMINISTRADOR
            or empresa is None
            or empresa.tipo != Empresa.Tipo.TRANSPORTADORA
            or empresa.codigo != "900703910-1"
        ):
            raise PermissionDenied

        return vista(request, *args, **kwargs)

    return login_required(envoltura)

@login_required
def inicio(request):
    rol = rol_de(request.user)

    if rol == Rol.CLIENTE:
        return redirect("mis_solicitudes")

    if rol == Rol.CONDUCTOR:
        return redirect("conductor_panel")

    if rol == Rol.ADMINISTRADOR:
        perfil = getattr(request.user, "perfil", None)
        empresa = getattr(perfil, "empresa", None)

        if empresa and empresa.codigo == "890300466-5":
            return redirect("administracion_tq")

        if empresa and empresa.codigo == "900703910-1":
            return redirect("administracion")

        return render(request, "solicitudes/sin_perfil.html")

    return render(request, "solicitudes/sin_perfil.html")

def solicitudes_visibles(user):
    """Solicitudes que este usuario puede ver, según su rol y su empresa."""
    base = Solicitud.objects.select_related(
        "centro_costos", "solicitante", "empresa_solicitante", "empresa_prestadora",
        "punto_origen", "punto_destino", "conductor__usuario", "conductor__vehiculo",
    )
    if user.is_superuser:
        return base

    rol = rol_de(user)
    if rol == Rol.CLIENTE:
        return base.filter(solicitante=user)

    if rol == Rol.ADMINISTRADOR:
        empresa = user.perfil.empresa
        if empresa is None:
            return base.none()
        if empresa.tipo == Empresa.Tipo.TRANSPORTADORA:
            # lo suyo, más las solicitudes aún sin transportadora definida
            return base.filter(
                Q(empresa_prestadora=empresa) | Q(empresa_prestadora__isnull=True)
            )
        return base.filter(empresa_solicitante=empresa)

    return base.none()


def flota_visible(user):
    qs = Conductor.objects.select_related("usuario", "vehiculo")
    if user.is_superuser:
        return qs
    perfil = getattr(user, "perfil", None)
    empresa = perfil.empresa if perfil else None
    if empresa is None:
        return qs.none()
    if empresa.tipo == Empresa.Tipo.TRANSPORTADORA:
        return qs.filter(vehiculo__empresa_operadora=empresa)
    return qs  # una empresa contratante ve la flota, solo lectura


# --------------------------------------------------------- conductores

def conductores_libres():
    return (
        Conductor.objects.filter(
            disponible=True, vehiculo__isnull=False, vehiculo__activo=True
        )
        .exclude(servicios__estado__in=ESTADOS_ACTIVOS)
        .select_related("usuario", "vehiculo")
    )


def conductores_compatibles(solicitud):
    qs = conductores_libres().filter(vehiculo__capacidad__gte=solicitud.num_pasajeros)
    if solicitud.requiere_aire:
        qs = qs.filter(vehiculo__aire_acondicionado=True)
    if not solicitud.es_emergencia:
        qs = qs.filter(vehiculo__es_emergencia=False)
    return qs


def con_servicios_del_mes(qs):
    """Agrega cuántos servicios lleva cada conductor este mes y ordena de menos a más."""
    inicio = timezone.localdate().replace(day=1)
    return qs.annotate(
        servicios_mes=Count(
            "servicios",
            filter=Q(servicios__fecha_hora__date__gte=inicio)
            & ~Q(servicios__estado=Estado.CANCELADA),
            distinct=True,
        )
    ).order_by("servicios_mes", "usuario__first_name", "pk")


def perfil_conductor(user):
    return Conductor.objects.filter(usuario=user).select_related("vehiculo").first()


def fecha_o_none(texto):
    try:
        return parse_date(texto or "")
    except ValueError:
        return None

# ------------------------------------------------------------- cliente


@solo_roles(Rol.CLIENTE, Rol.ADMINISTRADOR)
def nueva_solicitud(request):
    if request.method == "POST":
        form = SolicitudForm(request.POST, usuario=request.user)

        if form.is_valid():
            solicitud = form.save(commit=False)
            solicitud.estado = Estado.APROBADA
            solicitud.save()

            oferta = crear_siguiente_oferta(solicitud.pk)

            if oferta:
                messages.success(
                    request,
                    f"Solicitud #{solicitud.pk} creada. "
                    "Se ha enviado una oferta al primer conductor.",
                )
            else:
                messages.warning(
                    request,
                    f"Solicitud #{solicitud.pk} creada, pero no hay "
                    "conductores compatibles disponibles en este momento.",
                )

            return redirect("inicio")
    else:
        form = SolicitudForm(usuario=request.user)

    return render(
        request,
        "solicitudes/nueva.html",
        {"form": form},
    )

@solo_roles(Rol.CLIENTE)
def mis_solicitudes(request):
    return render(
        request,
        "solicitudes/mis_solicitudes.html",
        {
            "solicitudes": solicitudes_visibles(request.user),
            "cancelables": ESTADOS_CANCELABLES,
        },
    )


@solo_roles(Rol.CLIENTE, Rol.ADMINISTRADOR)
@require_POST
def cancelar(request, pk):
    solicitud = get_object_or_404(
        solicitudes_visibles(request.user), pk=pk, estado__in=ESTADOS_CANCELABLES
    )
    solicitud.estado = Estado.CANCELADA
    solicitud.save()
    messages.success(request, f"Solicitud #{solicitud.pk} cancelada.")
    return redirect("inicio")


# ------------------------------------------------------- administrador

@solo_roles(Rol.ADMINISTRADOR)
def administracion_tq(request):
    empresa = getattr(request.user.perfil, "empresa", None)

    if (
        empresa is None
        or empresa.tipo != Empresa.Tipo.CONTRATANTE
        or empresa.codigo != "890300466-5"
    ):
        raise PermissionDenied

    solicitudes = (
        solicitudes_visibles(request.user)
        .filter(empresa_solicitante=empresa)
        .exclude(
            estado__in=[
                Estado.COMPLETADA,
                Estado.CANCELADA,
            ]
        )
        .order_by("-fecha_hora")
    )

    return render(
        request,
        "solicitudes/administracion_tq.html",
        {
            "solicitudes": solicitudes,
            "prioridades": Solicitud.Prioridad.choices,
        },
    )


@solo_roles(Rol.ADMINISTRADOR)
@require_POST
def cambiar_prioridad(request, pk):
    empresa = getattr(request.user.perfil, "empresa", None)

    if (
        empresa is None
        or empresa.tipo != Empresa.Tipo.CONTRATANTE
        or empresa.codigo != "890300466-5"
    ):
        raise PermissionDenied

    with transaction.atomic():
        solicitud = get_object_or_404(
            Solicitud.objects.select_for_update(),
            pk=pk,
            empresa_solicitante=empresa,
        )

        if solicitud.estado in [
            Estado.COMPLETADA,
            Estado.CANCELADA,
        ]:
            messages.error(
                request,
                "No se puede modificar la prioridad de una solicitud finalizada.",
            )
            return redirect("administracion_tq")

        nueva_prioridad = request.POST.get("prioridad", "")
        motivo = request.POST.get("motivo", "").strip()

        prioridades_validas = dict(Solicitud.Prioridad.choices)

        if nueva_prioridad not in prioridades_validas:
            messages.error(request, "La prioridad seleccionada no es válida.")
            return redirect("administracion_tq")

        if not motivo:
            messages.error(request, "Debes indicar el motivo del cambio.")
            return redirect("administracion_tq")

        if len(motivo) > 500:
            messages.error(request, "El motivo no puede superar 500 caracteres.")
            return redirect("administracion_tq")

        prioridad_anterior = solicitud.prioridad

        if prioridad_anterior == nueva_prioridad:
            messages.warning(request, "La solicitud ya tiene esa prioridad.")
            return redirect("administracion_tq")

        solicitud.prioridad = nueva_prioridad
        solicitud.save(update_fields=["prioridad"])

        HistorialPrioridad.objects.create(
            solicitud=solicitud,
            prioridad_anterior=prioridad_anterior,
            prioridad_nueva=nueva_prioridad,
            usuario=request.user,
            motivo=motivo,
        )

        oferta_pendiente = (
            OfertaConductor.objects.select_for_update()
            .filter(
                solicitud=solicitud,
                estado=OfertaConductor.Estado.PENDIENTE,
            )
            .first()
        )

        if oferta_pendiente and oferta_pendiente.vence_en > timezone.now():
            oferta_pendiente.vence_en = (
        timezone.now()
        + timedelta(seconds=obtener_duracion_oferta(solicitud))
    )
    oferta_pendiente.save(update_fields=["vence_en"])

    messages.success(
        request,
        f"Prioridad de la solicitud #{solicitud.pk} actualizada correctamente.",
    )

    return redirect("administracion_tq")

@solo_administradores_aloha
def administracion(request):
    visibles = solicitudes_visibles(request.user)

    solicitudes_con_oferta_pendiente = OfertaConductor.objects.filter(
        estado=OfertaConductor.Estado.PENDIENTE
    ).values_list("solicitud_id", flat=True)

    por_asignar = visibles.filter(
        Q(estado__in=ESTADOS_COLA)
        | Q(
            estado=Estado.ASIGNADA,
            pk__in=solicitudes_con_oferta_pendiente,
        )
    ).order_by("-es_emergencia", "fecha_hora")

    estado = request.GET.get("estado", "")
    desde = fecha_o_none(request.GET.get("desde"))
    hasta = fecha_o_none(request.GET.get("hasta"))

        # Notificaciones del supervisor
    notificaciones = NotificacionSupervisor.objects.filter(
        usuario=request.user
    ).select_related(
        "solicitud"
    ).order_by("-creada")

    viajes = visibles
    if estado in Estado.values:
        viajes = viajes.filter(estado=estado)
    if desde:
        viajes = viajes.filter(fecha_hora__date__gte=desde)
    if hasta:
        viajes = viajes.filter(fecha_hora__date__lte=hasta)

    return render(
        request,
        "solicitudes/administracion.html",
        {
            "por_asignar": por_asignar,
            "viajes": viajes[:100],
            "flota": con_servicios_del_mes(flota_visible(request.user)),
            "estados": Estado.choices,
            "estado": estado,
            "desde": request.GET.get("desde", ""),
            "hasta": request.GET.get("hasta", ""),
            "cancelables": ESTADOS_CANCELABLES,
            "notificaciones": notificaciones,
        },
    )


@solo_administradores_aloha
@require_POST
def marcar_notificacion_leida(request, pk):
    notificacion = get_object_or_404(
        NotificacionSupervisor,
        pk=pk,
        usuario=request.user,
    )

    notificacion.leida = True
    notificacion.save(update_fields=["leida"])

    messages.success(
        request,
        "Notificación marcada como leída.",
    )

    return redirect("administracion")

@solo_administradores_aloha
def asignar(request, pk):
    solicitud = get_object_or_404(
        solicitudes_visibles(request.user),
        pk=pk,
        estado__in=ESTADOS_COLA + [Estado.ASIGNADA],
    )

    # Buscar conductores compatibles y ordenarlos por servicios del mes.
    candidatos = conductores_compatibles_despacho(
        solicitud,
        excluir_ofertados=False,
    )

    if request.method == "POST":
        elegido = request.POST.get("conductor", "")

        with transaction.atomic():
            # Bloquear la solicitud para evitar cambios simultáneos.
            solicitud = get_object_or_404(
                solicitudes_visibles(request.user).select_for_update(),
                pk=pk,
                estado__in=ESTADOS_COLA + [Estado.ASIGNADA],
            )

            # Volver a comprobar la disponibilidad del conductor.
            candidatos_actualizados = conductores_compatibles_despacho(
                solicitud,
                excluir_ofertados=False,
            )

            conductor = (
                candidatos_actualizados.filter(pk=elegido).first()
                if elegido.isdigit()
                else None
            )

            if conductor is None:
                messages.error(
                    request,
                    "El conductor elegido ya no está disponible "
                    "o no cumple los requisitos del servicio.",
                )
            else:
                ahora = timezone.now()

                # Cancelar las ofertas pendientes de esta solicitud.
                OfertaConductor.objects.filter(
                    solicitud=solicitud,
                    estado=OfertaConductor.Estado.PENDIENTE,
                ).update(
                    estado=OfertaConductor.Estado.CANCELADA,
                    respondida_en=ahora,
                )

                # Asignar el servicio al conductor seleccionado.
                solicitud.conductor = conductor
                solicitud.estado = Estado.ASIGNADA
                solicitud.minutos_llegada = None

                ahora = timezone.now()
                solicitud.asignada_en = ahora
                solicitud.aceptada_en = None
                solicitud.en_camino_en = None
                solicitud.llegada_en = None
                solicitud.iniciada_en = None
                solicitud.finalizada_en = None

                if solicitud.empresa_prestadora_id is None:
                    solicitud.empresa_prestadora = (
                        conductor.vehiculo.empresa_operadora
                    )

                # Se conserva el valor y la tarifa ya calculados.
                solicitud.save()

                messages.success(
                    request,
                    f"Solicitud #{solicitud.pk} asignada a {conductor}. "
                    "Las ofertas anteriores pendientes fueron canceladas.",
                )
                return redirect("administracion")

    return render(
        request,
        "solicitudes/asignar.html",
        {
            "solicitud": solicitud,
            "candidatos": candidatos,
        },
    )


# ----------------------------------------------------------- conductor

@solo_roles(Rol.CONDUCTOR)
def conductor_panel(request):
    conductor = perfil_conductor(request.user)
    servicios, historial = [], []
    if conductor:
        servicios = conductor.servicios.filter(estado__in=ESTADOS_ACTIVOS).select_related(
            "centro_costos", "solicitante"
        ).order_by("fecha_hora")
        historial = conductor.servicios.filter(
            estado=Estado.COMPLETADA
        ).order_by("-fecha_hora")[:5]
    return render(
        request,
        "solicitudes/conductor.html",
        {"conductor": conductor, "servicios": servicios, "historial": historial},
    )


@solo_roles(Rol.CONDUCTOR)
@require_POST
def conductor_disponibilidad(request):
    conductor = perfil_conductor(request.user)
    if conductor is None:
        raise Http404
    if conductor.disponible:
        if conductor.servicios.filter(estado__in=ESTADOS_ACTIVOS).exists():
            messages.error(request, "Tienes un servicio activo; termínalo antes de salir de línea.")
        else:
            conductor.disponible = False
            conductor.save()
            messages.success(request, "Estás fuera de línea.")
    else:
        if conductor.vehiculo is None:
            messages.error(request, "No tienes un vehículo asignado.")
        else:
            conductor.disponible = True
            conductor.save()
            messages.success(request, "Estás en línea.")
    return redirect("conductor_panel")


@solo_roles(Rol.CONDUCTOR)
@require_POST
def conductor_accion(request, pk, accion):
    if accion not in TRANSICIONES:
        raise Http404

    conductor = perfil_conductor(request.user)
    if conductor is None:
        raise Http404

    solicitud = get_object_or_404(
        Solicitud,
        pk=pk,
        conductor=conductor,
    )

    estado_requerido, estado_nuevo = TRANSICIONES[accion]

    if solicitud.estado != estado_requerido:
        messages.error(
            request,
            "Esa acción ya no está disponible para este servicio.",
        )
        return redirect("conductor_panel")

    ahora = timezone.now()
    oferta = None

    # ---------------------------------------------------------
    # Aceptar o rechazar oferta
    # ---------------------------------------------------------
    if accion in ("aceptar", "rechazar"):
        oferta = (
            OfertaConductor.objects.filter(
                solicitud=solicitud,
                conductor=conductor,
                estado=OfertaConductor.Estado.PENDIENTE,
            )
            .order_by("-creada")
            .first()
        )

        if oferta and oferta.vence_en <= ahora:
            oferta.estado = OfertaConductor.Estado.VENCIDA
            oferta.respondida_en = ahora
            oferta.save(update_fields=["estado", "respondida_en"])

            solicitud.conductor = None
            solicitud.minutos_espera = 0
            solicitud.minutos_llegada = None
            solicitud.asignada_en = None
            solicitud.aceptada_en = None
            solicitud.en_camino_en = None
            solicitud.llegada_en = None
            solicitud.iniciada_en = None
            solicitud.finalizada_en = None
            solicitud.estado = Estado.APROBADA
            solicitud.save()

            crear_siguiente_oferta(solicitud.pk)

            messages.warning(
                request,
                "La oferta venció. Se intentará contactar a otro conductor.",
            )
            return redirect("conductor_panel")

    if accion == "aceptar":
        minutos = request.POST.get("minutos", "")

        if not (minutos.isdigit() and 1 <= int(minutos) <= 240):
            messages.error(
                request,
                "Indica en cuántos minutos llegas (entre 1 y 240).",
            )
            return redirect("conductor_panel")

        solicitud.minutos_llegada = int(minutos)
        solicitud.aceptada_en = ahora

        if oferta:
            oferta.estado = OfertaConductor.Estado.ACEPTADA
            oferta.respondida_en = ahora
            oferta.save(update_fields=["estado", "respondida_en"])

    elif accion == "rechazar":
        if oferta:
            oferta.estado = OfertaConductor.Estado.RECHAZADA
            oferta.respondida_en = ahora
            oferta.save(update_fields=["estado", "respondida_en"])

        solicitud.conductor = None
        solicitud.minutos_llegada = None
        solicitud.asignada_en = None
        solicitud.aceptada_en = None
        solicitud.en_camino_en = None
        solicitud.llegada_en = None
        solicitud.iniciada_en = None
        solicitud.finalizada_en = None
        solicitud.estado = Estado.APROBADA

    # ---------------------------------------------------------
    # Salida hacia el punto de recogida
    # ---------------------------------------------------------
    elif accion == "en_camino":
        solicitud.en_camino_en = ahora

    # ---------------------------------------------------------
    # Llegada al punto: comienza el cronómetro de espera
    # ---------------------------------------------------------
    elif accion == "llegue":
        if solicitud.llegada_en is not None:
            messages.error(
                request,
                "La llegada ya fue registrada.",
            )
            return redirect("conductor_panel")

        solicitud.llegada_en = ahora

    # ---------------------------------------------------------
    # Inicio del recorrido: termina espera e inicia recorrido
    # ---------------------------------------------------------
    elif accion == "iniciar":
        if solicitud.llegada_en is None:
            messages.error(
                request,
                "Primero debes registrar tu llegada al punto de recogida.",
            )
            return redirect("conductor_panel")

        solicitud.iniciada_en = ahora

        # Calcular el tiempo real de espera en minutos.
        segundos_espera = (
            solicitud.iniciada_en - solicitud.llegada_en
        ).total_seconds()

        solicitud.minutos_espera = max(
            0,
            round(segundos_espera / 60),
        )

    # ---------------------------------------------------------
    # Finalización del recorrido
    # ---------------------------------------------------------
    elif accion == "finalizar":
        if solicitud.iniciada_en is None:
            messages.error(
                request,
                "No se puede finalizar un recorrido que no ha comenzado.",
            )
            return redirect("conductor_panel")

        solicitud.finalizada_en = ahora
        solicitud.novedades_conductor = (
            request.POST.get("novedades_conductor", "").strip()
        )

    solicitud.estado = estado_nuevo
    solicitud.save()

    if accion == "rechazar":
        crear_siguiente_oferta(solicitud.pk)

    messages.success(
        request,
        f"Servicio #{solicitud.pk}: {solicitud.get_estado_display()}.",
    )

    return redirect("conductor_panel")


@login_required
def centro_informes(request):
    perfil = getattr(request.user, "perfil", None)

    autorizado = (
        request.user.is_superuser
        or (
            perfil
            and perfil.rol == "administrador"
            and perfil.empresa
            and perfil.empresa.codigo in (
                "890300466-5",
                "900703910-1",
            )
        )
    )

    if not autorizado:
        return HttpResponse(
            "No tienes permiso para consultar estos informes.",
            status=403,
        )

    fecha_inicio_texto = request.GET.get("fecha_inicio", "")
    fecha_fin_texto = request.GET.get("fecha_fin", "")

    fecha_inicio = parse_date(fecha_inicio_texto) if fecha_inicio_texto else None
    fecha_fin = parse_date(fecha_fin_texto) if fecha_fin_texto else None

    if fecha_inicio_texto and not fecha_inicio:
        return HttpResponse("La fecha inicial no es válida.", status=400)

    if fecha_fin_texto and not fecha_fin:
        return HttpResponse("La fecha final no es válida.", status=400)

    if fecha_inicio and fecha_fin and fecha_inicio > fecha_fin:
        return HttpResponse(
            "La fecha inicial no puede ser posterior a la fecha final.",
            status=400,
        )

    servicios = obtener_servicios_compartidos(
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
    )

    resumen = obtener_resumen(servicios)

    return render(
        request,
        "solicitudes/reportes.html",
        {
            "resumen": resumen,
            "fecha_inicio": fecha_inicio_texto,
            "fecha_fin": fecha_fin_texto,
        },
    )

@login_required
def descargar_informe_pdf(request):
    perfil = getattr(request.user, "perfil", None)

    autorizado = (
        request.user.is_superuser
        or (
            perfil
            and perfil.rol == "administrador"
            and perfil.empresa
            and perfil.empresa.codigo in (
                "890300466-5",
                "900703910-1",
            )
        )
    )

    if not autorizado:
        return HttpResponse(
            "No tienes permiso para descargar estos informes.",
            status=403,
        )

    fecha_inicio = parse_date(request.GET.get("fecha_inicio", ""))
    fecha_fin = parse_date(request.GET.get("fecha_fin", ""))

    if fecha_inicio and fecha_fin and fecha_inicio > fecha_fin:
        return HttpResponse(
            "La fecha inicial no puede ser posterior a la fecha final.",
            status=400,
        )

    servicios = obtener_servicios_compartidos(
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
    )

    archivo = generar_pdf(servicios)

    response = HttpResponse(
        archivo.getvalue(),
        content_type="application/pdf",
    )

    response["Content-Disposition"] = (
        'attachment; filename="informe_servicios_TQ_ALOHA.pdf"'
    )

    return response

@login_required
def descargar_informe_excel(request):
    perfil = getattr(request.user, "perfil", None)

    autorizado = (
        request.user.is_superuser
        or (
            perfil
            and perfil.rol == "administrador"
            and perfil.empresa
            and perfil.empresa.codigo in (
                "890300466-5",
                "900703910-1",
            )
        )
    )

    if not autorizado:
        return HttpResponse(
            "No tienes permiso para descargar estos informes.",
            status=403,
        )

    fecha_inicio_texto = request.GET.get("fecha_inicio", "")
    fecha_fin_texto = request.GET.get("fecha_fin", "")

    fecha_inicio = (
        parse_date(fecha_inicio_texto)
        if fecha_inicio_texto else None
    )
    fecha_fin = (
        parse_date(fecha_fin_texto)
        if fecha_fin_texto else None
    )

    if fecha_inicio_texto and not fecha_inicio:
        return HttpResponse("La fecha inicial no es válida.", status=400)

    if fecha_fin_texto and not fecha_fin:
        return HttpResponse("La fecha final no es válida.", status=400)

    if fecha_inicio and fecha_fin and fecha_inicio > fecha_fin:
        return HttpResponse(
            "La fecha inicial no puede ser posterior a la fecha final.",
            status=400,
        )

    servicios = obtener_servicios_compartidos(
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
    )

    archivo = generar_excel(servicios)

    response = HttpResponse(
        archivo.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
    )

    response["Content-Disposition"] = (
        'attachment; filename="informe_servicios_TQ_ALOHA.xlsx"'
    )

    return response