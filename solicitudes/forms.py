from django import forms
from django.utils import timezone

from .models import CentroCostos, Solicitud


class SolicitudForm(forms.ModelForm):
    class Meta:
        model = Solicitud
        fields = [
            "centro_costos", "origen", "destino", "fecha_hora", "num_pasajeros",
            "tipo_vehiculo", "requiere_aire", "es_emergencia", "motivo", "observaciones",
        ]
        widgets = {
            "fecha_hora": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["centro_costos"].queryset = CentroCostos.objects.filter(activo=True)
        self.fields["fecha_hora"].input_formats = ["%Y-%m-%dT%H:%M"]

    def clean_fecha_hora(self):
        fecha = self.cleaned_data["fecha_hora"]
        if fecha < timezone.now():
            raise forms.ValidationError("La fecha y hora deben ser futuras.")
        return fecha