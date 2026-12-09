from django.conf import settings
from django.db import models
from django.utils import timezone


class UserSession(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='managed_sessions',
    )
    django_session_key = models.CharField(max_length=40, null=True, blank=True, unique=True)
    jwt_session_id = models.UUIDField(null=True, blank=True, unique=True)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    is_revoked = models.BooleanField(default=False)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Sesión de {self.user} ({"revocada" if self.is_revoked else "activa"})'


class Mascota(models.Model):
    ESPECIES_CHOICES = [
        ('Perro', 'Perro'),
        ('Gato', 'Gato'),
        ('Conejo', 'Conejo'),
        ('Ave', 'Ave'),
        ('Otro', 'Otro'),
    ]

    nombre = models.CharField(max_length=20, verbose_name='Nombre')
    especie = models.CharField(max_length=20, choices=ESPECIES_CHOICES, verbose_name='Especie')
    raza = models.CharField(max_length=20, verbose_name='Raza')
    edad = models.PositiveIntegerField(verbose_name='Edad (años)')
    peso = models.DecimalField(max_digits=5, decimal_places=2, verbose_name='Peso (kg)')
    propietario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='mascotas',
        verbose_name='Dueño',
    )
    telefono = models.CharField(max_length=20, verbose_name='Teléfono')
    observaciones = models.TextField(blank=True, verbose_name='Observaciones')
    fecha_creacion = models.DateTimeField(default=timezone.now, verbose_name='Fecha de registro')

    class Meta:
        verbose_name = 'Mascota'
        verbose_name_plural = 'Mascotas'
        ordering = ['-fecha_creacion']

    def __str__(self):
        return f'{self.nombre} ({self.especie})'
