from django import forms
from django.utils import timezone

from .models import CentroCostos, PuntoTarifa, Solicitud
from .tarifas import buscar_tarifa


class SolicitudForm(forms.ModelForm):
    class Meta:
        model = Solicitud
        fields = [
            "centro_costos",
            "punto_origen",
            "origen",
            "punto_destino",
            "destino",
            "fecha_hora",
            "num_pasajeros",
            "tipo_vehiculo",
            "requiere_aire",
            "es_emergencia",
            "motivo",
            "observaciones",
        ]
        labels = {
            "punto_origen": "Punto de origen",
            "origen": "Dirección de recogida",
            "punto_destino": "Punto de destino",
            "destino": "Dirección de destino",
        }
        widgets = {
            "fecha_hora": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tarifa = None
        self.fields["centro_costos"].queryset = CentroCostos.objects.filter(activo=True)

        puntos = PuntoTarifa.objects.filter(activo=True)
        for campo in ("punto_origen", "punto_destino"):
            self.fields[campo].queryset = puntos
            self.fields[campo].required = True

        self.fields["fecha_hora"].input_formats = ["%Y-%m-%dT%H:%M"]

    def clean_fecha_hora(self):
        fecha = self.cleaned_data["fecha_hora"]
        if fecha < timezone.now():
            raise forms.ValidationError("La fecha y hora deben ser futuras.")
        return fecha

    def clean(self):
        datos = super().clean()
        origen = datos.get("punto_origen")
        destino = datos.get("punto_destino")

        if origen and destino:
            self.tarifa = buscar_tarifa(origen, destino)
            if self.tarifa is None:
                raise forms.ValidationError(
                    f"No hay una tarifa definida de {origen} a {destino}. "
                    "Elige otros puntos o avisa a quien administra las tarifas."
                )
        return datos

    def save(self, commit=True):
        solicitud = super().save(commit=False)
        if self.tarifa is not None:
            solicitud.tarifa = self.tarifa
            solicitud.valor_tarifa_aplicada = self.tarifa.valor
            solicitud.costo_total = self.tarifa.valor
        if commit:
            solicitud.save()
        return solicitud


class ArchivoTarifasForm(forms.Form):
    archivo = forms.FileField(
        label="Archivo Excel de tarifas",
        help_text="Selecciona un archivo Excel .xlsx.",
    )

    def clean_archivo(self):
        archivo = self.cleaned_data["archivo"]

        if not archivo.name.lower().endswith(".xlsx"):
            raise forms.ValidationError("El archivo debe tener extensión .xlsx.")

        if archivo.size > 10 * 1024 * 1024:
            raise forms.ValidationError("El archivo no puede superar los 10 MB.")

        return archivo