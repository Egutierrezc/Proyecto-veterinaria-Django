from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET
from rest_framework.generics import (
    ListCreateAPIView,
    RetrieveUpdateDestroyAPIView,
)
from rest_framework.permissions import IsAuthenticated

from .models import Mascota
from .serializers import MascotaSerializer


@require_GET
@ensure_csrf_cookie
def csrf_cookie(request):
    return JsonResponse({'detail': 'Cookie CSRF lista.'})


class MascotaListCreateAPIView(ListCreateAPIView):
    queryset = Mascota.objects.all()
    serializer_class = MascotaSerializer
    permission_classes = [IsAuthenticated]


class MascotaDetailAPIView(RetrieveUpdateDestroyAPIView):
    queryset = Mascota.objects.all()
    serializer_class = MascotaSerializer
    permission_classes = [IsAuthenticated]
