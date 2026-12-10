from django.forms.models import model_to_dict
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from .forms import MascotaForm
from .models import Mascota


class MascotaSerializer(serializers.ModelSerializer):
    propietario = serializers.SerializerMethodField()
    correo = serializers.EmailField(source='propietario.email', read_only=True)

    class Meta:
        model = Mascota
        fields = [
            'id',
            'nombre',
            'especie',
            'raza',
            'edad',
            'peso',
            'propietario',
            'telefono',
            'correo',
            'observaciones',
            'fecha_creacion',
        ]
        read_only_fields = ['id', 'fecha_creacion']

    @extend_schema_field(serializers.CharField)
    def get_propietario(self, obj):
        return obj.propietario.get_full_name() or obj.propietario.get_username()

    def validate(self, attrs):
        data = model_to_dict(self.instance, exclude=['fecha_creacion']) if self.instance else {}
        data.update(attrs)

        form = MascotaForm(data=data, instance=self.instance)
        if not form.is_valid():
            raise serializers.ValidationError(form.errors)

        return form.cleaned_data
