from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.http import JsonResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .decorators import session_required
from .forms import MascotaForm, RegistroForm
from .models import Mascota, UserSession


def _start_web_session(request, user):
    login(request, user)
    request.session.set_expiry(settings.SESSION_COOKIE_AGE)
    request.session.save()
    session_key = request.session.session_key
    if session_key is None:
        raise RuntimeError('No se pudo persistir la sesión del usuario.')

    UserSession.objects.update_or_create(
        django_session_key=session_key,
        defaults={
            'user': user,
            'expires_at': request.session.get_expiry_date(),
            'is_revoked': False,
            'revoked_at': None,
        },
    )


@require_GET
def home(request):
    return render(request, 'mascotas/home.html')


@require_http_methods(['GET', 'POST'])
def register_view(request):
    if request.user.is_authenticated:
        return redirect('home')

    if request.method == 'POST':
        form = RegistroForm(request.POST)
        if form.is_valid():
            user = form.save()
            _start_web_session(request, user)
            return redirect('home')
    else:
        form = RegistroForm()

    return render(request, 'mascotas/register.html', {'form': form})


@require_http_methods(['GET', 'POST'])
def login_view(request):
    if request.user.is_authenticated:
        return redirect('home')

    next_url = request.POST.get('next') or request.GET.get('next', '')
    if not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = reverse('home')

    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            _start_web_session(request, user)
            return redirect(next_url)
    else:
        form = AuthenticationForm(request)

    form.fields['username'].widget.attrs.update({'class': 'form-control', 'autofocus': True})
    form.fields['password'].widget.attrs.update({'class': 'form-control'})
    return render(request, 'registration/login.html', {'form': form, 'next': next_url})


@require_POST
def logout_view(request):
    session_key = request.session.session_key
    if session_key:
        UserSession.objects.filter(
            django_session_key=session_key,
            is_revoked=False,
        ).update(
            is_revoked=True,
            revoked_at=timezone.now(),
        )
    logout(request)
    return redirect('home')


@require_GET
@session_required
def mascota_list(request):
    mascotas = Mascota.objects.filter(propietario=request.user)
    return render(request, 'mascotas/mascota_list.html', {'mascotas': mascotas})


@require_http_methods(['GET', 'POST'])
@session_required
def mascota_create(request):
    if request.method == 'POST':
        form = MascotaForm(request.POST)
        if form.is_valid():
            mascota = form.save(commit=False)
            mascota.propietario = request.user
            mascota.save()
            return redirect('mascota_list')
    else:
        form = MascotaForm()

    return render(request, 'mascotas/mascota_form.html', {'form': form, 'titulo': 'Registrar mascota'})


@require_http_methods(['GET', 'POST', 'PUT'])
@session_required
def mascota_update(request, pk):
    mascota = get_object_or_404(Mascota, pk=pk, propietario=request.user)

    if request.method in ('POST', 'PUT'):
        form_data = (
            QueryDict(request.body, encoding=request.encoding)
            if request.method == 'PUT'
            else request.POST
        )
        form = MascotaForm(form_data, instance=mascota)
        if form.is_valid():
            form.save()
            if request.method == 'PUT':
                return JsonResponse({'redirect_url': reverse('mascota_list')})
            return redirect('mascota_list')
        if request.method == 'PUT':
            return JsonResponse(
                {
                    'errors': {
                        field: [str(error) for error in errors]
                        for field, errors in form.errors.items()
                    }
                },
                status=400,
            )
    else:
        form = MascotaForm(instance=mascota)

    return render(request, 'mascotas/mascota_form.html', {'form': form, 'titulo': 'Editar mascota', 'mascota': mascota})


@require_http_methods(['GET', 'POST', 'DELETE'])
@session_required
def mascota_delete(request, pk):
    mascota = get_object_or_404(Mascota, pk=pk, propietario=request.user)

    if request.method in ('POST', 'DELETE'):
        mascota.delete()
        if request.method == 'DELETE':
            return JsonResponse({'redirect_url': reverse('mascota_list')})
        return redirect('mascota_list')

    return render(request, 'mascotas/mascota_confirm_delete.html', {'mascota': mascota})