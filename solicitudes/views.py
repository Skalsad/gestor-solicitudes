from django.contrib.auth.decorators import login_required
from django.shortcuts import render


def rol_de(user):
    if user.is_superuser:
        return "Administrador"
    grupo = user.groups.first()
    return grupo.name if grupo else "Sin rol"


@login_required
def inicio(request):
    return render(request, "solicitudes/inicio.html", {"rol": rol_de(request.user)})