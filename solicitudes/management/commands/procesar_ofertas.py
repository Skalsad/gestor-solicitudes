
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from solicitudes.dispatch import crear_siguiente_oferta
from solicitudes.models import OfertaConductor, Solicitud


class Command(BaseCommand):
    help = "Vence ofertas de conductores y busca el siguiente candidato."

    def handle(self, *args, **options):
        ahora = timezone.now()
        procesadas = 0

        ids_vencidos = list(
            OfertaConductor.objects.filter(
                estado=OfertaConductor.Estado.PENDIENTE,
                vence_en__lte=ahora,
            )
            .order_by("vence_en")
            .values_list("id", flat=True)
        )

        for oferta_id in ids_vencidos:
            solicitud_id = None

            with transaction.atomic():
                oferta = (
                    OfertaConductor.objects.select_for_update()
                    .filter(
                        pk=oferta_id,
                        estado=OfertaConductor.Estado.PENDIENTE,
                        vence_en__lte=timezone.now(),
                    )
                    .first()
                )

                if oferta is None:
                    continue

                solicitud = (
                    Solicitud.objects.select_for_update()
                    .filter(pk=oferta.solicitud_id)
                    .first()
                )

                oferta.estado = OfertaConductor.Estado.VENCIDA
                oferta.respondida_en = timezone.now()
                oferta.save(update_fields=["estado", "respondida_en"])
                procesadas += 1

                if (
                    solicitud
                    and solicitud.estado == Solicitud.Estado.ASIGNADA
                    and solicitud.conductor_id == oferta.conductor_id
                ):
                    solicitud.conductor = None
                    solicitud.minutos_llegada = None
                    solicitud.estado = Solicitud.Estado.APROBADA
                    solicitud.save(
                        update_fields=[
                            "conductor",
                            "minutos_llegada",
                            "estado",
                            "actualizada",
                        ]
                    )
                    solicitud_id = solicitud.pk

            # Crear la siguiente oferta después de liberar los bloqueos.
            if solicitud_id is not None:
                crear_siguiente_oferta(solicitud_id)

        self.stdout.write(
            self.style.SUCCESS(
                f"Proceso terminado. Ofertas vencidas: {procesadas}."
            )
        )
