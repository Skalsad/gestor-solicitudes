from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("solicitudes/nueva/", views.nueva_solicitud, name="nueva_solicitud"),
    path("solicitudes/", views.mis_solicitudes, name="mis_solicitudes"),
    path("despacho/", views.panel_despacho, name="panel_despacho"),
    path("despacho/<int:pk>/asignar/", views.asignar, name="asignar"),
    path("conductor/", views.conductor_panel, name="conductor_panel"),
    path("conductor/disponibilidad/", views.conductor_disponibilidad, name="conductor_disponibilidad"),
    path("conductor/<int:pk>/<str:accion>/", views.conductor_accion, name="conductor_accion"),
]