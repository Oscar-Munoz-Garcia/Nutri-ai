"""Engranaje del Historial del día: cambiar las comidas de una fecha sin tocar el plan."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import mcp_service
from tests.usuarios import crear_usuario

client = TestClient(app)
FECHA = "2026-11-30"


def _usuario(nombre):
    cab = {"Authorization": f"Bearer {crear_usuario(nombre)}"}
    plan = client.get("/api/v1/planes", headers=cab).json()["planes"][0]
    client.put(f"/api/v1/planes/{plan['id']}", headers=cab, json={
        "nombre": plan["nombre"], "calorias_objetivo": 2200, "proteinas_objetivo": 160, "carbohidratos_objetivo": 210,
        "grasas_objetivo": 70, "comidas": ["Pre-entreno", "Comida", "Merienda", "Cena"]})
    return cab


def _apuntar(cab, comida, nombre="Avena", fecha=FECHA):
    res = client.post(f"/api/v1/diario/consumo?fecha={fecha}", headers=cab, json={
        "nombre": nombre, "calorias": 150, "proteinas": 5, "carbohidratos": 27, "grasas": 3, "gramos": 40, "comida": comida})
    assert res.status_code == 200


def _guardar(cab, comidas, fecha=FECHA):
    cuerpo = {"comidas": [{"nombre": c[0], "original": c[1]} if isinstance(c, tuple) else {"nombre": c} for c in comidas]}
    return client.put(f"/api/v1/diario/comidas?fecha={fecha}", headers=cab, json=cuerpo)


def test_anadir_y_renombrar_solo_ese_dia_mueve_los_alimentos():
    cab = _usuario("comidas_dia_renombrar")
    _apuntar(cab, "Pre-entreno")

    dia = client.get(f"/api/v1/diario/comidas?fecha={FECHA}", headers=cab).json()
    assert dia["comidas"] == ["Pre-entreno", "Comida", "Merienda", "Cena"] and not dia["editadas"]
    assert dia["alimentos"]["Pre-entreno"] == 1

    # Hoy el pre-entreno fue desayuno y hubo una quinta comida
    res = _guardar(cab, [("Desayuno", "Pre-entreno"), ("Comida", "Comida"), ("Merienda", "Merienda"),
                         ("Cena", "Cena"), "Recena"])
    assert res.status_code == 200
    assert res.json()["editadas"] and res.json()["alimentos"]["Desayuno"] == 1

    resumen = client.get(f"/api/v1/diario/resumen?fecha={FECHA}", headers=cab).json()
    assert resumen["plan"]["comidas"] == ["Desayuno", "Comida", "Merienda", "Cena", "Recena"]
    assert resumen["plan"]["comidas_plan"] == ["Pre-entreno", "Comida", "Merienda", "Cena"]
    assert resumen["plan"]["comidas_editadas"] is True
    assert [r["comida"] for r in resumen["registros"]] == ["Desayuno"]

    # El plan y los demás días no cambian
    otro = client.get("/api/v1/diario/resumen?fecha=2026-12-01", headers=cab).json()
    assert otro["plan"]["comidas"] == ["Pre-entreno", "Comida", "Merienda", "Cena"] and not otro["plan"]["comidas_editadas"]
    assert client.get("/api/v1/planes", headers=cab).json()["planes"][0]["comidas"] == ["Pre-entreno", "Comida", "Merienda", "Cena"]


def test_no_deja_quitar_una_comida_con_alimentos():
    cab = _usuario("comidas_dia_quitar")
    _apuntar(cab, "Merienda")
    _apuntar(cab, "merienda", "Yogur")

    res = _guardar(cab, [("Pre-entreno", "Pre-entreno"), ("Comida", "Comida"), ("Cena", "Cena")])
    assert res.status_code == 409
    assert "Merienda" in res.json()["detail"] and "2 alimentos" in res.json()["detail"]
    assert client.get(f"/api/v1/diario/comidas?fecha={FECHA}", headers=cab).json()["editadas"] is False

    # Una comida vacía sí se puede quitar
    res = _guardar(cab, [("Comida", "Comida"), ("Merienda", "Merienda"), ("Cena", "Cena")])
    assert res.status_code == 200 and res.json()["comidas"] == ["Comida", "Merienda", "Cena"]


def test_nombres_repetidos_y_volver_al_plan():
    cab = _usuario("comidas_dia_plan")
    assert _guardar(cab, ["Comida", "comida "]).status_code == 422
    assert _guardar(cab, []).status_code == 422
    assert _guardar(cab, [f"C{i}" for i in range(9)]).status_code == 422

    assert _guardar(cab, [("Desayuno", "Pre-entreno"), ("Comida", "Comida"), ("Cena", "Cena")]).json()["editadas"]
    # Dejarlas igual que el plan quita la edición: el día vuelve a seguir al plan
    vuelta = _guardar(cab, [("Pre-entreno", "Desayuno"), ("Comida", "Comida"), "Merienda", ("Cena", "Cena")]).json()
    assert vuelta["comidas"] == ["Pre-entreno", "Comida", "Merienda", "Cena"] and not vuelta["editadas"]


def test_intercambiar_nombres_mueve_cada_alimento_a_su_comida():
    cab = _usuario("comidas_dia_cambio")
    _apuntar(cab, "Comida", "Arroz")
    _apuntar(cab, "Cena", "Tortilla")
    assert _guardar(cab, [("Pre-entreno", "Pre-entreno"), ("Cena", "Comida"), ("Merienda", "Merienda"),
                          ("Comida", "Cena")]).status_code == 200
    registros = client.get(f"/api/v1/diario/resumen?fecha={FECHA}", headers=cab).json()["registros"]
    assert {r["nombre"]: r["comida"] for r in registros} == {"Arroz": "Cena", "Tortilla": "Comida"}


def test_claude_apunta_en_las_comidas_editadas_del_dia():
    cab = _usuario("comidas_dia_claude")
    uid = client.get("/api/v1/auth/me", headers=cab).json()["id"]
    _guardar(cab, [("Desayuno", "Pre-entreno"), ("Comida", "Comida"), ("Merienda", "Merienda"), ("Cena", "Cena")])

    with pytest.raises(mcp_service.ErrorHerramienta, match="Desayuno"):
        mcp_service.registrar_alimentos(uid, {"fecha": FECHA, "comida": "Pre-entreno", "alimentos": [{"nombre": "Huevo", "unidades": 2}]})
    mcp_service.registrar_alimentos(uid, {"fecha": FECHA, "comida": "desayuno", "alimentos": [{"nombre": "Huevo", "unidades": 2}]})
    resumen = mcp_service.resumen_dia(uid, {"fecha": FECHA})
    assert resumen["comidas_del_plan"] == ["Desayuno", "Comida", "Merienda", "Cena"]
    assert len(resumen["registros_por_comida"]["Desayuno"]) == 1
