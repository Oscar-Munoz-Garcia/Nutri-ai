from fastapi.testclient import TestClient
from app.main import app

from tests.usuarios import crear_usuario

client = TestClient(app)


def _cab(token):
    return {"Authorization": f"Bearer {token}"}


def test_macros_exactos_cuadran_con_las_calorias_del_formulario():
    # 2400 kcal con 190 g de proteína y 230 g de carbos dejan 80 g de grasas
    cab = _cab(crear_usuario("macros_exactos"))
    r = client.put("/api/v1/perfil", headers=cab, json={
        "modo_objetivo": "manual_macros", "proteinas_g": 190, "carbohidratos_g": 230, "grasas_g": 80})
    assert r.status_code == 200
    obj = r.json()["objetivos_diarios"]
    assert obj["calorias_objetivo"] == 2400
    assert obj["grasas_objetivo"] == 80


def test_formulario_de_plan_trae_los_tres_metodos():
    # Los «Objetivos diarios» se fusionaron con «Tus planes»: cada plan elige su método
    html = client.get("/").text
    form = html[html.index('id="planForm"'):html.index('</form>', html.index('id="planForm"'))]
    for marca in ('id="plan-modo"', 'value="manual_macros"', 'value="manual_calorias"', 'value="mifflin_st_jeor"',
                  'id="plan-kcal-exactas"', 'id="aviso-kcal-exactas"', 'id="btn-modo-pct"', 'id="plan-pct-prot"',
                  'id="plan-cal-tot"', 'id="calculo-automatico"'):
        assert marca in form
    assert 'id="perfilForm"' not in html and 'id="modalPlanPrincipal"' not in html
