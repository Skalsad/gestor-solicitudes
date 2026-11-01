from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path(
    "administracion/tq/",
    views.administracion_tq,
    name="administracion_tq",),
    path(
    "administracion/tq/<int:pk>/prioridad/",
    views.cambiar_prioridad,
    name="cambiar_prioridad",),
    path(
    "informes/",
    views.centro_informes,
    name="centro_informes",),
    path(
    "informes/pdf/",
    views.descargar_informe_pdf,
    name="descargar_informe_pdf",),
    path(
    "informes/excel/",
    views.descargar_informe_excel,
    name="descargar_informe_excel",),
    path("", views.inicio, name="inicio"),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # cliente
    path("solicitudes/nueva/", views.nueva_solicitud, name="nueva_solicitud"),
    path("solicitudes/", views.mis_solicitudes, name="mis_solicitudes"),
    path("solicitudes/<int:pk>/cancelar/", views.cancelar, name="cancelar"),
    # administrador
    path("administracion/", views.administracion, name="administracion"),
    path("administracion/<int:pk>/asignar/", views.asignar, name="asignar"),
    # conductor
    path("conductor/", views.conductor_panel, name="conductor_panel"),
    path("conductor/disponibilidad/", views.conductor_disponibilidad, name="conductor_disponibilidad"),
    path("conductor/<int:pk>/<str:accion>/", views.conductor_accion, name="conductor_accion"),
    path(
    "notificaciones/<int:pk>/leida/",
    views.marcar_notificacion_leida,
    name="marcar_notificacion_leida",),
]
