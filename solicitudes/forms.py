from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import (
    CentroCostos,
    Empresa,
    PerfilUsuario,
    PuntoTarifa,
    Solicitud,
    TipoVehiculo,
)
from .tarifas import buscar_tarifa

User = get_user_model()


def es_administrador(usuario):
    if usuario is None:
        return False
    if usuario.is_superuser:
        return True
    perfil = getattr(usuario, "perfil", None)
    return perfil is not None and perfil.rol == PerfilUsuario.Rol.ADMINISTRADOR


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

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.usuario = usuario
        self.tarifa = None

        self.fields["centro_costos"].queryset = CentroCostos.objects.filter(activo=True)
        self.fields["tipo_vehiculo"].initial = TipoVehiculo.CAMIONETA

        puntos = PuntoTarifa.objects.filter(activo=True)
        for campo in ("punto_origen", "punto_destino"):
            self.fields[campo].queryset = puntos
            self.fields[campo].required = True

        self.fields["fecha_hora"].input_formats = ["%Y-%m-%dT%H:%M"]

        # Si hay más de una transportadora, quien solicita elige cuál.
        self.transportadoras = Empresa.objects.filter(
            tipo=Empresa.Tipo.TRANSPORTADORA, activa=True
        )
        if self.transportadoras.count() > 1:
            self.fields["empresa_prestadora"] = forms.ModelChoiceField(
                queryset=self.transportadoras, label="Empresa de transporte"
            )

        # El administrador pide a nombre de un cliente.
        if es_administrador(usuario):
            campo = forms.ModelChoiceField(
                queryset=User.objects.filter(
                    is_active=True, perfil__rol=PerfilUsuario.Rol.CLIENTE
                )
                .select_related("perfil__empresa")
                .order_by("first_name", "username"),
                label="Solicitado por",
            )
            campo.label_from_instance = lambda u: (
                f"{u.get_full_name() or u.username} · {u.perfil.empresa or 'sin empresa'}"
            )
            self.fields["solicitante"] = campo

        self.order_fields(["solicitante", "empresa_prestadora"])

    def clean_fecha_hora(self):
        fecha = self.cleaned_data["fecha_hora"]
        if fecha < timezone.now():
            raise forms.ValidationError("La fecha y hora deben ser futuras.")
        return fecha

    def clean(self):
        datos = super().clean()

        solicitante = datos.get("solicitante") or self.usuario
        perfil = getattr(solicitante, "perfil", None)
        if perfil is None or perfil.empresa is None:
            raise forms.ValidationError(
                "Este usuario no tiene empresa asignada. "
                "Pide a un administrador que la configure."
            )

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

        solicitante = self.cleaned_data.get("solicitante") or self.usuario
        solicitud.solicitante = solicitante
        solicitud.empresa_solicitante = solicitante.perfil.empresa

        prestadora = self.cleaned_data.get("empresa_prestadora")
        if prestadora is None and self.transportadoras.count() == 1:
            prestadora = self.transportadoras.first()
        solicitud.empresa_prestadora = prestadora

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
