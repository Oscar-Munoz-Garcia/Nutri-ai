"""Rutas del conector de Claude: servidor MCP (/mcp), OAuth 2.1 (/oauth/*) y sus metadatos (/.well-known/*)."""
import json
import os
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app.core import security
from app.db.models import UsuarioDB
from app.db.session import SessionLocal
from app.services import mcp_service, oauth_service
from app.services.auth_service import usuario_desde_google
from app.services.oauth_service import ErrorOAuth

router = APIRouter(include_in_schema=False)

PARAMETROS_AUTORIZACION = ("response_type", "client_id", "redirect_uri", "code_challenge",
                           "code_challenge_method", "state", "scope", "resource")
NO_CACHE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


def url_publica(request: Request) -> str:
    """URL con la que Claude ve la app (la del túnel). PUBLIC_URL en .env la fija a mano.
    Fuera de localhost siempre es https: el túnel termina el TLS y Claude exige https."""
    fija = os.getenv("PUBLIC_URL", "").strip().rstrip("/")
    if fija:
        return fija
    host = request.headers.get("host") or request.url.netloc
    nombre = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
    local = nombre in ("localhost", "127.0.0.1", "[::1]", "testserver")
    esquema = request.url.scheme if local else "https"
    return f"{esquema}://{host}"


# ---------- Metadatos ----------
@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
def metadatos_recurso(request: Request):
    return oauth_service.metadatos_recurso(url_publica(request))


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/oauth-authorization-server/mcp")
def metadatos_servidor(request: Request):
    return oauth_service.metadatos_servidor(url_publica(request))


# ---------- Registro dinámico ----------
@router.post("/oauth/register")
async def registrar_cliente(request: Request):
    try:
        datos = await request.json()
    except ValueError:
        datos = None
    if not isinstance(datos, dict):
        return JSONResponse({"error": "invalid_client_metadata", "error_description": "JSON no válido"}, status_code=400)
    try:
        return JSONResponse(oauth_service.registrar_cliente(datos), status_code=201, headers=NO_CACHE)
    except ErrorOAuth as exc:
        return JSONResponse({"error": exc.codigo, "error_description": exc.descripcion}, status_code=400)


# ---------- Autorización (pantalla de permiso) ----------
def _pagina_error(mensaje: str, estado: int = 400) -> HTMLResponse:
    return _pagina({"error": mensaje}, estado)


def _pagina(datos: dict, estado: int = 200) -> HTMLResponse:
    plantilla = (Path(__file__).resolve().parents[1] / "templates" / "conectar_claude.html").read_text(encoding="utf-8")
    # JSON dentro de <script>: se escapa "<" para que nadie pueda cerrar la etiqueta
    datos_json = json.dumps(datos, ensure_ascii=False).replace("<", "\\u003c")
    return HTMLResponse(plantilla.replace("__DATOS_SOLICITUD__", datos_json), status_code=estado,
                        headers={**NO_CACHE, "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"})


@router.get("/oauth/authorize")
def pantalla_autorizacion(request: Request):
    params = {k: request.query_params.get(k) for k in PARAMETROS_AUTORIZACION if request.query_params.get(k) is not None}
    try:
        cliente = oauth_service.validar_solicitud(params)
    except ErrorOAuth as exc:
        return _pagina_error(exc.descripcion)
    error = oauth_service.errores_solicitud(params)
    if error:
        return RedirectResponse(oauth_service.url_vuelta(params["redirect_uri"], error=error, state=params.get("state")), status_code=302)
    return _pagina({"params": params, "cliente": cliente["nombre"] or "Claude",
                    "destino": urlparse(params["redirect_uri"]).hostname})


def _usuario_app(token: Optional[str]) -> Optional[UsuarioDB]:
    payload = security.decode_access_token(token) if token else None
    if not payload:
        return None
    try:
        usuario_id = int(payload.get("sub"))
    except (TypeError, ValueError):
        return None
    db = SessionLocal()
    try:
        return db.query(UsuarioDB).filter(UsuarioDB.id == usuario_id).first()
    finally:
        db.close()


@router.post("/oauth/authorize")
async def aceptar_autorizacion(request: Request):
    """La pantalla envía la decisión: permitir (con la sesión de NutriAI o de Google) o cancelar."""
    try:
        datos = await request.json()
    except ValueError:
        datos = None
    if not isinstance(datos, dict) or not isinstance(datos.get("params"), dict):
        return JSONResponse({"detail": "Solicitud no válida."}, status_code=400)
    params = {k: str(v) for k, v in datos["params"].items() if k in PARAMETROS_AUTORIZACION and v is not None}
    try:
        oauth_service.validar_solicitud(params)
    except ErrorOAuth as exc:
        return JSONResponse({"detail": exc.descripcion}, status_code=400)
    error = oauth_service.errores_solicitud(params)
    if error:
        return {"redirect": oauth_service.url_vuelta(params["redirect_uri"], error=error, state=params.get("state"))}
    if not datos.get("permitir"):
        return {"redirect": oauth_service.url_vuelta(params["redirect_uri"], error="access_denied", state=params.get("state"))}

    if datos.get("google_credential"):
        try:
            usuario = usuario_desde_google(str(datos["google_credential"]))
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    else:
        usuario = _usuario_app(datos.get("token_app"))
        if not usuario:
            return JSONResponse({"detail": "Inicia sesión para continuar."}, status_code=401)
    return {"redirect": oauth_service.emitir_codigo(params, usuario.id, url_publica(request))}


# ---------- Tokens ----------
@router.post("/oauth/token")
async def token(request: Request):
    form = dict(await request.form())
    emisor = url_publica(request)
    try:
        tipo = form.get("grant_type")
        if tipo == "authorization_code":
            return JSONResponse(oauth_service.canjear_codigo(form, emisor), headers=NO_CACHE)
        if tipo == "refresh_token":
            return JSONResponse(oauth_service.refrescar(form, emisor), headers=NO_CACHE)
        raise ErrorOAuth("unsupported_grant_type", "Solo authorization_code y refresh_token.")
    except ErrorOAuth as exc:
        return JSONResponse({"error": exc.codigo, "error_description": exc.descripcion}, status_code=400, headers=NO_CACHE)


# ---------- Servidor MCP ----------
def _no_autorizado(request: Request) -> Response:
    base = url_publica(request)
    cabecera = f'Bearer resource_metadata="{base}/.well-known/oauth-protected-resource/mcp", scope="{oauth_service.SCOPE}"'
    return JSONResponse({"error": "invalid_token", "error_description": "Conecta tu cuenta de NutriAI."},
                        status_code=401, headers={"WWW-Authenticate": cabecera})


@router.post("/mcp")
async def mcp(request: Request):
    autorizacion = request.headers.get("authorization", "")
    token = autorizacion[7:].strip() if autorizacion.lower().startswith("bearer ") else None
    usuario_id = oauth_service.usuario_de_token(token)
    if usuario_id is None:
        return _no_autorizado(request)

    try:
        mensaje = json.loads(await request.body())
    except ValueError:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}, status_code=400)

    if isinstance(mensaje, list):  # lotes (versión 2025-03-26 del protocolo)
        respuestas = [r for r in (mcp_service.procesar_mensaje(usuario_id, m) for m in mensaje) if r is not None]
        return JSONResponse(respuestas) if respuestas else Response(status_code=202)
    respuesta = mcp_service.procesar_mensaje(usuario_id, mensaje)
    return JSONResponse(respuesta) if respuesta is not None else Response(status_code=202)


@router.get("/mcp")
@router.delete("/mcp")
def mcp_sin_stream():
    # Servidor sin estado: no hay canal SSE para mensajes del servidor ni sesiones que cerrar
    return Response(status_code=405, headers={"Allow": "POST"})
