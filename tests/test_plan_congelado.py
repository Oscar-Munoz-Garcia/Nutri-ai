"""Editar un plan no cambia las metas de los días ya pasados: se quedan con el plan con el que se vivieron,
salvo que se cambie a mano el plan de ese día."""
import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import app
from tests.usuarios import crear_usuario

client = TestClient(app)

HOY = date.today()
AYER = (HOY - timedelta(days=1)).isoformat()
HACE_3 = (HOY - timedelta(days=3)).isoformat()


def _cab():
    return {"Authorization": f"Bearer {crear_usuario(f'congelado_{uuid.uuid4().hex[:8]}')}"}


def _plan(nombre, kcal, prot=150.0):
    return {"nombre": nombre, "calorias_objetivo": kcal, "proteinas_objetivo": prot,
            "carbohidratos_objetivo": 250.0, "grasas_objetivo": 70.0}


def _comer(cab, fecha, kcal=2000):
    res = client.post(f"/api/v1/diario/consumo?fecha={fecha}", headers=cab,
                      json={"nombre": "Comida", "calorias": kcal, "proteinas": 150, "carbohidratos": 200, "grasas": 60})
    assert res.status_code == 200


def _meta(cab, fecha=None):
    params = {"fecha": fecha} if fecha else {}
    return client.get("/api/v1/diario/resumen", headers=cab, params=params).json()["objetivos"]["calorias_objetivo"]


def _principal(cab):
    return client.get("/api/v1/planes", headers=cab).json()["planes"][0]


def test_editar_el_plan_principal_no_cambia_los_dias_pasados():
    cab = _cab()
    principal = _principal(cab)
    client.put(f"/api/v1/planes/{principal['id']}", headers=cab, json=_plan("Plan principal", 2000))
    _comer(cab, HACE_3)
    _comer(cab, AYER)

    client.put(f"/api/v1/planes/{principal['id']}", headers=cab, json=_plan("Plan principal", 1800))

    # Ayer y hace 3 días siguen en 2000 (también los días sin nada apuntado entre medias)
    assert _meta(cab, AYER) == 2000
    assert _meta(cab, HACE_3) == 2000
    assert _meta(cab, (HOY - timedelta(days=2)).isoformat()) == 2000
    # Hoy y los días siguientes usan el plan nuevo
    assert _meta(cab) == 1800
    assert _meta(cab, (HOY + timedelta(days=1)).isoformat()) == 1800
    # La semana del calendario también enseña lo que había ese día
    semana = client.get("/api/v1/planes/calendario", headers=cab, params={"fecha": AYER}).json()
    assert next(d for d in semana if d["fecha"] == AYER)["calorias_objetivo"] == 2000

    # Un segundo cambio tampoco toca los días que ya estaban guardados
    client.put(f"/api/v1/planes/{principal['id']}", headers=cab, json=_plan("Plan principal", 2500))
    assert _meta(cab, AYER) == 2000
    assert _meta(cab) == 2500


def test_cambiar_el_perfil_no_cambia_los_dias_pasados():
    cab = _cab()
    client.put("/api/v1/perfil", headers=cab, json={"modo_objetivo": "manual_calorias", "calorias_totales": 2000})
    _comer(cab, AYER)
    client.put("/api/v1/perfil", headers=cab, json={"modo_objetivo": "manual_calorias", "calorias_totales": 1800})
    assert _meta(cab, AYER) == 2000
    assert _meta(cab) == 1800


def test_semana_tipo_y_borrar_plan_no_cambian_los_dias_pasados():
    cab = _cab()
    principal = _principal(cab)
    entreno = client.post("/api/v1/planes", headers=cab, json=_plan("Entrenamiento", 2300)).json()
    client.put("/api/v1/planes/semana", headers=cab, json={"semana": [entreno["id"]] * 7})
    _comer(cab, AYER)

    client.put("/api/v1/planes/semana", headers=cab, json={"semana": [principal["id"]] * 7})
    resumen = client.get("/api/v1/diario/resumen", headers=cab, params={"fecha": AYER}).json()
    assert resumen["plan"]["nombre"] == "Entrenamiento" and resumen["objetivos"]["calorias_objetivo"] == 2300

    client.delete(f"/api/v1/planes/{entreno['id']}", headers=cab)
    resumen = client.get("/api/v1/diario/resumen", headers=cab, params={"fecha": AYER}).json()
    assert resumen["plan"]["nombre"] == "Entrenamiento" and resumen["objetivos"]["calorias_objetivo"] == 2300


def test_cambiar_a_mano_un_dia_pasado_usa_el_plan_actual():
    cab = _cab()
    principal = _principal(cab)
    client.put(f"/api/v1/planes/{principal['id']}", headers=cab, json=_plan("Plan principal", 2000))
    descanso = client.post("/api/v1/planes", headers=cab, json=_plan("Descanso", 1700)).json()
    _comer(cab, AYER)
    client.put(f"/api/v1/planes/{principal['id']}", headers=cab, json=_plan("Plan principal", 1800))
    assert _meta(cab, AYER) == 2000

    # Elegir otro plan ese día lo aplica con sus valores de ahora
    client.put(f"/api/v1/planes/calendario/{AYER}", headers=cab, json={"plan_id": descanso["id"]})
    assert _meta(cab, AYER) == 1700
    # Y volver al principal le pone el principal de ahora (1800)
    client.put(f"/api/v1/planes/calendario/{AYER}", headers=cab, json={"plan_id": principal["id"]})
    assert _meta(cab, AYER) == 1800
    # Lo elegido a mano también se queda aunque luego se edite el plan
    client.put(f"/api/v1/planes/{principal['id']}", headers=cab, json=_plan("Plan principal", 2200))
    assert _meta(cab, AYER) == 1800
    assert _meta(cab) == 2200


def test_dia_pasado_sin_comidas_y_usuario_nuevo_no_falla():
    cab = _cab()
    principal = _principal(cab)
    # Sin nada apuntado no hay días que guardar: editar el plan funciona igual
    res = client.put(f"/api/v1/planes/{principal['id']}", headers=cab, json=_plan("Plan principal", 1900))
    assert res.status_code == 200
    assert _meta(cab, AYER) == 1900
