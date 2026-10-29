from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from .forms import SolicitudForm
from .models import Conductor, Empresa, PerfilUsuario, Solicitud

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


# -------------------------------------------------------------- inicio

@login_required
def inicio(request):
    rol = rol_de(request.user)
    if rol == Rol.CLIENTE:
        return redirect("mis_solicitudes")
    if rol == Rol.CONDUCTOR:
        return redirect("conductor_panel")
    if rol == Rol.ADMINISTRADOR:
        return redirect("administracion")
    return render(request, "solicitudes/sin_perfil.html")


# ------------------------------------------------------------- cliente

@solo_roles(Rol.CLIENTE, Rol.ADMINISTRADOR)
def nueva_solicitud(request):
    if request.method == "POST":
        form = SolicitudForm(request.POST, usuario=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Solicitud enviada.")
            return redirect("inicio")
    else:
        form = SolicitudForm(usuario=request.user)
    return render(request, "solicitudes/nueva.html", {"form": form})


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
def administracion(request):
    visibles = solicitudes_visibles(request.user)
    por_asignar = visibles.filter(estado__in=ESTADOS_COLA).order_by(
        "-es_emergencia", "fecha_hora"
    )

    estado = request.GET.get("estado", "")
    desde = fecha_o_none(request.GET.get("desde"))
    hasta = fecha_o_none(request.GET.get("hasta"))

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
        },
    )


@solo_roles(Rol.ADMINISTRADOR)
def asignar(request, pk):
    solicitud = get_object_or_404(
        solicitudes_visibles(request.user), pk=pk, estado__in=ESTADOS_COLA
    )
    candidatos = con_servicios_del_mes(conductores_compatibles(solicitud))

    if request.method == "POST":
        elegido = request.POST.get("conductor", "")
        conductor = candidatos.filter(pk=elegido).first() if elegido.isdigit() else None
        if conductor is None:
            messages.error(request, "Elige un conductor de la lista.")
        else:
            solicitud.conductor = conductor
            solicitud.estado = Estado.ASIGNADA
            if solicitud.empresa_prestadora is None:
                solicitud.empresa_prestadora = conductor.vehiculo.empresa_operadora
            solicitud.save()
            messages.success(
                request, f"Solicitud #{solicitud.pk} asignada a {conductor}."
            )
            return redirect("administracion")

    return render(
        request,
        "solicitudes/asignar.html",
        {"solicitud": solicitud, "candidatos": candidatos},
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
    solicitud = get_object_or_404(Solicitud, pk=pk, conductor=conductor)
    estado_requerido, estado_nuevo = TRANSICIONES[accion]

    if solicitud.estado != estado_requerido:
        messages.error(request, "Esa acción ya no está disponible para este servicio.")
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

    if accion == "rechazar":
        solicitud.conductor = None
        solicitud.minutos_llegada = None

    if accion == "finalizar":
        solicitud.novedades_conductor = (
            request.POST.get("novedades_conductor", "").strip()
        )

    solicitud.estado = estado_nuevo
    solicitud.save()
    messages.success(
        request,
        f"Servicio #{solicitud.pk}: {solicitud.get_estado_display()}.",
    )
    return redirect("conductor_panel")
