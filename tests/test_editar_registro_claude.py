"""Conector de Claude: cambiar la cantidad (o la comida) de algo ya apuntado en el Diario, sin líneas aparte."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import mcp_service
from app.services.mcp_service import ErrorHerramienta
from tests.usuarios import crear_usuario

client = TestClient(app)
FECHA = "2026-12-01"


def _usuario(nombre):
    cab = {"Authorization": f"Bearer {crear_usuario(nombre)}"}
    plan = client.get("/api/v1/planes", headers=cab).json()["planes"][0]
    client.put(f"/api/v1/planes/{plan['id']}", headers=cab, json={
        "nombre": plan["nombre"], "calorias_objetivo": 2200, "proteinas_objetivo": 160, "carbohidratos_objetivo": 210,
        "grasas_objetivo": 70, "comidas": ["Pre-Entreno", "Comida", "Merienda", "Cena"]})
    return cab, client.get("/api/v1/auth/me", headers=cab).json()["id"]


def _apuntar(uid, item, comida="Pre-Entreno"):
    return mcp_service.registrar_alimentos(uid, {"fecha": FECHA, "comida": comida, "alimentos": [item]})["registrados"][0]


def _registros(cab):
    return client.get(f"/api/v1/diario/resumen?fecha={FECHA}", headers=cab).json()["registros"]


def test_sumar_un_gramo_de_miel_edita_la_misma_linea_con_opcionales():
    cab, uid = _usuario("editar_cantidad_claude_miel")
    miel = _apuntar(uid, {"nombre": "Miel", "gramos": 12, "calorias_100g": 300, "proteinas_100g": 0.5,
                          "carbohidratos_100g": 80, "grasas_100g": 0, "azucares_100g": 80, "fibra_100g": 0.5})
    assert (miel["calorias"], miel["azucares"]) == (36, 9.6)

    # "Añádeme 1 gramo de miel más"
    res = mcp_service.llamar_herramienta(uid, "editar_registro", {"registro_id": miel["id"], "sumar_gramos": 1})
    assert not res.get("isError")
    ahora = res["structuredContent"]["ahora"]
    assert (ahora["id"], ahora["gramos"], ahora["calorias"], ahora["carbohidratos"]) == (miel["id"], 13, 39, 10.4)
    assert (ahora["azucares"], ahora["fibra"], ahora["comida"]) == (10.4, 0.1, "Pre-Entreno")
    assert res["structuredContent"]["antes"]["gramos"] == 12

    # Sigue siendo una sola línea en el Diario, y el día suma lo nuevo
    registros = _registros(cab)
    assert [(r["nombre"], r["gramos"], r["calorias"]) for r in registros] == [("Miel", 13, 39)]
    assert res["structuredContent"]["dia"]["consumido"]["calorias"] == 39

    # Total en gramos y restar
    assert mcp_service.editar_registro(uid, {"registro_id": miel["id"], "gramos": 20})["ahora"]["calorias"] == 60
    assert mcp_service.editar_registro(uid, {"registro_id": miel["id"], "sumar_gramos": -10})["ahora"]["gramos"] == 10


def test_unidades_y_mover_de_comida():
    cab, uid = _usuario("editar_cantidad_claude_huevos")
    huevos = _apuntar(uid, {"nombre": "Huevo", "unidad": "huevo", "unidades": 2, "calorias": 140, "proteinas": 12,
                            "carbohidratos": 1, "grasas": 10, "saturadas": 3}, comida="Comida")
    res = mcp_service.editar_registro(uid, {"registro_id": huevos["id"], "sumar_unidades": 1, "comida": "cena"})
    ahora = res["ahora"]
    assert (ahora["unidades"], ahora["calorias"], ahora["proteinas"], ahora["saturadas"], ahora["comida"]) == \
        (3, 210, 18, 4.5, "Cena")
    # Solo mover, sin cambiar la cantidad
    ahora = mcp_service.editar_registro(uid, {"registro_id": huevos["id"], "comida": "Merienda"})["ahora"]
    assert (ahora["unidades"], ahora["calorias"], ahora["comida"]) == (3, 210, "Merienda")
    assert len(_registros(cab)) == 1


def test_plato_con_ingredientes_se_escala_entero():
    cab, uid = _usuario("editar_cantidad_claude_plato")
    mcp_service.crear_plato(uid, {"nombre": "Yogur con avena", "ingredientes": [
        {"nombre": "Yogur natural", "gramos": 125, "calorias_100g": 60, "proteinas_100g": 4,
         "carbohidratos_100g": 5, "grasas_100g": 3},
        {"nombre": "Copos de avena", "gramos": 40, "calorias_100g": 370, "proteinas_100g": 13,
         "carbohidratos_100g": 60, "grasas_100g": 7},
    ]})
    plato = _apuntar(uid, {"nombre": "Yogur con avena"})
    ahora = mcp_service.editar_registro(uid, {"registro_id": plato["id"], "multiplicar": 2})["ahora"]
    assert ahora["calorias"] == round(2 * plato["calorias"], 1) and ahora["gramos"] == 330
    assert {i["nombre"]: i["gramos"] for i in ahora["ingredientes"]} == {"Yogur natural": 250, "Copos de avena": 80}
    # El plato guardado no cambia
    assert client.get("/api/v1/recetas", headers=cab).json()[0]["calorias_totales"] == plato["calorias"]


def test_errores_no_cambian_nada():
    cab, uid = _usuario("editar_cantidad_claude_errores")
    _, otro = _usuario("editar_cantidad_claude_otro")
    arroz = _apuntar(uid, {"nombre": "Arroz", "gramos": 100, "calorias_100g": 130, "proteinas_100g": 2.7,
                           "carbohidratos_100g": 28, "grasas_100g": 0.3})
    with pytest.raises(ErrorHerramienta, match="No hay ningún registro"):
        mcp_service.editar_registro(otro, {"registro_id": arroz["id"], "gramos": 50})
    with pytest.raises(ErrorHerramienta, match="solo una forma"):
        mcp_service.editar_registro(uid, {"registro_id": arroz["id"], "gramos": 50, "sumar_gramos": 5})
    with pytest.raises(ErrorHerramienta, match="no va por unidades"):
        mcp_service.editar_registro(uid, {"registro_id": arroz["id"], "unidades": 2})
    with pytest.raises(ErrorHerramienta, match="eliminar_registro"):
        mcp_service.editar_registro(uid, {"registro_id": arroz["id"], "sumar_gramos": -100})
    with pytest.raises(ErrorHerramienta, match="no es una comida"):
        mcp_service.editar_registro(uid, {"registro_id": arroz["id"], "comida": "Brunch"})
    with pytest.raises(ErrorHerramienta, match="nada que cambiar"):
        mcp_service.editar_registro(uid, {"registro_id": arroz["id"]})
    assert [(r["gramos"], r["calorias"], r["comida"]) for r in _registros(cab)] == [(100, 130, "Pre-Entreno")]


def test_las_descripciones_piden_editar_en_vez_de_otra_linea():
    assert "editar_registro" in mcp_service.INSTRUCCIONES
    assert "editar_registro" in mcp_service.HERRAMIENTAS["registrar_alimentos"]["descripcion"]
    assert "editar_registro" in mcp_service.HERRAMIENTAS["eliminar_registro"]["descripcion"]
    props = mcp_service.HERRAMIENTAS["editar_registro"]["esquema"]["properties"]
    assert {"registro_id", "gramos", "sumar_gramos", "unidades", "sumar_unidades", "multiplicar", "comida"} <= set(props)
