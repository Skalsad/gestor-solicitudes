from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from solicitudes.models import Conductor, Empresa, PerfilUsuario

Rol = PerfilUsuario.Rol


class Command(BaseCommand):
    help = "Crea el perfil (rol y empresa) de los usuarios que todavía no lo tienen."

    def handle(self, *args, **options):
        User = get_user_model()

        # Aloha presta el servicio; las demás empresas quedan como contratantes.
        n = Empresa.objects.filter(nombre__icontains="aloha").update(
            tipo=Empresa.Tipo.TRANSPORTADORA
        )
        if n:
            self.stdout.write(f"Empresas marcadas como transportadora: {n}")

        creados = 0
        for usuario in User.objects.all():
            if PerfilUsuario.objects.filter(usuario=usuario).exists():
                continue

            grupos = set(usuario.groups.values_list("name", flat=True))
            conductor = (
                Conductor.objects.filter(usuario=usuario).select_related("vehiculo").first()
            )

            empresa = None
            if conductor or "Conductor" in grupos:
                rol = Rol.CONDUCTOR
                if conductor and conductor.vehiculo:
                    empresa = conductor.vehiculo.empresa_operadora
            elif usuario.is_superuser or "Despachador" in grupos:
                rol = Rol.ADMINISTRADOR
            else:
                rol = Rol.CLIENTE

            PerfilUsuario.objects.create(usuario=usuario, rol=rol, empresa=empresa)
            creados += 1
            self.stdout.write(f"  {usuario.username}: {rol}")

        self.stdout.write(self.style.SUCCESS(f"Perfiles creados: {creados}"))
        self.stdout.write(
            "Ahora asigna la empresa de cada usuario en /admin (Usuarios > Perfil)."
        )
