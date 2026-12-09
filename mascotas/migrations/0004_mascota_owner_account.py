from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def require_empty_mascotas(apps, schema_editor):
    Mascota = apps.get_model('mascotas', 'Mascota')
    if Mascota.objects.using(schema_editor.connection.alias).exists():
        raise RuntimeError(
            'Hay mascotas registradas. Esta migración no borrará sus datos. '
            'Respalda y migra los dueños a cuentas, o elimina solo los registros '
            'confirmados como datos de prueba antes de continuar.'
        )


class Migration(migrations.Migration):

    dependencies = [
        ('mascotas', '0003_usersession'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(require_empty_mascotas, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='mascota',
            name='correo',
        ),
        migrations.RemoveField(
            model_name='mascota',
            name='propietario',
        ),
        migrations.AddField(
            model_name='mascota',
            name='propietario',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='mascotas',
                to=settings.AUTH_USER_MODEL,
                verbose_name='Dueño',
            ),
        ),
    ]
