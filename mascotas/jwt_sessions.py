from datetime import datetime, timezone as datetime_timezone
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.authentication import CSRFCheck
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.response import Response
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import (
    TokenObtainPairSerializer,
    TokenRefreshSerializer,
    TokenVerifySerializer,
)
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken, UntypedToken
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)

from .jwt_authentication import active_jwt_session
from .models import UserSession


def _set_refresh_cookie(response, refresh_token):
    response.set_cookie(
        settings.JWT_REFRESH_COOKIE_NAME,
        refresh_token,
        max_age=int(api_settings.REFRESH_TOKEN_LIFETIME.total_seconds()),
        path=settings.JWT_REFRESH_COOKIE_PATH,
        secure=settings.JWT_REFRESH_COOKIE_SECURE,
        httponly=settings.JWT_REFRESH_COOKIE_HTTPONLY,
        samesite=settings.JWT_REFRESH_COOKIE_SAMESITE,
    )
    response['Cache-Control'] = 'no-store'
    response['Pragma'] = 'no-cache'


def _delete_refresh_cookie(response):
    response.delete_cookie(
        settings.JWT_REFRESH_COOKIE_NAME,
        path=settings.JWT_REFRESH_COOKIE_PATH,
        samesite=settings.JWT_REFRESH_COOKIE_SAMESITE,
    )
    response['Cache-Control'] = 'no-store'
    response['Pragma'] = 'no-cache'


class CookieCSRFMixin:
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        csrf_check = CSRFCheck(lambda request: None)
        django_request = request._request
        csrf_check.process_request(django_request)
        reason = csrf_check.process_view(
            django_request,
            lambda req: None,
            (),
            {},
        )
        if reason:
            raise PermissionDenied(f'CSRF falló: {reason}')


class SessionTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        refresh = super().get_token(user)
        session_id = uuid4()
        refresh['sid'] = str(session_id)
        outstanding_token = OutstandingToken.objects.get(jti=refresh['jti'])
        outstanding_token.token = str(refresh)
        outstanding_token.save(update_fields=['token'])
        expires_at = datetime.fromtimestamp(
            refresh['exp'],
            tz=datetime_timezone.utc,
        )
        UserSession.objects.create(
            user=user,
            jwt_session_id=session_id,
            expires_at=expires_at,
        )
        return refresh


class SessionTokenRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        refresh = self.token_class(attrs['refresh'])
        if active_jwt_session(
            refresh.get('sid'),
            refresh.get(api_settings.USER_ID_CLAIM),
        ) is None:
            raise InvalidToken('La sesión JWT ha expirado o fue revocada.')
        return super().validate(attrs)


class SessionTokenVerifySerializer(TokenVerifySerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        token = UntypedToken(attrs['token'])
        if active_jwt_session(
            token.get('sid'),
            token.get(api_settings.USER_ID_CLAIM),
        ) is None:
            raise InvalidToken('La sesión JWT ha expirado o fue revocada.')
        return data


class SessionTokenObtainPairView(CookieCSRFMixin, TokenObtainPairView):
    serializer_class = SessionTokenObtainPairSerializer

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK:
            refresh = response.data.pop('refresh')
            _set_refresh_cookie(response, refresh)
        return response


class SessionTokenRefreshView(CookieCSRFMixin, TokenRefreshView):
    serializer_class = SessionTokenRefreshSerializer

    def get_serializer(self, *args, **kwargs):
        if 'data' in kwargs:
            refresh = self.request.COOKIES.get(settings.JWT_REFRESH_COOKIE_NAME)
            if not refresh:
                raise InvalidToken('No se encontró el Refresh Token en la cookie.')
            kwargs['data'] = {'refresh': refresh}
        return super().get_serializer(*args, **kwargs)

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK:
            refresh = response.data.pop('refresh', None)
            if refresh:
                _set_refresh_cookie(response, refresh)
        else:
            response['Cache-Control'] = 'no-store'
            response['Pragma'] = 'no-cache'
        return response

class SessionTokenVerifyView(TokenVerifyView):
    serializer_class = SessionTokenVerifySerializer


class SessionLogoutResponseSerializer(serializers.Serializer):
    detail = serializers.CharField()


class SessionLogoutView(CookieCSRFMixin, APIView):
    @extend_schema(
        request=None,
        responses={
            200: SessionLogoutResponseSerializer,
            401: OpenApiResponse(description='Autenticación inválida o sesión inactiva.'),
            403: OpenApiResponse(description='Token CSRF ausente o inválido.'),
        },
    )
    def post(self, request):
        refresh_value = request.COOKIES.get(settings.JWT_REFRESH_COOKIE_NAME)
        if not refresh_value:
            raise AuthenticationFailed('No se encontró el Refresh Token en la cookie.')

        try:
            refresh = RefreshToken(refresh_value)
        except TokenError as exc:
            raise InvalidToken(str(exc)) from exc

        if (
            str(refresh.get('sid')) != str(request.auth.get('sid'))
            or str(refresh.get(api_settings.USER_ID_CLAIM)) != str(request.user.pk)
        ):
            raise AuthenticationFailed(
                'El Refresh Token no corresponde a esta sesión.',
                code='token_session_mismatch',
            )

        session = active_jwt_session(
            request.auth.get('sid'),
            request.user.pk,
        )
        if session is None:
            raise AuthenticationFailed(
                'La sesión JWT ha expirado o fue revocada.',
                code='session_inactive',
            )

        with transaction.atomic():
            refresh.blacklist()
            session.is_revoked = True
            session.revoked_at = timezone.now()
            session.save(update_fields=['is_revoked', 'revoked_at'])
        response = Response(
            {'detail': 'Sesión cerrada correctamente.'},
            status=status.HTTP_200_OK,
        )
        _delete_refresh_cookie(response)
        return response
