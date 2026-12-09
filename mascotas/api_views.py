from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework.generics import (
    ListCreateAPIView,
    RetrieveUpdateDestroyAPIView,
)
from rest_framework.permissions import IsAuthenticated

from .models import Mascota
from .serializers import MascotaSerializer


EJEMPLO_MASCOTA_REQUEST = OpenApiExample(
    'Ejemplo creación/actualización de mascota',
    value={
        'nombre': 'Luna',
        'especie': 'Perro',
        'raza': 'Labrador',
        'edad': 4,
        'peso': '18.50',
        'telefono': '+56912345678',
        'observaciones': 'Vacunada y en buen estado.',
    },
    request_only=True,
)

EJEMPLO_ERROR_VALIDACION = OpenApiExample(
    'Error de validación (400)',
    value={
        'edad': ['La edad debe estar entre 1 y 20 años.'],
        'telefono': ['El teléfono debe tener al menos 7 dígitos.'],
    },
    response_only=True,
    status_codes=['400'],
)

EJEMPLO_NO_AUTORIZADO = OpenApiExample(
    'No autenticado (401)',
    value={'detail': 'Las credenciales de autenticación no se proveyeron.'},
    response_only=True,
    status_codes=['401'],
)

EJEMPLO_NO_ENCONTRADO = OpenApiExample(
    'Mascota no encontrada (404)',
    value={'detail': 'No Mascota matches the given query.'},
    response_only=True,
    status_codes=['404'],
)


@require_GET
@ensure_csrf_cookie
def csrf_cookie(request):
    return JsonResponse({'detail': 'Cookie CSRF lista.'})


@extend_schema_view(
    get=extend_schema(
        tags=['Mascotas'],
        summary='Listar todas las mascotas',
        description='Devuelve el listado completo de mascotas registradas en MySQL. Requiere Access Token JWT.',
        responses={
            200: MascotaSerializer(many=True),
            401: OpenApiResponse(
                response=OpenApiTypes.OBJECT,
                description='Token JWT ausente, inválido o sesión revocada.',
                examples=[EJEMPLO_NO_AUTORIZADO],
            ),
        },
    ),
    post=extend_schema(
        tags=['Mascotas'],
        summary='Registrar una nueva mascota',
        description='Crea una mascota asociada a la cuenta autenticada y valida formato de texto, edad, peso y teléfono.',
        request=MascotaSerializer,
        examples=[EJEMPLO_MASCOTA_REQUEST],
        responses={
            201: MascotaSerializer,
            400: OpenApiResponse(
                response=OpenApiTypes.OBJECT,
                description='Datos inválidos en uno o más campos.',
                examples=[EJEMPLO_ERROR_VALIDACION],
            ),
            401: OpenApiResponse(
                response=OpenApiTypes.OBJECT,
                description='Token JWT ausente, inválido o sesión revocada.',
                examples=[EJEMPLO_NO_AUTORIZADO],
            ),
        },
    ),
)
class MascotaListCreateAPIView(ListCreateAPIView):
    serializer_class = MascotaSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Mascota.objects.filter(propietario=self.request.user)

    def perform_create(self, serializer):
        serializer.save(propietario=self.request.user)


@extend_schema_view(
    get=extend_schema(
        tags=['Mascotas'],
        summary='Consultar una mascota por ID',
        description='Obtiene el detalle completo de una mascota específica mediante su identificador numérico.',
        parameters=[
            OpenApiParameter(
                name='pk',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.PATH,
                description='ID único de la mascota en la base de datos.',
            )
        ],
        responses={
            200: MascotaSerializer,
            401: OpenApiResponse(
                response=OpenApiTypes.OBJECT,
                description='Token JWT ausente, inválido o sesión revocada.',
                examples=[EJEMPLO_NO_AUTORIZADO],
            ),
            404: OpenApiResponse(
                response=OpenApiTypes.OBJECT,
                description='No existe una mascota con el ID indicado.',
                examples=[EJEMPLO_NO_ENCONTRADO],
            ),
        },
    ),
    put=extend_schema(
        tags=['Mascotas'],
        summary='Actualizar una mascota existente',
        description='Reemplaza los datos de una mascota existente previa validación completa de campos.',
        parameters=[
            OpenApiParameter(
                name='pk',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.PATH,
                description='ID único de la mascota a actualizar.',
            )
        ],
        request=MascotaSerializer,
        examples=[EJEMPLO_MASCOTA_REQUEST],
        responses={
            200: MascotaSerializer,
            400: OpenApiResponse(
                response=OpenApiTypes.OBJECT,
                description='Error de validación en los datos enviados.',
                examples=[EJEMPLO_ERROR_VALIDACION],
            ),
            401: OpenApiResponse(
                response=OpenApiTypes.OBJECT,
                description='Token JWT ausente, inválido o sesión revocada.',
                examples=[EJEMPLO_NO_AUTORIZADO],
            ),
            404: OpenApiResponse(
                response=OpenApiTypes.OBJECT,
                description='No existe una mascota con el ID indicado.',
                examples=[EJEMPLO_NO_ENCONTRADO],
            ),
        },
    ),
    delete=extend_schema(
        tags=['Mascotas'],
        summary='Eliminar una mascota',
        description='Elimina permanentemente el registro de la mascota en MySQL.',
        parameters=[
            OpenApiParameter(
                name='pk',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.PATH,
                description='ID único de la mascota a eliminar.',
            )
        ],
        responses={
            204: OpenApiResponse(description='Mascota eliminada correctamente (sin contenido).'),
            401: OpenApiResponse(
                response=OpenApiTypes.OBJECT,
                description='Token JWT ausente, inválido o sesión revocada.',
                examples=[EJEMPLO_NO_AUTORIZADO],
            ),
            404: OpenApiResponse(
                response=OpenApiTypes.OBJECT,
                description='No existe una mascota con el ID indicado.',
                examples=[EJEMPLO_NO_ENCONTRADO],
            ),
        },
    ),
)
class MascotaDetailAPIView(RetrieveUpdateDestroyAPIView):
    serializer_class = MascotaSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'put', 'delete', 'head', 'options']

    def get_queryset(self):
        return Mascota.objects.filter(propietario=self.request.user)