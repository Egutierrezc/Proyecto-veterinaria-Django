from uuid import UUID

from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import UserSession


def active_jwt_session(session_id, user_id):
    try:
        session_uuid = UUID(str(session_id))
    except (TypeError, ValueError, AttributeError):
        return None

    return UserSession.objects.filter(
        jwt_session_id=session_uuid,
        user_id=user_id,
        is_revoked=False,
        expires_at__gt=timezone.now(),
    ).first()


class ActiveSessionJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        session = active_jwt_session(
            validated_token.get('sid'),
            user.pk,
        )
        if session is None:
            raise AuthenticationFailed(
                'La sesión JWT ha expirado o fue revocada.',
                code='session_inactive',
            )
        return user
