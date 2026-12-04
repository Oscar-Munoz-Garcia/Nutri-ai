"""Conector de Claude: OAuth 2.1 (registro dinámico, PKCE, refresco) y servidor MCP en /mcp."""
import base64
import hashlib
import json
import secrets
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import auth_service
from tests.usuarios import crear_usuario

client = TestClient(app)
VUELTA = "https://claude.ai/api/mcp/auth_callback"


def _registrar(uris=None):
    res = client.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": uris or [VUELTA],
                                               "token_endpoint_auth_method": "none"})
    assert res.status_code == 201, res.text
    return res.json()["client_id"]


def _pkce():
    verificador = secrets.token_urlsafe(48)
    reto = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    return verificador, reto


def _params(client_id, reto, vuelta=VUELTA):
    return {"response_type": "code", "client_id": client_id, "redirect_uri": vuelta, "code_challenge": reto,
            "code_challenge_method": "S256", "state": "xyz", "scope": "diario"}


def _conectar(token_app):
    """Flujo completo como Claude: registro, permiso con la sesión de NutriAI y canje del código."""
    client_id = _registrar()
    verificador, reto = _pkce()
    params = _params(client_id, reto)
    assert client.get("/oauth/authorize", params=params).status_code == 200
    res = client.post("/oauth/authorize", json={"params": params, "permitir": True, "token_app": token_app})
    assert res.status_code == 200, res.text
    destino = urlparse(res.json()["redirect"])
    query = parse_qs(destino.query)
    assert f"{destino.scheme}://{destino.netloc}{destino.path}" == VUELTA
    assert query["state"] == ["xyz"]
    tokens = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": query["code"][0],
                                               "redirect_uri": VUELTA, "client_id": client_id,
                                               "code_verifier": verificador})
    assert tokens.status_code == 200, tokens.text
    return client_id, tokens.json()


def _rpc(token, metodo, params=None, id_=1):
    res = client.post("/mcp", headers={"Authorization": f"Bearer {token}"},
                      json={"jsonrpc": "2.0", "id": id_, "method": metodo, "params": params or {}})
    assert res.status_code == 200, res.text
    return res.json()


def _herramienta(token, nombre, args):
    resultado = _rpc(token, "tools/call", {"name": nombre, "arguments": args})["result"]
    return resultado


def test_metadatos_y_401_para_descubrir_el_oauth():
    res = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert res.status_code == 401
    assert 'resource_metadata="http://testserver/.well-known/oauth-protected-resource/mcp"' in res.headers["www-authenticate"]

    recurso = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert recurso["resource"] == "http://testserver/mcp"
    assert recurso["authorization_servers"] == ["http://testserver"]

    servidor = client.get("/.well-known/oauth-authorization-server").json()
    assert servidor["code_challenge_methods_supported"] == ["S256"]
    assert servidor["registration_endpoint"] == "http://testserver/oauth/register"
    assert "none" in servidor["token_endpoint_auth_methods_supported"]

    # Detrás del túnel la URL pública es https aunque uvicorn reciba http
    externo = client.get("/.well-known/oauth-protected-resource", headers={"host": "nutri.trycloudflare.com"}).json()
    assert externo["resource"] == "https://nutri.trycloudflare.com/mcp"


def test_registro_rechaza_urls_de_vuelta_inseguras():
    for uris in ([], ["http://malo.com/cb"], ["javascript:alert(1)"]):
        assert client.post("/oauth/register", json={"redirect_uris": uris}).status_code == 400
    assert client.post("/oauth/register", json={"redirect_uris": ["http://localhost/callback"]}).status_code == 201


def test_flujo_oauth_completo_y_herramientas_del_diario():
    token_app = crear_usuario("mcp_victor")
    _, tokens = _conectar(token_app)
    acceso = tokens["access_token"]

    inicio = _rpc(acceso, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                          "clientInfo": {"name": "claude-ai", "version": "1"}})["result"]
    assert inicio["protocolVersion"] == "2025-06-18"
    assert "tools" in inicio["capabilities"]
    notif = client.post("/mcp", headers={"Authorization": f"Bearer {acceso}"},
                        json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert notif.status_code == 202

    nombres = {h["name"] for h in _rpc(acceso, "tools/list")["result"]["tools"]}
    assert nombres == {"registrar_alimentos", "resumen_dia", "buscar_alimento", "eliminar_registro", "guardar_en_despensa",
                       "editar_registro", "ver_platos", "crear_plato", "editar_plato", "eliminar_plato"}

    # "200 g de arroz blanco cocido y 150 g de pechuga a la plancha en la comida"
    r = _herramienta(acceso, "registrar_alimentos", {"comida": "comida", "fecha": "2026-11-30", "alimentos": [
        {"nombre": "Arroz blanco cocido", "gramos": 200},
        {"nombre": "pechuga de pollo a la plancha", "gramos": 150},
    ]})
    assert not r.get("isError"), r
    datos = r["structuredContent"]
    arroz, pollo = datos["registrados"]
    assert (arroz["nombre"], arroz["comida"], arroz["gramos"], arroz["calorias"]) == ("Arroz blanco cocido", "Comida", 200, 260.0)
    assert pollo["nombre"] == "Pechuga de pollo a la plancha" and pollo["proteinas"] == 46.5
    assert datos["dia"]["consumido"]["calorias"] == round(260 + 247.5, 1)

    # Lo apuntado aparece en el Diario de la app
    diario = client.get("/api/v1/diario/resumen?fecha=2026-11-30", headers={"Authorization": f"Bearer {token_app}"}).json()
    assert {(x["nombre"], x["comida"], x["gramos"]) for x in diario["registros"]} == {
        ("Arroz blanco cocido", "Comida", 200), ("Pechuga de pollo a la plancha", "Comida", 150)}

    resumen = _herramienta(acceso, "resumen_dia", {"fecha": "2026-11-30"})["structuredContent"]
    assert resumen["comidas_del_plan"] == ["Desayuno", "Comida", "Cena"]
    assert len(resumen["registros_por_comida"]["Comida"]) == 2

    borrado = _herramienta(acceso, "eliminar_registro", {"registro_id": arroz["id"]})
    assert borrado["structuredContent"] == {"eliminado": arroz["id"]}
    assert len(_herramienta(acceso, "resumen_dia", {"fecha": "2026-11-30"})["structuredContent"]["registros_por_comida"]["Comida"]) == 1


def test_errores_de_registro_no_apuntan_nada():
    token_app = crear_usuario("mcp_errores")
    _, tokens = _conectar(token_app)
    acceso = tokens["access_token"]

    # "arroz" es ambiguo (cocido, crudo, integral...): se piden opciones y no se apunta lo demás
    r = _herramienta(acceso, "registrar_alimentos", {"fecha": "2026-11-29", "alimentos": [
        {"nombre": "Huevo", "gramos": 120}, {"nombre": "arroz", "gramos": 100}]})
    assert r["isError"] and "Arroz blanco cocido" in r["content"][0]["text"]
    r = _herramienta(acceso, "registrar_alimentos", {"comida": "Merendola", "alimentos": [{"nombre": "Huevo", "gramos": 60}]})
    assert r["isError"] and "Desayuno, Comida, Cena" in r["content"][0]["text"]
    r = _herramienta(acceso, "registrar_alimentos", {"alimentos": [{"nombre": "Plato raro de mi abuela", "gramos": 300}]})
    assert r["isError"] and "calorias_100g" in r["content"][0]["text"]
    r = _herramienta(acceso, "registrar_alimentos", {"alimentos": [{"nombre": "Pechuga de pavo"}]})
    assert r["isError"] and "gramos" in r["content"][0]["text"]
    # Un huevo va por unidades: sin gramos ni unidades se piden las unidades
    r = _herramienta(acceso, "registrar_alimentos", {"alimentos": [{"nombre": "Huevo"}]})
    assert r["isError"] and "unidades" in r["content"][0]["text"]
    assert _herramienta(acceso, "resumen_dia", {"fecha": "2026-11-29"})["structuredContent"]["consumido"]["calorias"] == 0

    # Alimento que no está: con valores por 100 g o con macros totales sí se apunta
    r = _herramienta(acceso, "registrar_alimentos", {"fecha": "2026-11-29", "comida": "Cena", "alimentos": [
        {"nombre": "Croquetas caseras", "gramos": 150, "calorias_100g": 250, "proteinas_100g": 8,
         "carbohidratos_100g": 22, "grasas_100g": 14},
        {"nombre": "Menú del día", "calorias": 900, "proteinas": 40, "carbohidratos": 90, "grasas": 35}]})
    assert not r.get("isError"), r
    assert r["structuredContent"]["dia"]["consumido"]["calorias"] == 375 + 900


def test_cada_token_solo_ve_su_diario_y_no_vale_para_la_api():
    token_a, token_b = crear_usuario("mcp_ana"), crear_usuario("mcp_beto")
    _, tokens_a = _conectar(token_a)
    _, tokens_b = _conectar(token_b)
    reg = _herramienta(tokens_a["access_token"], "registrar_alimentos",
                       {"fecha": "2026-11-28", "alimentos": [{"nombre": "Plátano", "gramos": 120}]})
    registro_id = reg["structuredContent"]["registrados"][0]["id"]

    assert _herramienta(tokens_b["access_token"], "resumen_dia", {"fecha": "2026-11-28"})["structuredContent"]["consumido"]["calorias"] == 0
    assert _herramienta(tokens_b["access_token"], "eliminar_registro", {"registro_id": registro_id})["isError"]

    # El token del conector no sirve en /api/v1 ni el de la app en /mcp
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens_a['access_token']}"}).status_code == 401
    assert client.post("/mcp", headers={"Authorization": f"Bearer {token_a}"},
                       json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401


def test_codigo_de_un_solo_uso_pkce_y_refresco_rotatorio():
    token_app = crear_usuario("mcp_tokens")
    client_id = _registrar()
    verificador, reto = _pkce()
    params = _params(client_id, reto)
    codigo = parse_qs(urlparse(client.post("/oauth/authorize", json={"params": params, "permitir": True,
                                                                     "token_app": token_app}).json()["redirect"]).query)["code"][0]
    canje = {"grant_type": "authorization_code", "code": codigo, "redirect_uri": VUELTA, "client_id": client_id}
    # PKCE incorrecto: el código se gasta y ya no vale ni con el verificador bueno
    assert client.post("/oauth/token", data={**canje, "code_verifier": "x" * 50}).json()["error"] == "invalid_grant"
    assert client.post("/oauth/token", data={**canje, "code_verifier": verificador}).status_code == 400

    _, tokens = _conectar(token_app)
    nuevo = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]})
    assert nuevo.status_code == 200
    assert nuevo.json()["refresh_token"] != tokens["refresh_token"]
    # El de refresco usado ya no vale
    viejo = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]})
    assert viejo.json()["error"] == "invalid_grant"
    assert _rpc(nuevo.json()["access_token"], "ping")["result"] == {}


def test_pantalla_de_permiso_valida_cliente_y_cancelar():
    pagina = client.get("/oauth/authorize", params=_params(_registrar(), "r" * 43))
    assert pagina.status_code == 200 and '"destino": "claude.ai"' in pagina.text
    desconocido = client.get("/oauth/authorize", params=_params("nutriai-no-existe", "r" * 43))
    assert desconocido.status_code == 400 and "Cliente desconocido" in desconocido.text

    client_id = _registrar()
    otra_vuelta = client.get("/oauth/authorize", params=_params(client_id, "r" * 43, "https://malo.example/cb"))
    assert otra_vuelta.status_code == 400

    sin_pkce = {**_params(client_id, "r" * 43), "code_challenge_method": "plain"}
    res = client.get("/oauth/authorize", params=sin_pkce, follow_redirects=False)
    assert res.status_code == 302 and "error=invalid_request" in res.headers["location"]

    cancelar = client.post("/oauth/authorize", json={"params": _params(client_id, "r" * 43), "permitir": False}).json()
    assert "error=access_denied" in cancelar["redirect"] and "state=xyz" in cancelar["redirect"]
    sin_sesion = client.post("/oauth/authorize", json={"params": _params(client_id, "r" * 43), "permitir": True})
    assert sin_sesion.status_code == 401


def test_permitir_entrando_con_google(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-client.apps.googleusercontent.com")
    monkeypatch.setattr(auth_service, "verificar_token_google",
                        lambda c: {"email": "mcp_google@test.com", "email_verified": True, "given_name": "Gu"})
    client_id = _registrar(["http://localhost/callback"])
    verificador, reto = _pkce()
    # Claude Code usa localhost con un puerto cualquiera
    params = _params(client_id, reto, "http://localhost:3118/callback")
    res = client.post("/oauth/authorize", json={"params": params, "permitir": True, "google_credential": "token-valido"})
    assert res.status_code == 200, res.text
    assert res.json()["redirect"].startswith("http://localhost:3118/callback?code=")
