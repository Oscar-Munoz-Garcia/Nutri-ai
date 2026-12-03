"""Despensa con raciones por unidad, edición de registros, calendario mensual, pasos y métodos de los planes."""
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.main import app
from app.services import mcp_service
from app.services.mcp_service import ErrorHerramienta
from tests.usuarios import crear_usuario

client = TestClient(app)
# Los métodos automáticos calculan las metas: lo que se envíe en ellas se ignora
CERO = {"calorias_objetivo": 1, "proteinas_objetivo": 0, "carbohidratos_objetivo": 0, "grasas_objetivo": 0}


def _cab(token):
    return {"Authorization": f"Bearer {token}"}


def _usuario(nombre):
    cab = _cab(crear_usuario(nombre))
    uid = client.get("/api/v1/auth/me", headers=cab).json()["id"]
    return cab, uid


def _despensa(cab, nombre):
    return next((a for a in client.get("/api/v1/despensa", headers=cab).json() if a["nombre"] == nombre), None)


def test_lo_que_se_apunta_llena_la_despensa_por_100g_y_por_unidad():
    cab, _ = _usuario("despensa_auto")
    r = client.post("/api/v1/diario/consumo", headers=cab, json={
        "nombre": "Lomo de cerdo", "calorias": 300, "proteinas": 40, "carbohidratos": 0, "grasas": 15,
        "gramos": 200, "origen": "app"})
    assert r.status_code == 200 and r.json()["origen"] is None
    lomo = _despensa(cab, "Lomo de cerdo")
    assert lomo["calorias_100g"] == 150 and lomo["proteinas_100g"] == 20 and lomo["unidad"] is None

    client.post("/api/v1/diario/consumo", headers=cab, json={
        "nombre": "Huevo campero", "calorias": 180, "proteinas": 15, "carbohidratos": 1, "grasas": 12,
        "gramos": 130, "unidad": "huevo", "cantidad": 2, "origen": "app"})
    huevo = _despensa(cab, "Huevo campero")
    assert huevo["unidad"] == "huevo" and huevo["calorias_unidad"] == 90 and huevo["gramos_unidad"] == 65

    # Las recetas y lo apuntado sin origen no tocan la despensa
    client.post("/api/v1/diario/consumo", headers=cab, json={
        "nombre": "Lasaña casera", "calorias": 600, "proteinas": 30, "carbohidratos": 60, "grasas": 25, "origen": "receta"})
    client.post("/api/v1/diario/consumo", headers=cab, json={
        "nombre": "Galleta suelta", "calorias": 50, "proteinas": 1, "carbohidratos": 7, "grasas": 2, "gramos": 10})
    assert _despensa(cab, "Lasaña casera") is None and _despensa(cab, "Galleta suelta") is None


def test_editar_alimento_de_la_despensa_a_por_unidad():
    cab, _ = _usuario("despensa_editar")
    nuevo = client.post("/api/v1/despensa", headers=cab, json={
        "nombre": "Pan de molde", "calorias_100g": 260, "proteinas_100g": 9, "carbohidratos_100g": 48, "grasas_100g": 4}).json()
    r = client.put(f"/api/v1/despensa/{nuevo['id']}", headers=cab, json={
        "nombre": "Pan de molde", "calorias_100g": 260, "proteinas_100g": 9, "carbohidratos_100g": 48,
        "grasas_100g": 4, "unidad": "rebanada", "gramos_unidad": 25})
    assert r.status_code == 200
    pan = r.json()
    # Sin valores por unidad, salen del peso de la unidad
    assert pan["unidad"] == "rebanada" and pan["calorias_unidad"] == 65 and pan["proteinas_unidad"] == 2.2
    assert client.put("/api/v1/despensa/noexiste", headers=cab, json={"nombre": "x"}).status_code == 404
    otro, _ = _usuario("despensa_editar_otro")
    assert client.put(f"/api/v1/despensa/{nuevo['id']}", headers=otro, json={"nombre": "x"}).status_code == 404


def test_buscar_no_repite_un_alimento_base_que_ya_esta_en_la_despensa():
    cab, _ = _usuario("despensa_buscar")
    client.post("/api/v1/despensa", headers=cab, json={
        "nombre": "Huevo", "calorias_100g": 150, "proteinas_100g": 13, "carbohidratos_100g": 1, "grasas_100g": 10,
        "unidad": "huevo", "gramos_unidad": 55})
    huevos = [a for a in client.get("/api/v1/alimentos/buscar?q=huevo", headers=cab).json() if a["nombre"] == "Huevo"]
    assert len(huevos) == 1 and huevos[0]["origen"] == "despensa" and huevos[0]["gramos_unidad"] == 55


def test_corregir_la_cantidad_de_un_registro():
    cab, _ = _usuario("editar_registro")
    reg = client.post("/api/v1/diario/consumo", headers=cab, json={
        "nombre": "Avena", "calorias": 300, "proteinas": 10, "carbohidratos": 54, "grasas": 5, "gramos": 80}).json()
    r = client.put(f"/api/v1/diario/consumo/{reg['id']}", headers=cab, json={
        "nombre": "Avena", "calorias": 375, "proteinas": 12.5, "carbohidratos": 67.5, "grasas": 6.3,
        "gramos": 100, "comida": "Desayuno"})
    assert r.status_code == 200 and r.json()["gramos"] == 100
    resumen = client.get("/api/v1/diario/resumen", headers=cab).json()
    assert resumen["calorias_totales"] == 375 and resumen["registros"][0]["comida"] == "Desayuno"
    otro, _ = _usuario("editar_registro_otro")
    assert client.put(f"/api/v1/diario/consumo/{reg['id']}", headers=otro, json={
        "nombre": "x", "calorias": 1, "proteinas": 0, "carbohidratos": 0, "grasas": 0}).status_code == 404


def test_calendario_mensual():
    cab, _ = _usuario("calendario_mes")
    feb = client.get("/api/v1/diario/calendario?mes=2024-02", headers=cab).json()
    assert feb["primero"] == "2024-02-01" and feb["ultimo"] == "2024-02-29" and len(feb["dias"]) == 29
    assert client.get("/api/v1/diario/calendario?mes=2100-01", headers=cab).json()["dias"] == []
    for malo in ("2024-13", "hola", "2024"):
        assert client.get(f"/api/v1/diario/calendario?mes={malo}", headers=cab).status_code == 422


def test_pasos_y_objetivo_en_el_perfil_recalculan_los_planes_automaticos():
    cab, _ = _usuario("perfil_pasos")
    client.put("/api/v1/perfil", headers=cab, json={
        "edad": 25, "peso_kg": 80, "altura_cm": 180, "genero": "hombre", "nivel_actividad": "moderado",
        "objetivo": "perder_grasa", "peso_objetivo_kg": 75, "pasos_diarios": 9000})
    perfil = client.get("/api/v1/perfil", headers=cab).json()
    assert perfil["peso_objetivo_kg"] == 75 and perfil["pasos_diarios"] == 9000
    calc = client.get("/api/v1/perfil/calculo", headers=cab).json()
    assert calc["tmb"] == 1805 and calc["kcal_pasos"] == 192  # (9000 - 3000) pasos x 0,0004 x 80 kg

    plan = client.post("/api/v1/planes", headers=cab, json={**CERO, "nombre": "Auto", "modo": "mifflin_st_jeor"}).json()
    assert plan["modo"] == "mifflin_st_jeor" and plan["calorias_objetivo"] == calc["objetivos"]["calorias_objetivo"]

    # Más pasos: el plan automático sube; uno de macros exactos no cambia
    fijo = client.post("/api/v1/planes", headers=cab, json={
        "nombre": "Fijo", "modo": "manual_macros", "calorias_objetivo": 2000, "proteinas_objetivo": 150,
        "carbohidratos_objetivo": 200, "grasas_objetivo": 67}).json()
    client.put("/api/v1/perfil", headers=cab, json={"pasos_diarios": 15000})
    planes = {p["nombre"]: p for p in client.get("/api/v1/planes", headers=cab).json()["planes"]}
    assert planes["Auto"]["calorias_objetivo"] > plan["calorias_objetivo"]
    assert planes["Fijo"]["calorias_objetivo"] == fijo["calorias_objetivo"] == 2000


def test_plan_por_calorias_totales_reparte_los_macros():
    cab, _ = _usuario("plan_calorias")
    plan = client.post("/api/v1/planes", headers=cab, json={
        **CERO, "nombre": "Kcal", "modo": "manual_calorias", "calorias_objetivo": 2000}).json()
    assert plan["calorias_objetivo"] == 2000
    assert plan["proteinas_objetivo"] == 150 and plan["carbohidratos_objetivo"] == 200
    assert round(plan["grasas_objetivo"]) == 67


def test_claude_apunta_por_unidades_y_lo_guarda_en_la_despensa():
    cab, uid = _usuario("mcp_unidades")
    res = mcp_service.registrar_alimentos(uid, {"alimentos": [{"nombre": "Huevo", "unidades": 3}]})
    huevo = res["registrados"][0]
    assert huevo["unidad"] == "huevo" and huevo["unidades"] == 3 and huevo["gramos"] == 180
    assert _despensa(cab, "Huevo")["unidad"] == "huevo"
    with pytest.raises(ErrorHerramienta, match="unidades"):
        mcp_service.registrar_alimentos(uid, {"alimentos": [{"nombre": "Huevo"}]})


def test_migracion_anade_columnas_a_una_base_antigua(tmp_path):
    from app.db import migrations
    from app.db.models import Base
    ruta = tmp_path / "vieja.db"
    motor = create_engine(f"sqlite:///{ruta}")
    Base.metadata.create_all(motor)
    # Se quitan las columnas nuevas para tener una base como la de antes de este cambio
    nuevas = {"perfil": ["peso_objetivo_kg", "pasos_diarios"], "planes_nutricion": ["modo"],
              "registros_consumo": ["unidad", "cantidad"],
              "pantry": ["unidad", "gramos_unidad", "calorias_unidad", "proteinas_unidad", "carbohidratos_unidad", "grasas_unidad"]}
    con = sqlite3.connect(ruta)
    for tabla, columnas in nuevas.items():
        for col in columnas:
            con.execute(f"ALTER TABLE {tabla} DROP COLUMN {col}")
    con.executescript("""
        INSERT INTO usuarios (id, username, email, password_hash) VALUES (7, 'viejo', 'viejo@test.com', 'x');
        INSERT INTO perfil (id, usuario_id, modo_objetivo) VALUES (1, 7, 'mifflin_st_jeor');
        INSERT INTO planes_nutricion (id, usuario_id, nombre, es_principal) VALUES (1, 7, 'Base', 1), (2, 7, 'Otro', 0);
        INSERT INTO pantry (id, usuario_id, nombre) VALUES ('a1', 7, 'Arroz');
    """)
    con.commit()
    con.close()

    migrations.aplicar_migraciones(motor)
    migrations.aplicar_migraciones(motor)  # idempotente
    con = sqlite3.connect(ruta)
    for tabla, columnas in nuevas.items():
        assert set(columnas) <= {c[1] for c in con.execute(f"PRAGMA table_info({tabla})")}
    assert dict(con.execute("SELECT nombre, modo FROM planes_nutricion")) == {"Base": "mifflin_st_jeor", "Otro": "manual_macros"}
    assert con.execute("SELECT nombre FROM pantry").fetchall() == [("Arroz",)]
    con.close()


def test_claude_guarda_en_la_despensa_solo_lo_nuevo_y_sin_apuntar():
    cab, uid = _usuario("mcp_despensa")
    client.post("/api/v1/despensa", headers=cab, json={
        "nombre": "Queso fresco", "calorias_100g": 100, "proteinas_100g": 10, "carbohidratos_100g": 3, "grasas_100g": 5})
    res = mcp_service.registrar_alimentos(uid, {"alimentos": [
        {"nombre": "Queso fresco", "gramos": 50, "calorias_100g": 200, "proteinas_100g": 10, "carbohidratos_100g": 3, "grasas_100g": 15},
        {"nombre": "Galleta María", "unidades": 3, "unidad": "galleta", "calorias": 90, "proteinas": 1.5, "carbohidratos": 15, "grasas": 3}]})
    assert res["guardados_en_despensa"] == ["Galleta María"]
    assert _despensa(cab, "Queso fresco")["calorias_100g"] == 100  # lo que ya estaba no se toca
    assert _despensa(cab, "Galleta María")["calorias_unidad"] == 30

    # Solo a la despensa: por 100 g, por unidad y copiado de la base; el Diario no cambia
    antes = client.get("/api/v1/diario/resumen", headers=cab).json()["calorias_totales"]
    res = mcp_service.guardar_en_despensa(uid, {"alimentos": [
        {"nombre": "Tofu firme", "calorias_100g": 145, "proteinas_100g": 15, "carbohidratos_100g": 3, "grasas_100g": 8},
        {"nombre": "Tortita de arroz", "unidad": "tortita", "gramos_unidad": 8,
         "calorias_unidad": 31, "proteinas_unidad": 0.6, "carbohidratos_unidad": 6.5, "grasas_unidad": 0.2},
        {"nombre": "Plátano"}]})
    assert [g["estado"] for g in res["guardados"]] == ["nuevo", "nuevo", "nuevo"]
    assert client.get("/api/v1/diario/resumen", headers=cab).json()["calorias_totales"] == antes
    assert _despensa(cab, "Tortita de arroz")["calorias_100g"] == 387.5
    assert _despensa(cab, "Plátano")["unidad"]
    # Volver a guardarlo actualiza sus valores
    res = mcp_service.guardar_en_despensa(uid, {"alimentos": [
        {"nombre": "Tofu firme", "calorias_100g": 150, "proteinas_100g": 16, "carbohidratos_100g": 3, "grasas_100g": 8}]})
    assert res["guardados"][0]["estado"] == "actualizado" and _despensa(cab, "Tofu firme")["calorias_100g"] == 150
    for malo in ({"nombre": "Sin valores raros", "calorias_100g": 10},
                 {"nombre": "Barrita", "calorias_unidad": 200, "proteinas_unidad": 10, "carbohidratos_unidad": 20, "grasas_unidad": 8}):
        with pytest.raises(ErrorHerramienta, match="No se ha guardado nada"):
            mcp_service.guardar_en_despensa(uid, {"alimentos": [malo]})


def test_tendencias_promedian_solo_los_dias_con_registros():
    cab, _ = _usuario("tendencias_media")
    client.post("/api/v1/diario/consumo", headers=cab, json={
        "nombre": "Plato", "calorias": 2000, "proteinas": 150, "carbohidratos": 200, "grasas": 60})
    t = client.get("/api/v1/analitica/tendencias?dias=7", headers=cab).json()
    assert t["dias_con_registro"] == 1
    assert t["promedio_calorias"] == 2000 and t["promedio_carbohidratos"] == 200 and t["promedio_grasas"] == 60
    assert t["carbohidratos"][-1] == 200 and len(t["grasas"]) == 7


def test_la_pagina_versiona_los_scripts_para_no_quedarse_con_el_js_viejo():
    r = client.get("/")
    assert r.headers["cache-control"] == "no-cache"
    for js in ("dashboard360.js", "comidas.js", "despensa.js"):
        assert f'src="/static/{js}?v=' in r.text
