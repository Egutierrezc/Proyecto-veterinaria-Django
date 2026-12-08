from django.urls import path

from .api_views import MascotaDetailAPIView, MascotaListCreateAPIView

urlpatterns = [
    path('', MascotaListCreateAPIView.as_view(), name='api_mascota_list'),
    path('<int:pk>/', MascotaDetailAPIView.as_view(), name='api_mascota_detail'),
]
