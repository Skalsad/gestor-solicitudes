
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import redirect, render
from django.urls import reverse

from .forms import ArchivoTarifasForm
from .importador_tarifas import importar_matriz_tarifas


@staff_member_required
def importar_tarifas_view(request):
    if request.method == "POST":
        form = ArchivoTarifasForm(request.POST, request.FILES)

        if form.is_valid():
            try:
                resultado = importar_matriz_tarifas(
                    form.cleaned_data["archivo"]
                )
            except ValueError as error:
                form.add_error("archivo", str(error))
            else:
                messages.success(
                    request,
                    (
                        "Importación terminada. "
                        f"Puntos procesados: {resultado['puntos']}. "
                        f"Tarifas creadas: {resultado['creadas']}. "
                        f"Tarifas actualizadas: {resultado['actualizadas']}."
                    ),
                )
                return redirect(
                    reverse("admin:solicitudes_importar_tarifas")
                )
    else:
        form = ArchivoTarifasForm()

    return render(
        request,
        "admin/importar_tarifas.html",
        {"form": form},
    )
