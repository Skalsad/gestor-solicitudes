from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .forms import SolicitudForm
from .models import Solicitud


def rol_de(user):
    if user.is_superuser:
        return "Administrador"
    grupo = user.groups.first()
    return grupo.name if grupo else "Sin rol"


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