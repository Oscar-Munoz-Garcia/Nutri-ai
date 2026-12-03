from datetime import date, timedelta
from typing import Dict, Any, Optional
from app.db.session import SessionLocal
from app.db.models import RegistroConsumoDB
from app.services import dia_libre_service, plan_service

# Margen aceptado alrededor de las metas de calorías y proteínas para contar el día como cumplido
MARGEN_CALORIAS = 0.10
MARGEN_PROTEINAS = 0.10


def _evaluar_dia(calorias: float, proteinas: float, meta_cal: float, meta_prot: float, hay_registros: bool) -> Dict[str, Any]:
    cumple_cal = meta_cal > 0 and abs(calorias - meta_cal) <= meta_cal * MARGEN_CALORIAS
    cumple_prot = meta_prot > 0 and abs(proteinas - meta_prot) <= meta_prot * MARGEN_PROTEINAS

    if not hay_registros:
        nivel = 0
    elif cumple_cal and cumple_prot:
        nivel = 3
    elif cumple_cal or cumple_prot:
        nivel = 2
    else:
        nivel = 1

    return {"cumple_calorias": cumple_cal, "cumple_proteinas": cumple_prot, "nivel": nivel}


def _dias_evaluados(db, usuario_id: int, desde: date, hasta: date):
    """Cada día entre desde y hasta con lo comido, el plan que tocaba y su nivel (0 sin registros ... 3 metas cumplidas)."""
    fechas = [(desde + timedelta(days=i)).isoformat() for i in range((hasta - desde).days + 1)]
    planes = plan_service.planes_por_fecha(db, usuario_id, fechas)
    libres = dia_libre_service.fechas_libres(db, usuario_id, fechas)
    consulta = db.query(RegistroConsumoDB).filter(
        RegistroConsumoDB.usuario_id == usuario_id,
        RegistroConsumoDB.fecha >= desde.isoformat(),
        RegistroConsumoDB.fecha <= hasta.isoformat()
    )
    totales: Dict[str, Dict[str, float]] = {}
    for r in consulta.all():
        t = totales.setdefault(r.fecha, {"calorias": 0.0, "proteinas": 0.0})
        t["calorias"] += r.calorias or 0.0
        t["proteinas"] += r.proteinas or 0.0

    lista_dias = []
    for f in fechas:
        t = totales.get(f, {"calorias": 0.0, "proteinas": 0.0})
        plan = planes[f]
        evaluacion = _evaluar_dia(t["calorias"], t["proteinas"], plan.calorias_objetivo,
                                  plan.proteinas_objetivo, f in totales)
        lista_dias.append({
            "fecha": f,
            "calorias": round(t["calorias"], 1),
            "proteinas": round(t["proteinas"], 1),
            "plan": plan.nombre,
            "meta_calorias": round(plan.calorias_objetivo, 1),
            "meta_proteinas": round(plan.proteinas_objetivo, 1),
            "libre": f in libres,
            **evaluacion
        })
    return lista_dias, planes, libres


def obtener_mes(usuario_id: int, anio: int, mes: int, hoy: Optional[date] = None) -> Dict[str, Any]:
    """Calendario de un mes (del día 1 al último, sin pasar de hoy) con el nivel de cada día."""
    hoy = hoy or date.today()
    primero = date(anio, mes, 1)
    siguiente = date(anio + (mes == 12), mes % 12 + 1, 1)
    ultimo = siguiente - timedelta(days=1)
    db = SessionLocal()
    try:
        dias = _dias_evaluados(db, usuario_id, primero, min(ultimo, hoy))[0] if primero <= hoy else []
    finally:
        db.close()
    return {"mes": f"{anio:04d}-{mes:02d}", "primero": primero.isoformat(), "ultimo": ultimo.isoformat(),
            "hoy": hoy.isoformat(), "dias": dias}


def obtener_racha(usuario_id: int, dias: int = 112, hoy: Optional[date] = None) -> Dict[str, Any]:
    """Calendario de constancia: un día cuenta como cumplido si las calorías y las proteínas quedan
    dentro de ±10% de su meta. La meta de cada día es la del plan de nutrición que tocaba ese día.
    Los días libres (comidas fuera) se saltan: ni suman ni rompen la racha."""
    dias = max(7, min(dias, 371))
    hoy = hoy or date.today()
    # Empezar en lunes para que la cuadrícula semanal quede alineada
    inicio = hoy - timedelta(days=dias - 1)
    inicio -= timedelta(days=inicio.weekday())

    db = SessionLocal()
    try:
        lista_dias, planes, libres = _dias_evaluados(db, usuario_id, inicio, hoy)
        evaluados = [d for d in lista_dias if not d["libre"]]

        # Mejor racha dentro del rango
        mejor = actual_tmp = 0
        for dia in evaluados:
            actual_tmp = actual_tmp + 1 if dia["nivel"] == 3 else 0
            mejor = max(mejor, actual_tmp)

        # Racha actual: hoy aún está en curso, así que si no está cumplido se cuenta desde ayer
        racha_actual = 0
        pendientes = list(reversed(evaluados))
        if pendientes and pendientes[0]["fecha"] == hoy.isoformat() and pendientes[0]["nivel"] != 3:
            pendientes = pendientes[1:]
        for dia in pendientes:
            if dia["nivel"] != 3:
                break
            racha_actual += 1

        return {
            "desde": inicio.isoformat(),
            "hasta": hoy.isoformat(),
            # Metas de hoy (cada día de "dias" se evalúa con las de su plan)
            "meta_calorias": planes[hoy.isoformat()].calorias_objetivo,
            "meta_proteinas": planes[hoy.isoformat()].proteinas_objetivo,
            "racha_actual": racha_actual,
            "mejor_racha": mejor,
            "dias_cumplidos": sum(1 for x in evaluados if x["nivel"] == 3),
            "dias_registrados": sum(1 for x in evaluados if x["nivel"] > 0),
            "dias_libres": len(libres),
            "dias": lista_dias
        }
    finally:
        db.close()
