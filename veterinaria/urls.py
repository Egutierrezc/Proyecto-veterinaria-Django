from django.contrib import admin
from django.urls import include, path

from mascotas import views as mascotas_views
from mascotas.jwt_sessions import (
    SessionLogoutView,
    SessionTokenObtainPairView,
    SessionTokenRefreshView,
    SessionTokenVerifyView,
)
from mascotas.api_views import csrf_cookie

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/token/', SessionTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', SessionTokenRefreshView.as_view(), name='token_refresh'),
    path('api/token/verify/', SessionTokenVerifyView.as_view(), name='token_verify'),
    path('api/logout/', SessionLogoutView.as_view(), name='api_logout'),
    path('api/csrf/', csrf_cookie, name='api_csrf'),
    path('api/mascotas/', include('mascotas.api_urls')),
    path('login/', mascotas_views.login_view, name='login'),
    path('logout/', mascotas_views.logout_view, name='logout'),
    path('', include('mascotas.urls')),
]
