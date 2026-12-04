"""Conector de Claude: crear, ver, editar y borrar platos (recetas) desde la conversación."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import mcp_service
from app.services.mcp_service import ErrorHerramienta
from tests.usuarios import crear_usuario

client = TestClient(app)


def _usuario(nombre):
    cab = {"Authorization": f"Bearer {crear_usuario(nombre)}"}
    return cab, client.get("/api/v1/auth/me", headers=cab).json()["id"]


def _ing(plato, nombre):
    return next(i for i in plato["ingredientes"] if i["nombre"] == nombre)


def test_crear_plato_con_ingredientes_suma_macros_y_guarda_nuevos_en_despensa():
    cab, uid = _usuario("platos_claude_crear")
    res = mcp_service.crear_plato(uid, {"nombre": "Ñoquis con pollo y tomate", "ingredientes": [
        {"nombre": "Ñoquis de patata", "gramos": 200, "calorias_100g": 150, "proteinas_100g": 4,
         "carbohidratos_100g": 32, "grasas_100g": 0.5, "fibra_100g": 2},
        {"nombre": "pechuga de pollo a la plancha", "gramos": 150},
        {"nombre": "Tomate triturado", "gramos": 100},
        {"nombre": "Aceite de oliva", "unidades": 1},
    ], "pasos": ["Cocer los ñoquis 3 min", "Saltear el pollo"]})
    plato = res["creado"]
    assert plato["nombre"] == "Ñoquis con pollo y tomate" and plato["con_ingredientes"]
    assert _ing(plato, "Ñoquis de patata")["calorias"] == 300
    assert _ing(plato, "Pechuga de pollo a la plancha")["gramos"] == 150
    aceite = _ing(plato, "Aceite de oliva")
    assert (aceite["unidad"], aceite["unidades"], aceite["gramos"]) == ("cucharada", 1, 10)
    esperado = round(300 + 247.5 + 32 + 88.4, 1)
    assert plato["por_racion"]["calorias"] == esperado
    # Lo nuevo queda en la despensa (con su fibra); lo de la base también, como al apuntarlo
    assert "Ñoquis de patata" in res["guardados_en_despensa"]
    despensa = {a["nombre"]: a for a in client.get("/api/v1/despensa", headers=cab).json()}
    assert despensa["Ñoquis de patata"]["calorias_100g"] == 150 and despensa["Ñoquis de patata"]["fibra_100g"] == 2

    # Se ve en la pestaña Platos de la app, con sus pasos, y no se ha apuntado nada en el Diario
    recetas = client.get("/api/v1/recetas", headers=cab).json()
    assert [(r["nombre"], r["calorias_totales"], r["pasos"][0]) for r in recetas] == [
        ("Ñoquis con pollo y tomate", esperado, "Cocer los ñoquis 3 min")]
    assert client.get("/api/v1/diario/resumen", headers=cab).json()["registros"] == []

    # Mismo nombre (sin tildes ni mayúsculas): no se duplica
    with pytest.raises(ErrorHerramienta, match="editar_plato"):
        mcp_service.crear_plato(uid, {"nombre": "noquis con POLLO y tomate", "macros": {"calorias": 1}})
    # Y luego se apunta por su nombre en el Diario
    reg = mcp_service.registrar_alimentos(uid, {"alimentos": [{"nombre": "Ñoquis con pollo y tomate"}]})
    assert reg["registrados"][0]["calorias"] == esperado


def test_crear_plato_por_raciones_y_con_macros_a_mano():
    _, uid = _usuario("platos_claude_raciones")
    plato = mcp_service.crear_plato(uid, {"nombre": "Tortilla", "raciones": 2, "ingredientes": [
        {"nombre": "Huevo", "unidades": 4}, {"nombre": "Aceite de oliva", "gramos": 20}]})["creado"]
    huevo = _ing(plato, "Huevo")
    assert (huevo["unidades"], huevo["gramos"]) == (2, 120)
    assert _ing(plato, "Aceite de oliva")["gramos"] == 10

    # Tres de cuatro valores: se calcula el que falta (kcal = 4P + 4C + 9G)
    manual = mcp_service.crear_plato(uid, {"nombre": "Bocadillo del bar",
                                           "macros": {"proteinas": 25, "carbohidratos": 60, "grasas": 20}})["creado"]
    assert manual["por_racion"] == {"calorias": 520, "proteinas": 25, "carbohidratos": 60, "grasas": 20}
    assert not manual["con_ingredientes"]
    grasas = mcp_service.crear_plato(uid, {"nombre": "Wrap", "macros": {"calorias": 500, "proteinas": 30, "carbohidratos": 50}})["creado"]
    assert grasas["por_racion"]["grasas"] == 20  # (500 - 120 - 200) / 9

    with pytest.raises(ErrorHerramienta, match="tres de los cuatro"):
        mcp_service.crear_plato(uid, {"nombre": "X", "macros": {"calorias": 500}})
    with pytest.raises(ErrorHerramienta, match="ingredientes"):
        mcp_service.crear_plato(uid, {"nombre": "Vacío"})
    # Un ingrediente que no existe: no se crea nada y el error dice qué pasar
    with pytest.raises(ErrorHerramienta, match="por 100 g"):
        mcp_service.crear_plato(uid, {"nombre": "Raro", "ingredientes": [{"nombre": "Zzqx inexistente", "gramos": 50}]})
    assert {p["nombre"] for p in mcp_service.ver_platos(uid, {})["platos"]} == {"Tortilla", "Bocadillo del bar", "Wrap"}
    assert [p["nombre"] for p in mcp_service.ver_platos(uid, {"texto": "torti"})["platos"]] == ["Tortilla"]


def test_editar_plato_nombre_cantidades_anadir_y_quitar():
    _, uid = _usuario("platos_claude_editar")
    mcp_service.crear_plato(uid, {"nombre": "Pollo con arroz", "ingredientes": [
        {"nombre": "Pechuga de pollo a la plancha", "gramos": 150}, {"nombre": "Arroz blanco cocido", "gramos": 200},
        {"nombre": "Huevo", "unidades": 1}]})

    # Cambiar cantidades (macros en proporción), añadir uno nuevo y quitar otro, por nombre aproximado
    res = mcp_service.editar_plato(uid, {"plato": "pollo con arroz", "nuevo_nombre": "Pollo con arroz y aceite",
                                         "cambiar": [{"nombre": "arroz", "gramos": 100}, {"nombre": "Huevo", "unidades": 2}],
                                         "anadir": [{"nombre": "Aceite de oliva", "gramos": 10}],
                                         "quitar": ["pechuga"]})
    plato = res["actualizado"]
    assert plato["nombre"] == "Pollo con arroz y aceite"
    assert {i["nombre"] for i in plato["ingredientes"]} == {"Arroz blanco cocido", "Huevo", "Aceite de oliva"}
    arroz, huevo = _ing(plato, "Arroz blanco cocido"), _ing(plato, "Huevo")
    assert (arroz["gramos"], arroz["calorias"]) == (100, 130)
    assert (huevo["unidades"], huevo["gramos"], huevo["calorias"]) == (2, 120, 171.6)
    assert plato["por_racion"]["calorias"] == round(130 + 171.6 + 88.4, 1)

    # Añadir uno que ya tiene lo sustituye; sustituir la lista entera
    plato = mcp_service.editar_plato(uid, {"plato": plato["id"], "anadir": [{"nombre": "Aceite de oliva", "gramos": 5}]})["actualizado"]
    assert _ing(plato, "Aceite de oliva")["gramos"] == 5 and len(plato["ingredientes"]) == 3
    plato = mcp_service.editar_plato(uid, {"plato": plato["id"], "ingredientes": [{"nombre": "Arroz blanco cocido", "gramos": 300}],
                                           "descripcion": "Solo arroz"})["actualizado"]
    assert plato["por_racion"]["calorias"] == 390 and plato["descripcion"] == "Solo arroz"

    # Errores: no cambia nada
    for args, error in (({"plato": plato["id"], "quitar": ["Lentejas"]}, "no tiene el ingrediente"),
                        ({"plato": plato["id"], "cambiar": [{"nombre": "arroz", "unidades": 2}]}, "gramos"),
                        ({"plato": plato["id"], "quitar": ["arroz"]}, "macros"),
                        ({"plato": "Plato que no existe"}, "ver_platos")):
        with pytest.raises(ErrorHerramienta, match=error):
            mcp_service.editar_plato(uid, args)
    assert mcp_service.ver_platos(uid, {})["platos"][0]["por_racion"]["calorias"] == 390

    # Pasarlo a macros a mano y solo renombrar después conserva los macros
    plato = mcp_service.editar_plato(uid, {"plato": plato["id"], "macros": {"calorias": 400, "proteinas": 10, "carbohidratos": 80}})["actualizado"]
    assert "ingredientes" not in plato and plato["por_racion"]["grasas"] == round(40 / 9, 1)
    plato = mcp_service.editar_plato(uid, {"plato": plato["id"], "nuevo_nombre": "Arroz"})["actualizado"]
    assert (plato["nombre"], plato["por_racion"]["calorias"]) == ("Arroz", 400)


def test_platos_por_mcp_solo_del_usuario_y_borrar():
    _, uid = _usuario("platos_claude_a")
    _, otro = _usuario("platos_claude_b")
    plato = mcp_service.crear_plato(uid, {"nombre": "Ensalada", "macros": {"calorias": 200, "proteinas": 5, "carbohidratos": 10, "grasas": 15}})["creado"]
    assert mcp_service.ver_platos(otro, {})["platos"] == []
    with pytest.raises(ErrorHerramienta):
        mcp_service.editar_plato(otro, {"plato": plato["id"], "nuevo_nombre": "Mía"})
    with pytest.raises(ErrorHerramienta):
        mcp_service.eliminar_plato(otro, {"plato": "Ensalada"})

    resultado = mcp_service.llamar_herramienta(uid, "eliminar_plato", {"plato": "ensalada"})
    assert resultado["structuredContent"]["eliminado"]["nombre"] == "Ensalada"
    assert mcp_service.ver_platos(uid, {})["platos"] == []
    # Un error llega a Claude como isError
    error = mcp_service.llamar_herramienta(uid, "crear_plato", {"nombre": ""})
    assert error["isError"] is True
