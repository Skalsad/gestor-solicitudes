from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import SolicitudForm
from .models import Conductor, Solicitud

ESTADOS_COLA = [Solicitud.Estado.PENDIENTE, Solicitud.Estado.APROBADA]
ESTADOS_ACTIVOS = [
    Solicitud.Estado.ASIGNADA,
    Solicitud.Estado.ACEPTADA,
    Solicitud.Estado.EN_CAMINO,
    Solicitud.Estado.EN_CURSO,
]

# acción del conductor: (estado en el que debe estar, estado al que pasa)
TRANSICIONES = {
    "aceptar": (Solicitud.Estado.ASIGNADA, Solicitud.Estado.ACEPTADA),
    "rechazar": (Solicitud.Estado.ASIGNADA, Solicitud.Estado.APROBADA),
    "en_camino": (Solicitud.Estado.ACEPTADA, Solicitud.Estado.EN_CAMINO),
    "iniciar": (Solicitud.Estado.EN_CAMINO, Solicitud.Estado.EN_CURSO),
    "finalizar": (Solicitud.Estado.EN_CURSO, Solicitud.Estado.COMPLETADA),
}


def rol_de(user):
    if user.is_superuser:
        return "Administrador"
    grupo = user.groups.first()
    return grupo.name if grupo else "Sin rol"


def solo_roles(*roles):
    """Permite el acceso solo a los grupos indicados (y al superusuario)."""
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            u = request.user
            if u.is_superuser or u.groups.filter(name__in=roles).exists():
                return vista(request, *args, **kwargs)
            raise PermissionDenied
        return login_required(envoltura)
    return decorador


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


def perfil_conductor(user):
    return Conductor.objects.filter(usuario=user).select_related("vehiculo").first()


@login_required
def inicio(request):
    return render(request, "solicitudes/inicio.html", {"rol": rol_de(request.user)})


@login_required
def nueva_solicitud(request):
    if request.method == "POST":
        form = SolicitudForm(request.POST)
        if form.is_valid():
            solicitud = form.save(commit=False)
            solicitud.solicitante = request.user
            solicitud.save()
            messages.success(request, "Solicitud enviada.")
            return redirect("mis_solicitudes")
    else:
        form = SolicitudForm()
    return render(request, "solicitudes/nueva.html", {"form": form})


@login_required
def mis_solicitudes(request):
    solicitudes = Solicitud.objects.filter(solicitante=request.user).select_related(
        "centro_costos", "conductor__usuario"
    )
    return render(request, "solicitudes/mis_solicitudes.html", {"solicitudes": solicitudes})


@solo_roles("Despachador")
def panel_despacho(request):
    cola = (
        Solicitud.objects.filter(estado__in=ESTADOS_COLA)
        .select_related("centro_costos", "solicitante")
        .order_by("-es_emergencia", "fecha_hora")
    )
    return render(
        request,
        "solicitudes/panel.html",
        {"cola": cola, "en_linea": conductores_libres()},
    )


@solo_roles("Despachador")
def asignar(request, pk):
    solicitud = get_object_or_404(Solicitud, pk=pk, estado__in=ESTADOS_COLA)
    candidatos = conductores_compatibles(solicitud)
    if request.method == "POST":
        elegido = request.POST.get("conductor", "")
        conductor = candidatos.filter(pk=elegido).first() if elegido.isdigit() else None
        if conductor is None:
            messages.error(request, "Elige un conductor de la lista.")
        else:
            solicitud.conductor = conductor
            solicitud.estado = Solicitud.Estado.ASIGNADA
            solicitud.save()
            messages.success(
                request, f"Solicitud #{solicitud.pk} asignada a {conductor}."
            )
            return redirect("panel_despacho")
    return render(
        request,
        "solicitudes/asignar.html",
        {"solicitud": solicitud, "candidatos": candidatos},
    )


@solo_roles("Conductor")
def conductor_panel(request):
    conductor = perfil_conductor(request.user)
    servicios, historial = [], []
    if conductor:
        servicios = conductor.servicios.filter(estado__in=ESTADOS_ACTIVOS).select_related(
            "centro_costos", "solicitante"
        ).order_by("fecha_hora")
        historial = conductor.servicios.filter(
            estado=Solicitud.Estado.COMPLETADA
        ).order_by("-fecha_hora")[:5]
    return render(
        request,
        "solicitudes/conductor.html",
        {"conductor": conductor, "servicios": servicios, "historial": historial},
    )


@solo_roles("Conductor")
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


@solo_roles("Conductor")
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
            messages.error(request, "Indica en cuántos minutos llegas (entre 1 y 240).")
            return redirect("conductor_panel")
        solicitud.minutos_llegada = int(minutos)

    if accion == "rechazar":
        solicitud.conductor = None
        solicitud.minutos_llegada = None

    solicitud.estado = estado_nuevo
    solicitud.save()
    messages.success(request, f"Servicio #{solicitud.pk}: {solicitud.get_estado_display()}.")
    return redirect("conductor_panel")