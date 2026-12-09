# Proyecto veterinaria

Aplicación Django para registrar mascotas. Usa MySQL de XAMPP, una interfaz web y una API REST protegida con JWT.

## Ejecutar en Windows

1. Inicia MySQL desde XAMPP y crea la base `veterinaria` en phpMyAdmin.
2. Desde PowerShell, en la carpeta del proyecto, ejecuta:

```powershell
py -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
$env:USE_MYSQL = "1"
$env:DB_NAME = "veterinaria"
$env:DB_USER = "root"
$env:DB_PASSWORD = ""
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py runserver
```

Abre `http://127.0.0.1:8000/`. Si MySQL tiene contraseña, reemplaza el valor de `DB_PASSWORD`.

La migración que vincula las mascotas a sus cuentas requiere resolver primero los registros existentes; si encuentra mascotas, se detiene sin borrarlas para evitar perder datos.

## API

Todas las rutas usan `http://127.0.0.1:8000` como base.

### Inicio y renovación de sesión JWT

El Refresh Token no se devuelve en el JSON ni debe guardarse en `localStorage` o `sessionStorage`. Se entrega en una cookie `HttpOnly` llamada `refresh_token`. El Access Token sí se devuelve en el JSON; mantenlo en memoria y envíalo en las solicitudes protegidas:

```text
Authorization: Bearer <access>
```

Para iniciar sesión desde un cliente web:

1. Haz `GET /api/csrf/` y lee la cookie `csrftoken`.
2. Haz `POST /api/token/` con `{"username": "...", "password": "..."}` y envía el valor de `csrftoken` en la cabecera `X-CSRFToken`.
3. La respuesta contiene `access`; el navegador guarda automáticamente la cookie `refresh_token`.
4. Cuando venza el Access Token, haz `POST /api/token/refresh/`, incluyendo las cookies y la cabecera `X-CSRFToken`. La respuesta entrega un Access Token nuevo y actualiza la cookie. El Refresh Token anterior queda invalidado.
5. Para cerrar sesión, haz `POST /api/logout/` con el Access Token en `Authorization`, las cookies y `X-CSRFToken`. Se revoca la sesión y se elimina la cookie de Refresh Token.

En desarrollo (`DEBUG=True`), las cookies funcionan sobre HTTP local. En producción, configura `DJANGO_DEBUG=False` y sirve el sitio por HTTPS; las cookies tendrán el atributo `Secure`.

`POST /api/token/verify/` recibe `{"token": "<token>"}` y comprueba su validez.

### Mascotas

Todas las rutas requieren un Access Token válido.

| Método | Ruta | Resultado |
|---|---|---|
| `GET` | `/api/mascotas/` | Lista mascotas |
| `POST` | `/api/mascotas/` | Crea una mascota |
| `GET` | `/api/mascotas/<id>/` | Consulta una mascota |
| `PUT` | `/api/mascotas/<id>/` | Actualiza una mascota |
| `PATCH` | `/api/mascotas/<id>/` | Actualiza algunos campos |
| `DELETE` | `/api/mascotas/<id>/` | Elimina una mascota |

Las respuestas de la API usan JSON. Cada mascota queda asociada a la cuenta autenticada: no envíes `propietario` ni `correo` al crear o actualizar; el dueño y su correo se obtienen del perfil. Un registro creado devuelve `201`, un borrado correcto `204`, datos inválidos `400` y un ID inexistente `404`.

## Sesiones y tokens

La sesión del sitio web dura 14 días. Los Refresh Tokens duran 1 día, se rotan al renovar y se guardan en la blacklist al renovarse o cerrar sesión. Para limpiar registros expirados, ejecuta periódicamente:

```powershell
py manage.py flushexpiredtokens
```
