"""OAuth 2.1 para el conector de Claude (servidor MCP en /mcp).

Claude se registra solo (registro dinámico, RFC 7591), abre /oauth/authorize en el navegador, el usuario
entra con su cuenta de NutriAI (Google) y acepta, y Claude cambia el código por tokens en /oauth/token
con PKCE (S256). Los tokens de acceso son JWT de 1 hora con audiencia propia (no valen para /api/v1) y
los de refresco se guardan con hash y se cambian por otros nuevos en cada uso.
"""
import base64
import hashlib
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from urllib.parse import urlencode, urlparse

import jwt

from app.core import security
from app.db.models import OAuthClienteDB, OAuthCodigoDB, OAuthRefreshDB, UsuarioDB
from app.db.session import SessionLocal

AUDIENCIA_MCP = "nutriai-mcp"
SCOPE = "diario"
DURACION_ACCESO = 3600               # 1 hora
DURACION_CODIGO = 300                # 5 minutos
DURACION_REFRESCO = 90 * 24 * 3600   # 90 días
LOOPBACK = {"localhost", "127.0.0.1", "[::1]", "::1"}


class ErrorOAuth(Exception):
    """Error con el código de RFC 6749 (invalid_request, invalid_grant...)."""

    def __init__(self, codigo: str, descripcion: str = ""):
        super().__init__(descripcion or codigo)
        self.codigo = codigo
        self.descripcion = descripcion


def _hash(valor: str) -> str:
    return hashlib.sha256(valor.encode("utf-8")).hexdigest()


def _ahora() -> int:
    return int(time.time())


# ---------- Registro dinámico de clientes ----------
def _redirect_valida(uri: str) -> bool:
    try:
        p = urlparse(uri)
    except ValueError:
        return False
    if p.fragment or not p.hostname:
        return False
    return p.scheme == "https" or (p.scheme == "http" and p.hostname in LOOPBACK)


def registrar_cliente(datos: dict) -> dict:
    uris = datos.get("redirect_uris")
    if not isinstance(uris, list) or not uris or not all(isinstance(u, str) and _redirect_valida(u) for u in uris):
        raise ErrorOAuth("invalid_redirect_uri", "redirect_uris debe ser una lista de URLs https (o http://localhost).")
    metodo = datos.get("token_endpoint_auth_method", "none")
    if metodo != "none":
        raise ErrorOAuth("invalid_client_metadata", "Solo se admiten clientes públicos (token_endpoint_auth_method=none).")
    nombre = str(datos.get("client_name") or "")[:100]

    client_id = "nutriai-" + secrets.token_urlsafe(18)
    creado = _ahora()
    db = SessionLocal()
    try:
        db.add(OAuthClienteDB(client_id=client_id, nombre=nombre, redirect_uris=json.dumps(uris),
                              creado=datetime.now(timezone.utc).isoformat()))
        db.commit()
    finally:
        db.close()
    return {
        "client_id": client_id,
        "client_id_issued_at": creado,
        "client_name": nombre,
        "redirect_uris": uris,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }


def obtener_cliente(client_id: Optional[str]) -> Optional[dict]:
    if not client_id:
        return None
    db = SessionLocal()
    try:
        c = db.query(OAuthClienteDB).filter(OAuthClienteDB.client_id == client_id).first()
        return {"client_id": c.client_id, "nombre": c.nombre, "redirect_uris": json.loads(c.redirect_uris)} if c else None
    finally:
        db.close()


def redirect_registrada(cliente: dict, uri: Optional[str]) -> bool:
    """La URL de vuelta tiene que ser una de las registradas; en localhost da igual el puerto (RFC 8252)."""
    if not uri:
        return False
    if uri in cliente["redirect_uris"]:
        return True
    try:
        p = urlparse(uri)
    except ValueError:
        return False
    if p.scheme != "http" or p.hostname not in LOOPBACK:
        return False
    for registrada in cliente["redirect_uris"]:
        r = urlparse(registrada)
        if r.scheme == "http" and r.hostname == p.hostname and r.path == p.path and r.query == p.query:
            return True
    return False


# ---------- Autorización ----------
def validar_solicitud(params: dict) -> dict:
    """Comprueba los parámetros de /oauth/authorize. Si el cliente o la URL de vuelta no valen lanza
    ErrorOAuth con redirigir=False (no se puede volver a una URL que no conocemos)."""
    cliente = obtener_cliente(params.get("client_id"))
    if not cliente:
        raise ErrorOAuth("invalid_client", "Cliente desconocido: vuelve a añadir el conector en Claude.")
    if not redirect_registrada(cliente, params.get("redirect_uri")):
        raise ErrorOAuth("invalid_redirect_uri", "La URL de vuelta no está registrada para este cliente.")
    return cliente


def errores_solicitud(params: dict) -> Optional[str]:
    """Errores que sí se devuelven a la URL de vuelta (RFC 6749 §4.1.2.1)."""
    if params.get("response_type") != "code":
        return "unsupported_response_type"
    if not params.get("code_challenge") or params.get("code_challenge_method") != "S256":
        return "invalid_request"
    return None


def url_vuelta(redirect_uri: str, **valores) -> str:
    valores = {k: v for k, v in valores.items() if v is not None}
    separador = "&" if "?" in redirect_uri else "?"
    return f"{redirect_uri}{separador}{urlencode(valores)}"


def emitir_codigo(params: dict, usuario_id: int, emisor: str) -> str:
    """Crea el código de un solo uso y devuelve la URL de vuelta a Claude con él."""
    codigo = secrets.token_urlsafe(32)
    db = SessionLocal()
    try:
        db.add(OAuthCodigoDB(codigo_hash=_hash(codigo), client_id=params["client_id"], usuario_id=usuario_id,
                             redirect_uri=params["redirect_uri"], code_challenge=params["code_challenge"],
                             scope=SCOPE, caduca=_ahora() + DURACION_CODIGO))
        db.commit()
    finally:
        db.close()
    return url_vuelta(params["redirect_uri"], code=codigo, state=params.get("state"), iss=emisor)


# ---------- Tokens ----------
def _token_acceso(usuario_id: int, client_id: str, emisor: str) -> str:
    ahora = datetime.now(timezone.utc)
    return jwt.encode({
        "sub": str(usuario_id), "aud": AUDIENCIA_MCP, "iss": emisor, "client_id": client_id,
        "scope": SCOPE, "iat": ahora, "exp": ahora + timedelta(seconds=DURACION_ACCESO),
    }, security.SECRET_KEY, algorithm=security.ALGORITHM)


def _emitir_tokens(db, usuario_id: int, client_id: str, emisor: str) -> dict:
    refresco = secrets.token_urlsafe(40)
    db.add(OAuthRefreshDB(token_hash=_hash(refresco), client_id=client_id, usuario_id=usuario_id,
                          scope=SCOPE, caduca=_ahora() + DURACION_REFRESCO))
    db.commit()
    return {
        "access_token": _token_acceso(usuario_id, client_id, emisor),
        "token_type": "Bearer",
        "expires_in": DURACION_ACCESO,
        "refresh_token": refresco,
        "scope": SCOPE,
    }


def _pkce_correcto(verificador: str, reto: str) -> bool:
    if not verificador or not 43 <= len(verificador) <= 128:
        return False
    calculado = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode("ascii", "ignore")).digest()).rstrip(b"=").decode()
    return secrets.compare_digest(calculado, reto)


def canjear_codigo(form: dict, emisor: str) -> dict:
    codigo = form.get("code") or ""
    db = SessionLocal()
    try:
        fila = db.query(OAuthCodigoDB).filter(OAuthCodigoDB.codigo_hash == _hash(codigo)).first()
        if not fila:
            raise ErrorOAuth("invalid_grant", "Código desconocido o ya usado.")
        # Un solo uso: se borra pase lo que pase
        db.delete(fila)
        db.commit()
        if fila.caduca < _ahora():
            raise ErrorOAuth("invalid_grant", "El código ha caducado.")
        if form.get("client_id") and form.get("client_id") != fila.client_id:
            raise ErrorOAuth("invalid_grant", "El código es de otro cliente.")
        if form.get("redirect_uri") and form.get("redirect_uri") != fila.redirect_uri:
            raise ErrorOAuth("invalid_grant", "redirect_uri no coincide.")
        if not _pkce_correcto(form.get("code_verifier") or "", fila.code_challenge):
            raise ErrorOAuth("invalid_grant", "code_verifier incorrecto.")
        if not db.query(UsuarioDB).filter(UsuarioDB.id == fila.usuario_id).first():
            raise ErrorOAuth("invalid_grant", "La cuenta ya no existe.")
        return _emitir_tokens(db, fila.usuario_id, fila.client_id, emisor)
    finally:
        db.close()


def refrescar(form: dict, emisor: str) -> dict:
    token = form.get("refresh_token") or ""
    db = SessionLocal()
    try:
        fila = db.query(OAuthRefreshDB).filter(OAuthRefreshDB.token_hash == _hash(token)).first()
        if not fila or fila.caduca < _ahora():
            raise ErrorOAuth("invalid_grant", "Token de refresco no válido o caducado.")
        if form.get("client_id") and form.get("client_id") != fila.client_id:
            raise ErrorOAuth("invalid_grant", "El token es de otro cliente.")
        usuario_id, client_id = fila.usuario_id, fila.client_id
        # Rotación: el token usado deja de valer y se entrega uno nuevo
        db.delete(fila)
        db.commit()
        if not db.query(UsuarioDB).filter(UsuarioDB.id == usuario_id).first():
            raise ErrorOAuth("invalid_grant", "La cuenta ya no existe.")
        return _emitir_tokens(db, usuario_id, client_id, emisor)
    finally:
        db.close()


def usuario_de_token(token: Optional[str]) -> Optional[int]:
    """Id del usuario de un token de acceso del conector, o None si no vale."""
    if not token:
        return None
    try:
        payload = jwt.decode(token, security.SECRET_KEY, algorithms=[security.ALGORITHM], audience=AUDIENCIA_MCP)
        usuario_id = int(payload.get("sub"))
    except (jwt.PyJWTError, TypeError, ValueError):
        return None
    db = SessionLocal()
    try:
        return usuario_id if db.query(UsuarioDB.id).filter(UsuarioDB.id == usuario_id).first() else None
    finally:
        db.close()


def metadatos_servidor(base: str) -> dict:
    """RFC 8414: dónde están los endpoints de autorización."""
    return {
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": [SCOPE],
    }


def metadatos_recurso(base: str) -> dict:
    """RFC 9728: el recurso protegido es /mcp y lo autoriza este mismo servidor."""
    return {
        "resource": f"{base}/mcp",
        "authorization_servers": [base],
        "scopes_supported": [SCOPE],
        "bearer_methods_supported": ["header"],
        "resource_name": "NutriAI Studio",
    }
