"""Grasas saturadas, azúcares y fibra: opcionales al añadir un alimento (despensa, Diario y Claude)."""
import sqlite3

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.main import app
from app.services import mcp_service
from tests.usuarios import crear_usuario

client = TestClient(app)


def _usuario(nombre):
    cab = {"Authorization": f"Bearer {crear_usuario(nombre)}"}
    uid = client.get("/api/v1/auth/me", headers=cab).json()["id"]
    return cab, uid


def _despensa(cab, nombre):
    return next((a for a in client.get("/api/v1/despensa", headers=cab).json() if a["nombre"] == nombre), None)


def test_despensa_guarda_los_opcionales_y_sin_ellos_quedan_vacios():
    cab, _ = _usuario("extras_despensa")
    galleta = client.post("/api/v1/despensa", headers=cab, json={
        "nombre": "Galleta integral", "calorias_100g": 450, "proteinas_100g": 7, "carbohidratos_100g": 65, "grasas_100g": 18,
        "saturadas_100g": 8, "azucares_100g": 22, "fibra_100g": 6,
        "unidad": "galleta", "gramos_unidad": 10}).json()
    assert (galleta["saturadas_100g"], galleta["azucares_100g"], galleta["fibra_100g"]) == (8, 22, 6)
    # Por unidad salen solos con el peso de la unidad
    assert (galleta["saturadas_unidad"], galleta["azucares_unidad"], galleta["fibra_unidad"]) == (0.8, 2.2, 0.6)

    arroz = client.post("/api/v1/despensa", headers=cab, json={
        "nombre": "Arroz", "calorias_100g": 130, "proteinas_100g": 2.7, "carbohidratos_100g": 28, "grasas_100g": 0.3}).json()
    assert arroz["saturadas_100g"] is None and arroz["azucares_100g"] is None and arroz["fibra_100g"] is None

    # Solo uno de los tres; editar sin ellos los vacía
    r = client.put(f"/api/v1/despensa/{arroz['id']}", headers=cab, json={
        "nombre": "Arroz", "calorias_100g": 130, "proteinas_100g": 2.7, "carbohidratos_100g": 28, "grasas_100g": 0.3,
        "fibra_100g": 0.4}).json()
    assert r["fibra_100g"] == 0.4 and r["azucares_100g"] is None
    assert client.post("/api/v1/despensa", headers=cab, json={"nombre": "Malo", "fibra_100g": -1}).status_code == 422

    # El buscador del «+» los devuelve
    encontrado = next(a for a in client.get("/api/v1/alimentos/buscar?q=galleta", headers=cab).json() if a["nombre"] == "Galleta integral")
    assert encontrado["azucares_100g"] == 22 and encontrado["azucares_unidad"] == 2.2


def test_diario_guarda_los_opcionales_llena_la_despensa_y_escala_al_editar():
    cab, _ = _usuario("extras_diario")
    reg = client.post("/api/v1/diario/consumo", headers=cab, json={
        "nombre": "Yogur de fresa", "calorias": 200, "proteinas": 8, "carbohidratos": 30, "grasas": 5,
        "saturadas": 3, "azucares": 24, "fibra": 1, "gramos": 200, "origen": "propio"}).json()
    assert (reg["saturadas"], reg["azucares"], reg["fibra"]) == (3, 24, 1)
    yogur = _despensa(cab, "Yogur de fresa")
    assert (yogur["saturadas_100g"], yogur["azucares_100g"], yogur["fibra_100g"]) == (1.5, 12, 0.5)

    # Corregir la cantidad sin mandarlos: se escalan con su macro (la mitad)
    r = client.put(f"/api/v1/diario/consumo/{reg['id']}", headers=cab, json={
        "nombre": "Yogur de fresa", "calorias": 100, "proteinas": 4, "carbohidratos": 15, "grasas": 2.5, "gramos": 100}).json()
    assert (r["saturadas"], r["azucares"], r["fibra"]) == (1.5, 12, 0.5)
    # Mandándolos, se guardan tal cual
    r = client.put(f"/api/v1/diario/consumo/{reg['id']}", headers=cab, json={
        "nombre": "Yogur de fresa", "calorias": 100, "proteinas": 4, "carbohidratos": 15, "grasas": 2.5, "gramos": 100,
        "azucares": 10}).json()
    assert r["azucares"] == 10 and r["saturadas"] == 1.5
    registros = client.get("/api/v1/diario/resumen", headers=cab).json()["registros"]
    assert next(x for x in registros if x["id"] == reg["id"])["azucares"] == 10

    # Un alimento sin ellos sigue igual que antes
    sin = client.post("/api/v1/diario/consumo", headers=cab, json={
        "nombre": "Pollo", "calorias": 165, "proteinas": 31, "carbohidratos": 0, "grasas": 3.6, "gramos": 100, "origen": "propio"}).json()
    assert sin["saturadas"] is None and sin["azucares"] is None and sin["fibra"] is None
    assert _despensa(cab, "Pollo")["fibra_100g"] is None


def test_claude_pasa_y_recibe_los_opcionales():
    cab, uid = _usuario("extras_claude")
    res = mcp_service.guardar_en_despensa(uid, {"alimentos": [
        {"nombre": "Avena", "calorias_100g": 380, "proteinas_100g": 13, "carbohidratos_100g": 60, "grasas_100g": 7,
         "saturadas_100g": 1.2, "fibra_100g": 10}]})
    assert res["guardados"][0]["por_100g"]["fibra"] == 10 and "azucares" not in res["guardados"][0]["por_100g"]

    # De la despensa: se escalan con los gramos
    res = mcp_service.registrar_alimentos(uid, {"alimentos": [{"nombre": "Avena", "gramos": 50}]})
    avena = res["registrados"][0]
    assert avena["fibra"] == 5 and avena["saturadas"] == 0.6 and "azucares" not in avena

    # Con valores por 100 g o totales que da Claude
    res = mcp_service.registrar_alimentos(uid, {"alimentos": [
        {"nombre": "Zumo", "gramos": 250, "calorias_100g": 45, "proteinas_100g": 0.5, "carbohidratos_100g": 10,
         "grasas_100g": 0.1, "azucares_100g": 9},
        {"nombre": "Donut", "calorias": 250, "proteinas": 4, "carbohidratos": 30, "grasas": 13, "saturadas": 6, "azucares": 12}]})
    zumo, donut = res["registrados"]
    assert zumo["azucares"] == 22.5 and donut["saturadas"] == 6 and donut["azucares"] == 12

    buscado = mcp_service.buscar_alimento(uid, {"texto": "avena"})["resultados"]
    assert next(a for a in buscado if a["nombre"] == "Avena")["fibra"] == 10

    esquema = mcp_service.HERRAMIENTAS["registrar_alimentos"]["esquema"]["properties"]["alimentos"]["items"]["properties"]
    assert {"saturadas", "azucares", "fibra", "fibra_100g"} <= set(esquema)


def test_migracion_anade_las_columnas_opcionales(tmp_path):
    from app.db import migrations
    from app.db.models import Base
    ruta = tmp_path / "vieja.db"
    motor = create_engine(f"sqlite:///{ruta}")
    Base.metadata.create_all(motor)
    nuevas = {"registros_consumo": ["saturadas", "azucares", "fibra"],
              "pantry": ["saturadas_100g", "azucares_100g", "fibra_100g", "saturadas_unidad", "azucares_unidad", "fibra_unidad"]}
    con = sqlite3.connect(ruta)
    for tabla, columnas in nuevas.items():
        for col in columnas:
            con.execute(f"ALTER TABLE {tabla} DROP COLUMN {col}")
    con.execute("INSERT INTO pantry (id, nombre) VALUES ('a1', 'Arroz')")
    con.commit()
    con.close()

    migrations.aplicar_migraciones(motor)
    con = sqlite3.connect(ruta)
    for tabla, columnas in nuevas.items():
        assert set(columnas) <= {c[1] for c in con.execute(f"PRAGMA table_info({tabla})")}
    assert con.execute("SELECT nombre, fibra_100g FROM pantry").fetchall() == [("Arroz", None)]
    con.close()


def test_sin_etiqueta_de_version_en_la_cabecera():
    html = client.get("/").text
    assert "v1.2" not in html
