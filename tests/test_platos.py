"""Platos con ingredientes o con macros a mano, editar sus ingredientes en un día, recientes y pasos por plan."""
from fastapi.testclient import TestClient

from app.main import app
from app.services import mcp_service
from tests.usuarios import crear_usuario

client = TestClient(app)

POLLO = {"nombre": "Pechuga de pollo", "cantidad_gramos": 150, "calorias": 247.5, "proteinas": 46.5, "carbohidratos": 0, "grasas": 5.4}
ARROZ = {"nombre": "Arroz blanco cocido", "cantidad_gramos": 200, "calorias": 260, "proteinas": 5.4, "carbohidratos": 56.4, "grasas": 0.6}
ACEITE = {"nombre": "Aceite de oliva", "cantidad_gramos": 10, "unidad": "cucharada", "cantidad": 1,
          "calorias": 88.4, "proteinas": 0, "carbohidratos": 0, "grasas": 10}


def _cab(nombre):
    return {"Authorization": f"Bearer {crear_usuario(nombre)}"}


def _plato(**extra):
    return {"nombre": "Pollo con arroz", "calorias_totales": 0, "proteinas_totales": 0, "carbohidratos_totales": 0,
            "grasas_totales": 0, "ingredientes": [POLLO, ARROZ, ACEITE], **extra}


def test_plato_con_ingredientes_suma_sus_macros_y_se_edita_y_borra():
    cab = _cab("platos_ingredientes")
    p = client.post("/api/v1/recetas", headers=cab, json=_plato()).json()
    assert p["calorias_totales"] == 595.9 and p["proteinas_totales"] == 51.9 and p["grasas_totales"] == 16.0
    r = client.put(f"/api/v1/recetas/{p['id']}", headers=cab, json=_plato(nombre="Pollo con arroz ligero", ingredientes=[POLLO, ARROZ]))
    assert r.status_code == 200 and r.json()["calorias_totales"] == 507.5
    otro = _cab("platos_ingredientes_otro")
    assert client.put(f"/api/v1/recetas/{p['id']}", headers=otro, json=_plato()).status_code == 404
    assert client.delete(f"/api/v1/recetas/{p['id']}", headers=otro).status_code == 404
    assert client.delete(f"/api/v1/recetas/{p['id']}", headers=cab).status_code == 200
    assert client.get("/api/v1/recetas", headers=cab).json() == []


def test_plato_con_macros_a_mano():
    cab = _cab("platos_mano")
    p = client.post("/api/v1/recetas", headers=cab, json={
        "nombre": "Puré de mi abuela", "calorias_totales": 420, "proteinas_totales": 12,
        "carbohidratos_totales": 60, "grasas_totales": 14}).json()
    assert p["calorias_totales"] == 420 and p["ingredientes"] == []


def test_plato_apuntado_se_cambia_solo_ese_dia():
    cab = _cab("platos_diario")
    p = client.post("/api/v1/recetas", headers=cab, json=_plato()).json()
    plato_busqueda = next(a for a in client.get("/api/v1/alimentos/buscar?q=pollo con arroz", headers=cab).json() if a["por_racion"])
    assert len(plato_busqueda["ingredientes"]) == 3

    reg = client.post("/api/v1/diario/consumo", headers=cab, json={
        "nombre": p["nombre"], "calorias": 1, "proteinas": 1, "carbohidratos": 1, "grasas": 1,
        "origen": "receta", "ingredientes": [POLLO, ARROZ, ACEITE]}).json()
    # Lo que vale es la suma de sus ingredientes (y pesa lo que pesan)
    assert reg["calorias"] == 595.9 and reg["gramos"] == 360

    # Ese día comí más arroz y sin aceite: el registro cambia, el plato no
    mas_arroz = {**ARROZ, "cantidad_gramos": 300, "calorias": 390, "proteinas": 8.1, "carbohidratos": 84.6, "grasas": 0.9}
    r = client.put(f"/api/v1/diario/consumo/{reg['id']}", headers=cab, json={
        "nombre": p["nombre"], "calorias": 0, "proteinas": 0, "carbohidratos": 0, "grasas": 0, "ingredientes": [POLLO, mas_arroz]})
    assert r.status_code == 200 and r.json()["calorias"] == 637.5
    dia = client.get("/api/v1/diario/resumen", headers=cab).json()
    assert [i["nombre"] for i in dia["registros"][0]["ingredientes"]] == ["Pechuga de pollo", "Arroz blanco cocido"]
    assert client.get("/api/v1/recetas", headers=cab).json()[0]["calorias_totales"] == 595.9
    # Los platos no van a la despensa
    assert not any(a["nombre"] == p["nombre"] for a in client.get("/api/v1/despensa", headers=cab).json())



def test_plato_cambiado_al_anadirlo_no_cambia_el_guardado():
    cab = _cab("platos_al_anadir")
    p = client.post("/api/v1/recetas", headers=cab, json=_plato()).json()
    # En el «+» pongo 250 g de arroz y quito el aceite antes de añadirlo
    arroz = {**ARROZ, "cantidad_gramos": 250, "calorias": 325, "proteinas": 6.75, "carbohidratos": 70.5, "grasas": 0.75}
    reg = client.post("/api/v1/diario/consumo", headers=cab, json={
        "nombre": p["nombre"], "calorias": 0, "proteinas": 0, "carbohidratos": 0, "grasas": 0,
        "origen": "receta", "ingredientes": [POLLO, arroz]}).json()
    assert reg["calorias"] == 572.5 and reg["gramos"] == 400 and len(reg["ingredientes"]) == 2
    guardado = client.get("/api/v1/recetas", headers=cab).json()[0]
    assert guardado["calorias_totales"] == 595.9 and len(guardado["ingredientes"]) == 3

def test_claude_apunta_un_plato_con_sus_ingredientes():
    cab = _cab("platos_claude")
    uid = client.get("/api/v1/auth/me", headers=cab).json()["id"]
    client.post("/api/v1/recetas", headers=cab, json=_plato())
    res = mcp_service.registrar_alimentos(uid, {"alimentos": [{"nombre": "Pollo con arroz", "raciones": 2}]})
    reg = res["registrados"][0]
    assert reg["calorias"] == 1191.8 and len(reg["ingredientes"]) == 3
    assert reg["ingredientes"][2]["unidades"] == 2


def test_recientes_en_orden_y_sin_platos():
    cab = _cab("platos_recientes")
    for nombre in ("Avena", "Plátano", "Avena"):
        client.post("/api/v1/diario/consumo", headers=cab, json={
            "nombre": nombre, "calorias": 100, "proteinas": 3, "carbohidratos": 20, "grasas": 1, "gramos": 50, "origen": "app"})
    client.post("/api/v1/diario/consumo", headers=cab, json={
        "nombre": "Lasaña", "calorias": 600, "proteinas": 30, "carbohidratos": 60, "grasas": 25, "origen": "receta"})
    client.post("/api/v1/despensa", headers=cab, json={"nombre": "Kéfir", "calorias_100g": 60, "proteinas_100g": 3.5,
                                                       "carbohidratos_100g": 4, "grasas_100g": 3})
    nombres = [a["nombre"] for a in client.get("/api/v1/alimentos/recientes", headers=cab).json()]
    assert nombres == ["Avena", "Plátano", "Kéfir"]


def test_cada_plan_automatico_puede_tener_sus_pasos():
    cab = _cab("planes_pasos_propios")
    client.put("/api/v1/perfil", headers=cab, json={
        "edad": 30, "peso_kg": 80, "altura_cm": 180, "genero": "hombre", "nivel_actividad": "moderado",
        "objetivo": "mantenimiento", "pasos_diarios": 10000})
    cero = {"calorias_objetivo": 1, "proteinas_objetivo": 0, "carbohidratos_objetivo": 0, "grasas_objetivo": 0}
    entreno = client.post("/api/v1/planes", headers=cab, json={**cero, "nombre": "Entreno", "modo": "mifflin_st_jeor", "pasos_diarios": 4000}).json()
    descanso = client.post("/api/v1/planes", headers=cab, json={**cero, "nombre": "Descanso", "modo": "mifflin_st_jeor"}).json()
    assert entreno["pasos_diarios"] == 4000 and descanso["pasos_diarios"] is None
    # 6000 pasos menos x 0,0004 x 80 kg = 192 kcal menos
    assert round(descanso["calorias_objetivo"] - entreno["calorias_objetivo"]) == 192
    assert client.get("/api/v1/perfil/calculo?pasos=4000", headers=cab).json()["objetivos"]["calorias_objetivo"] == entreno["calorias_objetivo"]

    # Al cambiar el peso se recalculan los dos, cada uno con sus pasos
    client.put("/api/v1/perfil", headers=cab, json={"peso_kg": 90})
    planes = {p["nombre"]: p for p in client.get("/api/v1/planes", headers=cab).json()["planes"]}
    assert planes["Entreno"]["calorias_objetivo"] > entreno["calorias_objetivo"]
    assert round(planes["Descanso"]["calorias_objetivo"] - planes["Entreno"]["calorias_objetivo"]) == 216


def test_calendario_trae_la_meta_del_plan_de_cada_dia():
    cab = _cab("calendario_metas")
    from datetime import date
    mes = client.get(f"/api/v1/diario/calendario?mes={date.today():%Y-%m}", headers=cab).json()
    hoy = mes["dias"][-1]
    assert hoy["meta_calorias"] > 0 and hoy["meta_proteinas"] > 0 and hoy["plan"]
