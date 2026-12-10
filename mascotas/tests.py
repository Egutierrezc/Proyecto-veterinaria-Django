from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken

from .forms import MascotaForm, RegistroForm
from .jwt_authentication import ActiveSessionJWTAuthentication
from .models import Mascota, UserSession


def valid_mascota_data():
    return {
        'nombre': 'Luna',
        'especie': 'Perro',
        'raza': 'Labrador',
        'edad': 4,
        'peso': 18.5,
        'telefono': '+56912345678',
        'observaciones': 'Vacunada y en buen estado.',
    }


class JwtAuthenticationTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_user(
            username='jwt-user',
            password='ClaveSegura123!',
        )
        self.client = APIClient(enforce_csrf_checks=True)
        csrf_response = self.client.get(reverse('api_csrf'))
        self.csrf_token = csrf_response.cookies[settings.CSRF_COOKIE_NAME].value

    def post_with_csrf(self, url, data=None):
        return self.client.post(
            url,
            data or {},
            format='json',
            HTTP_X_CSRFTOKEN=self.csrf_token,
        )

    def obtain_tokens(self):
        return self.post_with_csrf(
            reverse('token_obtain_pair'),
            {'username': 'jwt-user', 'password': 'ClaveSegura123!'},
        )

    def test_token_endpoint_returns_access_and_httponly_refresh_cookie(self):
        response = self.obtain_tokens()
        refresh_cookie = response.cookies[settings.JWT_REFRESH_COOKIE_NAME]

        self.assertEqual(response.status_code, 200)
        self.assertIn('access', response.data)
        self.assertNotIn('refresh', response.data)
        self.assertTrue(refresh_cookie['httponly'])
        self.assertEqual(bool(refresh_cookie['secure']), settings.JWT_REFRESH_COOKIE_SECURE)
        self.assertEqual(refresh_cookie['samesite'], 'Lax')
        self.assertEqual(refresh_cookie['path'], '/api/')
        self.assertEqual(refresh_cookie['max-age'], 60 * 60 * 24)
        session = UserSession.objects.get()
        self.assertEqual(session.user.username, 'jwt-user')
        self.assertEqual(str(session.jwt_session_id), AccessToken(response.data['access'])['sid'])
        self.assertGreater(session.expires_at, timezone.now())
        self.assertFalse(session.is_revoked)
        self.assertTrue(
            OutstandingToken.objects.filter(token=refresh_cookie.value).exists()
        )

    def test_token_endpoint_requires_csrf_token(self):
        response = self.client.post(
            reverse('token_obtain_pair'),
            {'username': 'jwt-user', 'password': 'ClaveSegura123!'},
            format='json',
        )

        self.assertEqual(response.status_code, 403)

    def test_token_endpoint_rejects_invalid_credentials(self):
        response = self.post_with_csrf(
            reverse('token_obtain_pair'),
            {'username': 'jwt-user', 'password': 'incorrecta'},
        )

        self.assertEqual(response.status_code, 401)

    def test_refresh_endpoint_returns_new_access_token(self):
        token_response = self.obtain_tokens()
        old_refresh = token_response.cookies[settings.JWT_REFRESH_COOKIE_NAME].value

        response = self.post_with_csrf(
            reverse('token_refresh'),
        )
        new_refresh = response.cookies[settings.JWT_REFRESH_COOKIE_NAME].value

        self.assertEqual(response.status_code, 200)
        self.assertIn('access', response.data)
        self.assertNotIn('refresh', response.data)
        self.assertNotEqual(old_refresh, new_refresh)
        self.assertTrue(
            BlacklistedToken.objects.filter(
                token__token=old_refresh,
            ).exists()
        )

        self.client.cookies[settings.JWT_REFRESH_COOKIE_NAME] = old_refresh
        reused_response = self.post_with_csrf(
            reverse('token_refresh'),
        )
        self.assertEqual(reused_response.status_code, 401)

    def test_refresh_endpoint_rejects_invalid_token(self):
        self.client.cookies[settings.JWT_REFRESH_COOKIE_NAME] = 'invalid-token'
        response = self.post_with_csrf(reverse('token_refresh'))

        self.assertEqual(response.status_code, 401)

    def test_refresh_endpoint_rejects_missing_cookie(self):
        response = self.post_with_csrf(reverse('token_refresh'))

        self.assertEqual(response.status_code, 401)

    def test_refresh_endpoint_requires_csrf_token(self):
        self.obtain_tokens()

        response = self.client.post(
            reverse('token_refresh'),
            {},
            format='json',
        )

        self.assertEqual(response.status_code, 403)

    def test_protected_endpoint_rejects_missing_access_token(self):
        response = self.client.post(reverse('api_logout'), format='json')

        self.assertEqual(response.status_code, 401)

    def test_protected_endpoint_rejects_invalid_access_token(self):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer invalid-token')

        response = self.client.post(reverse('api_logout'), format='json')

        self.assertEqual(response.status_code, 401)

    def test_protected_endpoint_rejects_expired_access_token(self):
        token_response = self.obtain_tokens()
        expired_token = AccessToken(token_response.data['access'])
        expired_token.set_exp(from_time=timezone.now() - timedelta(minutes=6))
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {expired_token}')

        response = self.client.post(reverse('api_logout'), format='json')

        self.assertEqual(response.status_code, 401)

    def test_access_token_authenticates_request(self):
        token_response = self.obtain_tokens()
        request = APIRequestFactory().get(
            '/api/mascotas/',
            HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}",
        )

        authenticated_user, _ = ActiveSessionJWTAuthentication().authenticate(request)

        self.assertEqual(authenticated_user.username, 'jwt-user')

    def test_revoked_session_rejects_access_token(self):
        token_response = self.obtain_tokens()
        UserSession.objects.update(
            is_revoked=True,
            revoked_at=timezone.now(),
        )
        request = APIRequestFactory().get(
            '/api/mascotas/',
            HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}",
        )

        with self.assertRaises(AuthenticationFailed):
            ActiveSessionJWTAuthentication().authenticate(request)

    def test_logout_revokes_only_the_current_jwt_session(self):
        first_tokens = self.obtain_tokens()
        first_refresh = first_tokens.cookies[settings.JWT_REFRESH_COOKIE_NAME].value
        first_session_id = AccessToken(first_tokens.data['access'])['sid']
        second_tokens = self.obtain_tokens()
        second_refresh = second_tokens.cookies[settings.JWT_REFRESH_COOKIE_NAME].value

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {first_tokens.data['access']}",
        )
        self.client.cookies[settings.JWT_REFRESH_COOKIE_NAME] = second_refresh
        mismatched_logout_response = self.post_with_csrf(
            reverse('api_logout'),
        )
        self.client.cookies[settings.JWT_REFRESH_COOKIE_NAME] = first_refresh
        response = self.post_with_csrf(
            reverse('api_logout'),
        )

        self.assertEqual(mismatched_logout_response.status_code, 401)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.cookies[settings.JWT_REFRESH_COOKIE_NAME]['max-age'],
            0,
        )
        first_session = UserSession.objects.get(jwt_session_id=first_session_id)
        second_session = UserSession.objects.get(
            jwt_session_id=AccessToken(second_tokens.data['access'])['sid'],
        )
        self.assertTrue(first_session.is_revoked)
        self.assertIsNotNone(first_session.revoked_at)
        self.assertFalse(second_session.is_revoked)
        self.assertTrue(
            BlacklistedToken.objects.filter(
                token__token=first_refresh,
            ).exists()
        )
        self.assertFalse(
            BlacklistedToken.objects.filter(
                token__token=second_refresh,
            ).exists()
        )

        access_reuse_response = self.client.post(reverse('api_logout'), format='json')
        self.client.cookies[settings.JWT_REFRESH_COOKIE_NAME] = first_refresh
        refresh_reuse_response = self.post_with_csrf(reverse('token_refresh'))
        self.assertEqual(access_reuse_response.status_code, 401)
        self.assertEqual(refresh_reuse_response.status_code, 401)

    def test_logout_requires_csrf_token(self):
        tokens = self.obtain_tokens()
        refresh_token = tokens.cookies[settings.JWT_REFRESH_COOKIE_NAME].value
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens.data['access']}")

        response = self.client.post(reverse('api_logout'), format='json')

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            BlacklistedToken.objects.filter(token__token=refresh_token).exists()
        )

    def test_refresh_and_verify_reject_revoked_session(self):
        token_response = self.obtain_tokens()
        self.client.cookies[settings.JWT_REFRESH_COOKIE_NAME] = (
            token_response.cookies[settings.JWT_REFRESH_COOKIE_NAME].value
        )
        UserSession.objects.update(
            is_revoked=True,
            revoked_at=timezone.now(),
        )

        refresh_response = self.post_with_csrf(reverse('token_refresh'))
        verify_response = self.client.post(
            reverse('token_verify'),
            {'token': token_response.data['access']},
            format='json',
        )

        self.assertEqual(refresh_response.status_code, 401)
        self.assertEqual(verify_response.status_code, 401)

    def test_verify_endpoint_accepts_valid_access_token(self):
        token_response = self.obtain_tokens()

        response = self.client.post(
            reverse('token_verify'),
            {'token': token_response.data['access']},
            format='json',
        )

        self.assertEqual(response.status_code, 200)

    def test_verify_endpoint_rejects_expired_access_token(self):
        expired_token = AccessToken.for_user(get_user_model().objects.get(username='jwt-user'))
        expired_token.set_exp(from_time=timezone.now() - timedelta(minutes=6))

        response = self.client.post(
            reverse('token_verify'),
            {'token': str(expired_token)},
            format='json',
        )

        self.assertEqual(response.status_code, 401)


class MascotaApiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='api-user',
            password='ClaveSegura123!',
            first_name='Ana',
            last_name='Torres',
            email='ana@example.com',
        )
        self.client = APIClient(enforce_csrf_checks=True)
        csrf_response = self.client.get(reverse('api_csrf'))
        csrf_token = csrf_response.cookies[settings.CSRF_COOKIE_NAME].value
        token_response = self.client.post(
            reverse('token_obtain_pair'),
            {'username': 'api-user', 'password': 'ClaveSegura123!'},
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.access_token = token_response.data['access']

    def authenticate(self):
        self.client.credentials(
            HTTP_AUTHORIZATION=f'Bearer {self.access_token}',
        )

    def test_mascota_api_requires_access_token(self):
        response = self.client.get(reverse('api_mascota_list'))
        self.assertEqual(response.status_code, 401)

        self.client.credentials(HTTP_AUTHORIZATION='Bearer invalid-token')
        response = self.client.get(reverse('api_mascota_list'))
        self.assertEqual(response.status_code, 401)

    def test_mascota_api_rejects_unauthenticated_write_and_delete(self):
        mascota = Mascota.objects.create(
            propietario=self.user,
            **valid_mascota_data(),
        )
        list_url = reverse('api_mascota_list')
        detail_url = reverse('api_mascota_detail', args=[mascota.pk])

        self.assertEqual(
            self.client.post(list_url, valid_mascota_data(), format='json').status_code,
            401,
        )
        self.assertEqual(
            self.client.put(detail_url, valid_mascota_data(), format='json').status_code,
            401,
        )
        self.assertEqual(self.client.delete(detail_url).status_code, 401)
        self.assertTrue(Mascota.objects.filter(pk=mascota.pk).exists())

    def test_mascota_api_supports_get_post_put_and_delete(self):
        self.authenticate()
        list_url = reverse('api_mascota_list')
        data = valid_mascota_data()
        data['propietario'] = 'Otro usuario'
        data['correo'] = 'otro@example.com'

        create_response = self.client.post(
            list_url,
            data,
            format='json',
        )
        self.assertEqual(create_response.status_code, 201)
        mascota_id = create_response.data['id']
        self.assertEqual(create_response.data['propietario'], 'Ana Torres')
        self.assertEqual(create_response.data['correo'], 'ana@example.com')
        detail_url = reverse('api_mascota_detail', args=[mascota_id])
        self.assertTrue(
            Mascota.objects.filter(pk=mascota_id, propietario=self.user).exists()
        )

        list_response = self.client.get(list_url)
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.data), 1)

        detail_response = self.client.get(detail_url)
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(detail_response.data['nombre'], 'Luna')

        updated_data = valid_mascota_data()
        updated_data['nombre'] = 'Luna Nueva'
        update_response = self.client.put(
            detail_url,
            updated_data,
            format='json',
        )
        self.assertEqual(update_response.status_code, 200, update_response.content)
        mascota = Mascota.objects.get(pk=mascota_id)
        self.assertEqual(mascota.nombre, 'Luna Nueva')

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(Mascota.objects.filter(pk=mascota_id).exists())

    def test_mascota_api_only_exposes_the_authenticated_owners_records(self):
        other_user = get_user_model().objects.create_user(
            username='otro-dueno',
            first_name='Luis',
            last_name='Pérez',
            email='luis@example.com',
            password='ClaveSegura123!',
        )
        other_mascota = Mascota.objects.create(
            propietario=other_user,
            **valid_mascota_data(),
        )
        self.authenticate()

        list_response = self.client.get(reverse('api_mascota_list'))
        detail_response = self.client.get(
            reverse('api_mascota_detail', args=[other_mascota.pk])
        )

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list_response.data, [])
        self.assertEqual(detail_response.status_code, 404)

    def test_mascota_api_returns_validation_and_not_found_errors(self):
        self.authenticate()
        invalid_data = valid_mascota_data()
        invalid_data['edad'] = 0

        invalid_response = self.client.post(
            reverse('api_mascota_list'),
            invalid_data,
            format='json',
        )
        self.assertEqual(invalid_response.status_code, 400)
        self.assertFalse(Mascota.objects.exists())

        missing_response = self.client.get(
            reverse('api_mascota_detail', args=[9999]),
        )
        self.assertEqual(missing_response.status_code, 404)

    def test_mascota_api_returns_errors_on_invalid_update_and_missing_delete(self):
        self.authenticate()
        mascota = Mascota.objects.create(
            propietario=self.user,
            **valid_mascota_data(),
        )
        detail_url = reverse('api_mascota_detail', args=[mascota.pk])
        missing_url = reverse('api_mascota_detail', args=[9999])

        invalid_update = valid_mascota_data()
        invalid_update['peso'] = '500.00'
        put_invalid_response = self.client.put(detail_url, invalid_update, format='json')
        self.assertEqual(put_invalid_response.status_code, 400)

        put_missing_response = self.client.put(missing_url, valid_mascota_data(), format='json')
        self.assertEqual(put_missing_response.status_code, 404)

        delete_missing_response = self.client.delete(missing_url)
        self.assertEqual(delete_missing_response.status_code, 404)


class MascotaModelTest(TestCase):
    def create_test_user(self):
        return get_user_model().objects.create_user(
            username='veterinario',
            password='ClaveSegura123!',
            first_name='Sofía',
            last_name='Castro',
            email='sofia@example.com',
        )

    def force_login_with_registered_session(self):
        user = self.create_test_user()
        self.client.force_login(user)
        UserSession.objects.create(
            user=user,
            django_session_key=self.client.session.session_key,
            expires_at=timezone.now() + timedelta(seconds=settings.SESSION_COOKIE_AGE),
        )
        return user

    def test_mascota_form_valid(self):
        form = MascotaForm(valid_mascota_data())
        self.assertTrue(form.is_valid(), form.errors)
        self.assertNotIn('propietario', form.fields)
        self.assertNotIn('correo', form.fields)

    def test_registration_validates_username_and_account_names(self):
        form = RegistroForm()
        self.assertEqual(form.fields['username'].min_length, 3)
        self.assertEqual(form.fields['username'].max_length, 30)
        self.assertEqual(form.fields['username'].widget.attrs['maxlength'], '30')
        self.assertEqual(form.fields['email'].max_length, 30)
        self.assertEqual(form.fields['email'].widget.attrs['maxlength'], '30')

        valid_data = {
            'username': 'ana01',
            'first_name': 'Ana',
            'last_name': 'Pérez',
            'email': 'ana@example.com',
            'password1': 'ClaveSegura9284!',
            'password2': 'ClaveSegura9284!',
        }
        for field, value in (
            ('username', 'ab'),
            ('username', 'a' * 31),
            ('first_name', 'Ana2'),
            ('last_name', 'Pérez2'),
            ('email', 'correo-invalido'),
            ('email', 'a' * 22 + '@test.com'),
        ):
            with self.subTest(field=field, value=value):
                data = valid_data.copy()
                data[field] = value
                form = RegistroForm(data)
                self.assertFalse(form.is_valid())
                self.assertIn(field, form.errors)

    def test_create_view_creates_pet(self):
        user = self.force_login_with_registered_session()
        response = self.client.post(
            reverse('mascota_create'),
            {
                'nombre': 'Milo',
                'especie': 'Gato',
                'raza': 'Siames',
                'edad': 2,
                'peso': 4.5,
                'telefono': '987654321',
                'observaciones': 'Necesita control mensual.',
            },
        )
        self.assertEqual(response.status_code, 302)
        mascota = Mascota.objects.get(nombre='Milo')
        self.assertEqual(mascota.propietario, user)

    def test_rejects_short_phone_number(self):
        form = MascotaForm(
            {
                'nombre': 'Firulais',
                'especie': 'Perro',
                'raza': 'Callejero',
                'edad': 3,
                'peso': 12,
                'telefono': '1234',
                'observaciones': 'Revisión anual.',
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn('telefono', form.errors)

    def test_rejects_numbers_in_text_fields(self):
        form = MascotaForm(
            {
                'nombre': 'Luna123',
                'especie': 'Perro',
                'raza': 'Labrador7',
                'edad': 3,
                'peso': 18,
                'telefono': '+56912345678',
                'observaciones': 'Vacunada.',
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn('nombre', form.errors)
        self.assertIn('raza', form.errors)

    def test_rejects_disallowed_characters_and_species(self):
        invalid_values = [
            ('nombre', 'Luna!'),
            ('raza', 'Raza_1'),
            ('especie', 'Dinosaurio'),
            ('telefono', '+56+912345678'),
            ('telefono', '1234567abc'),
        ]

        for field, value in invalid_values:
            with self.subTest(field=field, value=value):
                data = valid_mascota_data()
                data[field] = value
                form = MascotaForm(data)
                self.assertFalse(form.is_valid())
                self.assertIn(field, form.errors)

    def test_rejects_invalid_numeric_values_and_ranges(self):
        invalid_values = [
            ('edad', 0),
            ('edad', 21),
            ('edad', '4.5'),
            ('peso', 'abc'),
            ('peso', '0.09'),
            ('peso', '100.01'),
        ]

        for field, value in invalid_values:
            with self.subTest(field=field, value=value):
                data = valid_mascota_data()
                data[field] = value
                form = MascotaForm(data)
                self.assertFalse(form.is_valid())
                self.assertIn(field, form.errors)

    def test_accepts_numeric_range_boundaries(self):
        for edad, peso in [(1, '0.1'), (20, '100')]:
            with self.subTest(edad=edad, peso=peso):
                data = valid_mascota_data()
                data['edad'] = edad
                data['peso'] = peso
                form = MascotaForm(data)
                self.assertTrue(form.is_valid(), form.errors)

    def test_rejects_values_beyond_maximum_lengths(self):
        invalid_values = [
            ('nombre', 'L' * 21),
            ('raza', 'R' * 21),
            ('telefono', '1' * 21),
            ('observaciones', 'a' * 501),
        ]

        for field, value in invalid_values:
            with self.subTest(field=field):
                data = valid_mascota_data()
                data[field] = value
                form = MascotaForm(data)
                self.assertFalse(form.is_valid())
                self.assertIn(field, form.errors)

    def test_form_displays_field_limits(self):
        self.force_login_with_registered_session()
        response = self.client.get(reverse('mascota_create'))

        self.assertContains(response, 'Máximo 20 caracteres.', count=3)
        self.assertContains(response, 'Máximo 500 caracteres.')
        self.assertContains(response, 'Edad máxima: 20 años.')
        self.assertContains(response, 'Peso permitido: de 0,1 a 100 kg.')

    def test_update_and_delete_view(self):
        user = self.force_login_with_registered_session()
        mascota = Mascota.objects.create(
            nombre='Nina',
            especie='Conejo',
            raza='Mini Lop',
            edad=1,
            peso=1.2,
            propietario=user,
            telefono='912345678',
            observaciones='Muy tranquila.',
        )

        edit_page = self.client.get(reverse('mascota_update', args=[mascota.pk]))
        self.assertContains(edit_page, 'data-http-method="PUT"')
        update_response = self.client.put(
            reverse('mascota_update', args=[mascota.pk]),
            urlencode({
                'nombre': 'Nina',
                'especie': 'Conejo',
                'raza': 'Mini Lop',
                'edad': 2,
                'peso': 1.5,
                'telefono': '912345678',
                'observaciones': 'Muy tranquila y saludable.',
            }),
            content_type='application/x-www-form-urlencoded',
        )
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(update_response.json()['redirect_url'], reverse('mascota_list'))
        mascota.refresh_from_db()
        self.assertEqual(mascota.edad, 2)

        invalid_data = valid_mascota_data()
        invalid_data['edad'] = 30
        invalid_update = self.client.put(
            reverse('mascota_update', args=[mascota.pk]),
            urlencode(invalid_data),
            content_type='application/x-www-form-urlencoded',
        )
        self.assertEqual(invalid_update.status_code, 400)
        self.assertIn('edad', invalid_update.json()['errors'])

        delete_response = self.client.delete(reverse('mascota_delete', args=[mascota.pk]))
        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(delete_response.json()['redirect_url'], reverse('mascota_list'))
        self.assertFalse(Mascota.objects.filter(pk=mascota.pk).exists())

    def test_users_only_see_and_manage_their_own_pets(self):
        owner = self.force_login_with_registered_session()
        other_owner = get_user_model().objects.create_user(
            username='otro-dueno',
            first_name='Luis',
            last_name='Pérez',
            email='luis@example.com',
            password='ClaveSegura123!',
        )
        other_mascota = Mascota.objects.create(
            propietario=other_owner,
            **valid_mascota_data(),
        )

        list_response = self.client.get(reverse('mascota_list'))
        update_response = self.client.get(
            reverse('mascota_update', args=[other_mascota.pk])
        )
        delete_response = self.client.post(
            reverse('mascota_delete', args=[other_mascota.pk])
        )

        self.assertEqual(list_response.status_code, 200)
        self.assertNotContains(list_response, other_mascota.nombre)
        self.assertEqual(update_response.status_code, 404)
        self.assertEqual(delete_response.status_code, 404)
        self.assertTrue(
            Mascota.objects.filter(pk=other_mascota.pk, propietario=other_owner).exists()
        )

    def test_html_delete_requires_confirmation_and_accepts_delete(self):
        user = self.force_login_with_registered_session()
        mascota = Mascota.objects.create(
            nombre='Nina',
            especie='Conejo',
            raza='Mini Lop',
            edad=1,
            peso=1.2,
            propietario=user,
            telefono='912345678',
        )
        delete_url = reverse('mascota_delete', args=[mascota.pk])

        confirmation_response = self.client.get(delete_url)
        self.assertEqual(confirmation_response.status_code, 200)
        self.assertContains(confirmation_response, 'data-http-method="DELETE"')
        self.assertTrue(Mascota.objects.filter(pk=mascota.pk).exists())

        delete_response = self.client.delete(delete_url)
        self.assertEqual(delete_response.status_code, 200)
        self.assertFalse(Mascota.objects.filter(pk=mascota.pk).exists())

    def test_html_put_and_delete_require_csrf_tokens(self):
        user = self.force_login_with_registered_session()
        mascota = Mascota.objects.create(
            propietario=user,
            **valid_mascota_data(),
        )
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        UserSession.objects.create(
            user=user,
            django_session_key=client.session.session_key,
            expires_at=timezone.now() + timedelta(seconds=settings.SESSION_COOKIE_AGE),
        )
        update_url = reverse('mascota_update', args=[mascota.pk])
        delete_url = reverse('mascota_delete', args=[mascota.pk])
        csrf_response = client.get(update_url)
        csrf_token = csrf_response.cookies[settings.CSRF_COOKIE_NAME].value
        update_data = valid_mascota_data()

        rejected_update = client.put(
            update_url,
            urlencode(update_data),
            content_type='application/x-www-form-urlencoded',
        )
        accepted_update = client.put(
            update_url,
            urlencode(update_data),
            content_type='application/x-www-form-urlencoded',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        rejected_delete = client.delete(delete_url)
        accepted_delete = client.delete(
            delete_url,
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(rejected_update.status_code, 403)
        self.assertEqual(accepted_update.status_code, 200, accepted_update.content)
        self.assertEqual(rejected_delete.status_code, 403)
        self.assertEqual(accepted_delete.status_code, 200)
        self.assertFalse(Mascota.objects.filter(pk=mascota.pk).exists())

    def test_login_creates_django_session(self):
        self.create_test_user()
        response = self.client.post(
            reverse('login'),
            {'username': 'veterinario', 'password': 'ClaveSegura123!'},
        )

        self.assertRedirects(response, reverse('home'))
        self.assertTrue('_auth_user_id' in self.client.session)
        session_record = UserSession.objects.get(
            django_session_key=self.client.session.session_key,
        )
        self.assertEqual(session_record.user.username, 'veterinario')
        self.assertGreater(session_record.expires_at, timezone.now())
        self.assertEqual(response.cookies['sessionid']['max-age'], 60 * 60 * 24 * 14)

    def test_invalid_login_does_not_create_session(self):
        self.create_test_user()
        response = self.client.post(
            reverse('login'),
            {'username': 'veterinario', 'password': 'incorrecta'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].non_field_errors())
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_mascota_views_require_login(self):
        user = self.create_test_user()
        mascota = Mascota.objects.create(
            nombre='Nina',
            especie='Conejo',
            raza='Mini Lop',
            edad=1,
            peso=1.2,
            propietario=user,
            telefono='912345678',
        )
        protected_urls = [
            reverse('mascota_list'),
            reverse('mascota_create'),
            reverse('mascota_update', args=[mascota.pk]),
            reverse('mascota_delete', args=[mascota.pk]),
        ]

        for url in protected_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_authenticated_user_without_registered_session_is_redirected(self):
        self.client.force_login(self.create_test_user())

        response = self.client.get(reverse('mascota_list'))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('mascota_list')}",
        )
        login_response = self.client.get(response.url)
        self.assertEqual(login_response.status_code, 200)

    def test_revoked_or_expired_session_is_redirected_to_login(self):
        user = self.create_test_user()
        cases = [
            ('revoked', timezone.now() + timedelta(days=1), True),
            ('expired', timezone.now() - timedelta(seconds=1), False),
        ]
        for label, expires_at, is_revoked in cases:
            with self.subTest(session_status=label):
                client = self.client_class()
                client.force_login(user)
                UserSession.objects.create(
                    user=user,
                    django_session_key=client.session.session_key,
                    expires_at=expires_at,
                    is_revoked=is_revoked,
                    revoked_at=timezone.now() if is_revoked else None,
                )

                response = client.get(reverse('mascota_list'))

                self.assertRedirects(
                    response,
                    f"{reverse('login')}?next={reverse('mascota_list')}",
                )

    def test_logout_ends_django_session(self):
        self.create_test_user()
        self.client.post(
            reverse('login'),
            {'username': 'veterinario', 'password': 'ClaveSegura123!'},
        )
        session_record = UserSession.objects.get(
            django_session_key=self.client.session.session_key,
        )

        response = self.client.post(reverse('logout'))

        self.assertRedirects(response, reverse('home'))
        self.assertNotIn('_auth_user_id', self.client.session)
        session_record.refresh_from_db()
        self.assertTrue(session_record.is_revoked)
        self.assertIsNotNone(session_record.revoked_at)