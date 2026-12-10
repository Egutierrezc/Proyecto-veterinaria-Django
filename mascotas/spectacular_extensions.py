from drf_spectacular.extensions import OpenApiAuthenticationExtension


class ActiveSessionJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = 'mascotas.jwt_authentication.ActiveSessionJWTAuthentication'
    name = 'BearerAuth'

    def get_security_definition(self, auto_schema):
        return {
            'type': 'http',
            'scheme': 'bearer',
            'bearerFormat': 'JWT',
            'description': 'Introduce el Access Token JWT obtenido en /api/token/',
        }
