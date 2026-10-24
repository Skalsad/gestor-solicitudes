from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from .forms import SolicitudForm
from .models import Conductor, Solicitud

ESTADOS_COLA = [Solicitud.Estado.PENDIENTE, Solicitud.Estado.APROBADA]
ESTADOS_ACTIVOS = [
    Solicitud.Estado.ASIGNADA,
    Solicitud.Estado.ACEPTADA,
    Solicitud.Estado.EN_CAMINO,
    Solicitud.Estado.EN_CURSO,
]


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