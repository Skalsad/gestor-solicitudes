from django.conf import settings
from django.db import models

class TipoVehiculo(models.TextChoices):
    AUTOMOVIL = 'automovil' , "Automóvil"
    CAMIONETA = 'camioneta' , "Camioneta"
    VAN = 'van' , "Van"
    BUS = 'bus' , "Bus"

class Empresa(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    codigo = models.CharField(max_length=20, unique=True)
    activa = models.BooleanField(default=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "Empresa"
        verbose_name_plural = "Empresas"

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"

class PuntoTarifa(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "Punto de tarifa"
        verbose_name_plural = "Puntos de tarifa"

    def __str__(self):
        return self.nombre


class Tarifa(models.Model):
    origen = models.ForeignKey(
        PuntoTarifa,
        on_delete=models.PROTECT,
        related_name="tarifas_origen",
    )
    destino = models.ForeignKey(
        PuntoTarifa,
        on_delete=models.PROTECT,
        related_name="tarifas_destino",
    )
    valor = models.DecimalField(max_digits=12, decimal_places=2)
    activa = models.BooleanField(default=True)
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["origen", "destino"],
                name="tarifa_origen_destino_unica",
            ),
        ]
        verbose_name = "Tarifa"
        verbose_name_plural = "Tarifas"

    def __str__(self):
        return f"{self.origen} → {self.destino}: ${self.valor}"


class CentroCostos(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    codigo = models.CharField(max_length=20, blank=True)
    presupuesto_mensual = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Centro de Costos"
        verbose_name_plural = "Centros de Costos"


    def __str__(self):
        return self.nombre

class Vehiculo(models.Model):
    placa = models.CharField(max_length=10, unique=True)
    empresa_operadora = models.ForeignKey(
    Empresa,
    on_delete=models.PROTECT,
    null=True,
    blank=True,
    related_name="vehiculos",
)
    tipo = models.CharField(max_length=20, choices=TipoVehiculo.choices)
    capacidad = models.PositiveIntegerField(default=4)
    aire_acondicionado = models.BooleanField(default=False)
    es_emergencia = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)
    

    def __str__(self):
        return f"{self.placa} ({self.get_tipo_display()})"

class Conductor(models.Model):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="Conductor")
    
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.SET_NULL, null=True, blank=True)

    telefono = models.CharField(max_length=20, blank=True)

    disponible = models.BooleanField(default=False) # Online u Offline

    class Meta:
        verbose_name = "Conductor"
        verbose_name_plural = "Conductores"

    def __str__(self):
        return self.usuario.get_full_name() or self.usuario.username

class Solicitud(models.Model):
    tarifa = models.ForeignKey(
        Tarifa,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="solicitudes",
    )

    valor_tarifa_aplicada = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )

    minutos_espera = models.PositiveIntegerField(default=0)
    recargo_espera = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    recargo_adicional = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    costo_total = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', "Pendiente"
        APROBADA = 'aprobada', "Aprobada"
        ASIGNADA = 'asignada', "Asignada"
        ACEPTADA = 'aceptada', "Aceptada"
        EN_CAMINO = 'en_camino', "En Camino"
        EN_CURSO = 'en_curso', "En Curso"
        COMPLETADA = 'completada', "Completada"
        CANCELADA = 'cancelada', "Cancelada"

    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete = models.PROTECT, related_name="solicitudes")

    empresa_solicitante = models.ForeignKey(
        Empresa,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="solicitudes_realizadas",
    )

    empresa_prestadora = models.ForeignKey(
        Empresa,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="solicitudes_prestadas",
    )

    centro_costos = models.ForeignKey(CentroCostos, on_delete=models.PROTECT, related_name="solicitudes")

    origen = models.CharField(max_length=200)
    destino = models.CharField(max_length=200)
    fecha_hora = models.DateTimeField()
    num_pasajeros = models.PositiveIntegerField(default=1)
    tipo_vehiculo = models.CharField(max_length=20, choices=TipoVehiculo.choices)
    requiere_aire = models.BooleanField(default=False)
    es_emergencia = models.BooleanField(default=False)
    motivo = models.CharField(max_length=500, blank=True)
    observaciones = models.CharField(max_length=500, blank=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PENDIENTE)

    conductor = models.ForeignKey(Conductor, on_delete=models.SET_NULL, null=True, blank=True, related_name="servicios",)

    minutos_llegada = models.PositiveBigIntegerField(null=True, blank=True)

    creada = models.DateTimeField(auto_now_add=True)

    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-fecha_hora"]
        verbose_name = "Solicitud"
        verbose_name_plural = "Solicitudes"

    def __str__(self):
        return f"#{self.pk} {self.origen} -> {self.destino}"