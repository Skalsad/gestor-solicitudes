from django.conf import settings
from django.db import models

class TipoVehiculo(models.TextChoices):
    AUTOMOVIL = 'automovil' , "Automóvil"
    CAMIONETA = 'camioneta' , "Camioneta"
    VAN = 'van' , "Van"
    BUS = 'bus' , "Bus"

class Empresa(models.Model):
    class Tipo(models.TextChoices):
        CONTRATANTE = "contratante", "Contratante (solicita servicios)"
        TRANSPORTADORA = "transportadora", "Transportadora (presta servicios)"

    nombre = models.CharField(max_length=100, unique=True)
    codigo = models.CharField(max_length=20, unique=True)
    tipo = models.CharField(max_length=20, choices=Tipo.choices, default=Tipo.CONTRATANTE)
    activa = models.BooleanField(default=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "Empresa"
        verbose_name_plural = "Empresas"

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"


class PerfilUsuario(models.Model):
    class Rol(models.TextChoices):
        CLIENTE = "cliente", "Cliente"
        CONDUCTOR = "conductor", "Conductor"
        ADMINISTRADOR = "administrador", "Administrador"

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil"
    )
    rol = models.CharField(max_length=20, choices=Rol.choices, default=Rol.CLIENTE)
    empresa = models.ForeignKey(
        Empresa, on_delete=models.PROTECT, null=True, blank=True, related_name="perfiles"
    )

    class Meta:
        verbose_name = "Perfil de usuario"
        verbose_name_plural = "Perfiles de usuario"

    def __str__(self):
        return f"{self.usuario} ({self.get_rol_display()})"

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

class ReglasTarifa(models.Model):
    """Reglas de cobro (una sola fila). Valores iniciales tomados del Excel de tarifas 2026."""
    minutos_espera_gratis = models.PositiveIntegerField(default=15)
    valor_minuto_espera = models.DecimalField(max_digits=10, decimal_places=2, default=623)
    adicional_zonas_distintas = models.DecimalField(max_digits=10, decimal_places=2, default=20898)
    adicional_cambio_municipio = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Pendiente de confirmar con el cliente.",
    )
    adicional_santander = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Pendiente de confirmar con el cliente.",
    )

    class Meta:
        verbose_name = "Reglas de tarifa"
        verbose_name_plural = "Reglas de tarifa"

    def __str__(self):
        return "Reglas de tarifa"

    @classmethod
    def obtener(cls):
        reglas, _ = cls.objects.get_or_create(pk=1)
        return reglas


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

    
class OfertaConductor(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        ACEPTADA = "aceptada", "Aceptada"
        RECHAZADA = "rechazada", "Rechazada"
        VENCIDA = "vencida", "Vencida"
        CANCELADA = "cancelada", "Cancelada"

    solicitud = models.ForeignKey(
        "Solicitud",
        on_delete=models.CASCADE,
        related_name="ofertas",
    )
    conductor = models.ForeignKey(
        Conductor,
        on_delete=models.PROTECT,
        related_name="ofertas_recibidas",
    )
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    creada = models.DateTimeField(auto_now_add=True)
    vence_en = models.DateTimeField()
    respondida_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creada"]
        constraints = [
            models.UniqueConstraint(
                fields=["solicitud", "conductor"],
                name="oferta_unica_por_solicitud_conductor",
            ),
        ]
        indexes = [
            models.Index(
                fields=["estado", "vence_en"],
                name="oferta_estado_vencimiento_idx",
            ),
        ]
        verbose_name = "Oferta a conductor"
        verbose_name_plural = "Ofertas a conductores"

    def __str__(self):
        return (
            f"Oferta de solicitud #{self.solicitud_id} "
            f"para {self.conductor}"
        )


class Solicitud(models.Model):
    punto_origen = models.ForeignKey(
        PuntoTarifa, on_delete=models.PROTECT, null=True, blank=True,
        related_name="solicitudes_origen",
    )
    punto_destino = models.ForeignKey(
        PuntoTarifa, on_delete=models.PROTECT, null=True, blank=True,
        related_name="solicitudes_destino",
    )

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

    class Prioridad(models.TextChoices):
        NORMAL = "normal", "Normal"
        ALTA = "alta", "Alta"
        ALTISIMA = "altisima", "Altísima"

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
    prioridad = models.CharField(
            max_length=10,
            choices=Prioridad.choices,
            default=Prioridad.NORMAL,
            verbose_name="Prioridad",
        )
    motivo = models.CharField(max_length=500, blank=True)
    observaciones = models.CharField(max_length=500, blank=True)
    novedades_conductor = models.TextField(
    blank=True,
    verbose_name="Novedades reportadas por el conductor",
    help_text="Novedades del recorrido. Dejar vacío si no hubo novedades.",
    )
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PENDIENTE)

    conductor = models.ForeignKey(Conductor, on_delete=models.SET_NULL, null=True, blank=True, related_name="servicios",)

    minutos_llegada = models.PositiveBigIntegerField(null=True, blank=True)

    # Registro cronológico del servicio
    asignada_en = models.DateTimeField(null=True, blank=True)
    aceptada_en = models.DateTimeField(null=True, blank=True)
    en_camino_en = models.DateTimeField(null=True, blank=True)
    llegada_en = models.DateTimeField(null=True, blank=True)
    iniciada_en = models.DateTimeField(null=True, blank=True)
    finalizada_en = models.DateTimeField(null=True, blank=True)

    creada = models.DateTimeField(auto_now_add=True)

    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-fecha_hora"]
        verbose_name = "Solicitud"
        verbose_name_plural = "Solicitudes"

    def __str__(self):
        return f"#{self.pk} {self.origen} -> {self.destino}"

class NotificacionSupervisor(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notificaciones_transporte",
    )
    solicitud = models.ForeignKey(
        "Solicitud",
        on_delete=models.CASCADE,
        related_name="notificaciones_supervisor",
    )
    mensaje = models.CharField(max_length=255)
    creada = models.DateTimeField(auto_now_add=True)
    leida = models.BooleanField(default=False)

    class Meta:
        ordering = ["-creada"]
        constraints = [
            models.UniqueConstraint(
                fields=["usuario", "solicitud"],
                name="notificacion_unica_supervisor_solicitud",
            ),
        ]
        verbose_name = "Notificación a supervisor"
        verbose_name_plural = "Notificaciones a supervisores"

    def __str__(self):
        return f"Solicitud #{self.solicitud_id}: {self.usuario}"

class HistorialPrioridad(models.Model):
    solicitud = models.ForeignKey(
        Solicitud,
        on_delete=models.CASCADE,
        related_name="historial_prioridades",
    )

    prioridad_anterior = models.CharField(
        max_length=10,
        choices=Solicitud.Prioridad.choices,
    )

    prioridad_nueva = models.CharField(
        max_length=10,
        choices=Solicitud.Prioridad.choices,
    )

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cambios_prioridad_realizados",
    )

    motivo = models.CharField(max_length=500)

    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "Historial de prioridad"
        verbose_name_plural = "Historial de prioridades"

    def __str__(self):
        return (
            f"Solicitud #{self.solicitud_id}: "
            f"{self.prioridad_anterior} → {self.prioridad_nueva}"
        )