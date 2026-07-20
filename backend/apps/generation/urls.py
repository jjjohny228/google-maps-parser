from django.urls import path

from apps.generation import views

app_name = "generation"

urlpatterns = [
    path("site/<uuid:token>/", views.public_site, name="public_site"),
]
