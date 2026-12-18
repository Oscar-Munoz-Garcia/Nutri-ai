"""Planes de nutrición: cada usuario tiene varios (p. ej. entrenamiento / descanso), los asigna por día
de la semana y puede cambiar el plan de una fecha concreta. El plan principal es el del perfil."""
import json
from datetime import date, timedelta
from typing import Dict, List, Optional

from app.db.models import (ComidasFechaDB, PerfilDB, PlanCongeladoDB, PlanFechaDB, PlanNutricionDB,
                           RegistroConsumoDB)
from app.db.session import SessionLocal
from app.models.plan import AsignacionSemana, Plan, PlanDelDia, PlanEntrada, PlanesUsuario

NOMBRE_PLAN_PRINCIPAL = "Plan principal"
CAMPOS_METAS = ("calorias_objetivo", "proteinas_objetivo", "carbohidratos_objetivo", "grasas_objetivo")

# Reparto de comidas propuesto según cuántas se hacen al día (el usuario puede renombrarlas)
COMIDAS_SUGERIDAS = {
    1: ["Comida"],
    2: ["Comida", "Cena"],
    3: ["Desayuno", "Comida", "Cena"],
    4: ["Desayuno", "Comida", "Merienda", "Cena"],
    5: ["Desayuno", "Almuerzo", "Comida", "Merienda", "Cena"],
    6: ["Desayuno", "Almuerzo", "Comida", "Merienda", "Cena", "Recena"],
    7: ["Desayuno", "Almuerzo", "Comida", "Pre-entreno", "Post-entreno", "Cena", "Recena"],
    8: ["Desayuno", "Almuerzo", "Comida", "Merienda", "Pre-entreno", "Post-entreno", "Cena", "Recena"],
}
COMIDAS_POR_DEFECTO = COMIDAS_SUGERIDAS[3]


class PlanNoValido(ValueError):
    pass


def _dias(plan: PlanNutricionDB) -> List[int]:
    return sorted(int(d) for d in (plan.dias_semana or "").split(",") if d.strip().isdigit())


def comidas_sugeridas(numero: int) -> List[str]:
    return list(COMIDAS_SUGERIDAS.get(numero, COMIDAS_POR_DEFECTO))


def comidas_de(plan: Optional[PlanNutricionDB]) -> List[str]:
    """Comidas del plan en orden; los planes creados antes de poder elegirlas tienen las 3 de siempre."""
    try:
        comidas = json.loads(plan.comidas) if plan is not None and plan.comidas else None
    except ValueError:
        comidas = None
    return [str(c) for c in comidas] if comidas else list(COMIDAS_POR_DEFECTO)


def comidas_editadas(db, usuario_id: int, fecha: str) -> Optional[List[str]]:
    """Comidas cambiadas a mano para esa fecha desde el Diario, o None si el día usa las de su plan."""
    fila = db.query(ComidasFechaDB).filter(ComidasFechaDB.usuario_id == usuario_id, ComidasFechaDB.fecha == fecha).first()
    if not fila:
        return None
    try:
        comidas = json.loads(fila.comidas)
    except ValueError:
        return None
    return [str(c) for c in comidas] if comidas else None


def comidas_del_dia(db, usuario_id: int, fecha: str, plan: Optional[PlanNutricionDB] = None) -> List[str]:
    """Comidas de una fecha: las editadas ese día si las hay; si no, las del plan que toca."""
    editadas = comidas_editadas(db, usuario_id, fecha)
    if editadas:
        return editadas
    return comidas_de(plan if plan is not None else plan_de_fecha(db, usuario_id, fecha, crear=True))


def _poner_comidas(plan: PlanNutricionDB, comidas: Optional[List[str]]) -> None:
    if comidas:
        plan.comidas = json.dumps(comidas, ensure_ascii=False)


def _copiar_metas(origen, destino) -> None:
    for campo in CAMPOS_METAS:
        setattr(destino, campo, getattr(origen, campo))


MODOS = ("manual_macros", "manual_calorias", "mifflin_st_jeor")


def modo_de(plan: PlanNutricionDB) -> str:
    return plan.modo if plan.modo in MODOS else "manual_macros"


def _plan_desde_perfil(usuario_id: int, perfil: Optional[PerfilDB]) -> PlanNutricionDB:
    plan = PlanNutricionDB(usuario_id=usuario_id, nombre=NOMBRE_PLAN_PRINCIPAL, es_principal=1,
                           dias_semana="0,1,2,3,4,5,6", modo=(perfil.modo_objetivo if perfil else None) or "manual_macros")
    _copiar_metas(perfil or PerfilDB(calorias_objetivo=2200.0, proteinas_objetivo=160.0,
                                     carbohidratos_objetivo=210.0, grasas_objetivo=70.0), plan)
    return plan


def _planes(db, usuario_id: int, crear: bool) -> List[PlanNutricionDB]:
    """Planes del usuario, el principal primero. Si aún no tiene ninguno, el principal sale del perfil
    (cuestionario de alta o metas que ya tenía); con crear=False no se guarda en la base de datos."""
    planes = db.query(PlanNutricionDB).filter(PlanNutricionDB.usuario_id == usuario_id).order_by(
        PlanNutricionDB.es_principal.desc(), PlanNutricionDB.id).all()
    if planes:
        return planes
    perfil = db.query(PerfilDB).filter(PerfilDB.usuario_id == usuario_id).first()
    principal = _plan_desde_perfil(usuario_id, perfil)
    if crear:
        db.add(principal)
        db.commit()
        db.refresh(principal)
    return [principal]


def _plan_semanal(planes: List[PlanNutricionDB]) -> Dict[int, PlanNutricionDB]:
    """Plan de cada día de la semana; un día sin plan asignado usa el principal."""
    principal = planes[0]
    semana = {d: principal for d in range(7)}
    for plan in planes:
        if plan is principal:
            continue
        for d in _dias(plan):
            semana[d] = plan
    return semana


def _desde_congelado(fila: PlanCongeladoDB) -> PlanNutricionDB:
    """Copia suelta (no se guarda) del plan tal y como era ese día."""
    plan = PlanNutricionDB(id=fila.plan_id, usuario_id=fila.usuario_id, nombre=fila.nombre, es_principal=fila.es_principal or 0,
                           comidas=fila.comidas, modo=fila.modo)
    _copiar_metas(fila, plan)
    return plan


def _planes_actuales(db, usuario_id: int, fechas: List[str], crear: bool) -> Dict[str, PlanNutricionDB]:
    """Plan que toca hoy en cada fecha: el cambiado a mano si lo hay, si no el del día de la semana."""
    planes = _planes(db, usuario_id, crear)
    por_id = {p.id: p for p in planes}
    semana = _plan_semanal(planes)
    cambios = {}
    if fechas and por_id:
        filas = db.query(PlanFechaDB).filter(
            PlanFechaDB.usuario_id == usuario_id, PlanFechaDB.fecha.in_(fechas)).all()
        cambios = {c.fecha: por_id[c.plan_id] for c in filas if c.plan_id in por_id}
    return {f: cambios.get(f) or semana[date.fromisoformat(f).weekday()] for f in fechas}


def _congelados(db, usuario_id: int, fechas: List[str]) -> Dict[str, PlanCongeladoDB]:
    if not fechas:
        return {}
    filas = db.query(PlanCongeladoDB).filter(
        PlanCongeladoDB.usuario_id == usuario_id, PlanCongeladoDB.fecha.in_(fechas)).all()
    return {f.fecha: f for f in filas}


def planes_por_fecha(db, usuario_id: int, fechas: List[str], crear: bool = False) -> Dict[str, PlanNutricionDB]:
    """Plan que se aplica en cada fecha. Un día pasado conserva el plan con el que se vivió aunque
    después se haya editado (ver congelar_pasados); el resto, el cambiado a mano o el del día de la semana."""
    congelados = _congelados(db, usuario_id, fechas)
    actuales = _planes_actuales(db, usuario_id, fechas, crear)
    return {f: _desde_congelado(congelados[f]) if f in congelados else actuales[f] for f in fechas}


def plan_de_fecha(db, usuario_id: int, fecha: str, crear: bool = False) -> PlanNutricionDB:
    return planes_por_fecha(db, usuario_id, [fecha], crear)[fecha]


def congelar_pasados(db, usuario_id: int) -> None:
    """Antes de editar un plan o la semana tipo, los días ya pasados se quedan con el plan que tenían:
    si el principal pasa de 2000 a 1800 kcal, ayer sigue siendo un día de 2000. Hoy y los días
    siguientes sí cambian. Se guardan desde el primer día con comidas apuntadas hasta ayer."""
    primero = db.query(RegistroConsumoDB.fecha).filter(
        RegistroConsumoDB.usuario_id == usuario_id, RegistroConsumoDB.fecha.isnot(None)
    ).order_by(RegistroConsumoDB.fecha).first()
    if not primero:
        return
    try:
        dia = date.fromisoformat(primero[0])
    except ValueError:
        return
    ayer = date.today() - timedelta(days=1)
    fechas = []
    while dia <= ayer:
        fechas.append(dia.isoformat())
        dia += timedelta(days=1)
    ya = {f for (f,) in db.query(PlanCongeladoDB.fecha).filter(PlanCongeladoDB.usuario_id == usuario_id).all()}
    pendientes = [f for f in fechas if f not in ya]
    if not pendientes:
        return
    for fecha, plan in _planes_actuales(db, usuario_id, pendientes, crear=True).items():
        fila = PlanCongeladoDB(usuario_id=usuario_id, fecha=fecha, plan_id=plan.id, nombre=plan.nombre,
                               es_principal=plan.es_principal or 0, comidas=plan.comidas, modo=plan.modo)
        _copiar_metas(plan, fila)
        db.add(fila)
    db.flush()  # la sesión no hace autoflush: así una segunda llamada en la misma operación no los duplica


def sincronizar_principal(db, perfil: PerfilDB, comidas: Optional[List[str]] = None) -> None:
    """Las metas del perfil son las del plan principal: al cambiar unas se cambian las otras.
    Las comidas del día solo se guardan en el plan (el perfil las lee de ahí)."""
    congelar_pasados(db, perfil.usuario_id)
    principal = _planes(db, perfil.usuario_id, crear=True)[0]
    _copiar_metas(perfil, principal)
    principal.modo = perfil.modo_objetivo or "manual_macros"
    _poner_comidas(principal, comidas)


def _calculo_plan(db, usuario_id: int, pasos: Optional[int]):
    """Metas de la calculadora automática con el perfil; los pasos del plan, si tiene, sustituyen a los del perfil."""
    from app.services import profile_service  # import local: profile_service importa este módulo
    perfil = db.query(PerfilDB).filter(PerfilDB.usuario_id == usuario_id).first() or PerfilDB(usuario_id=usuario_id)
    for campo, defecto in (("edad", 24), ("peso_kg", 75.0), ("altura_cm", 178.0), ("genero", "hombre"),
                           ("nivel_actividad", "moderado"), ("nombre", "Usuario")):
        if getattr(perfil, campo) is None:
            setattr(perfil, campo, defecto)
    datos = profile_service._perfil_calculo(perfil)
    if pasos is not None:
        datos.pasos_diarios = pasos
    return profile_service.calcular_automatico(datos)


def recalcular_automaticos(db, usuario_id: int, objetivos) -> None:
    """Los planes con la calculadora automática se recalculan cuando cambia el perfil (peso, pasos, objetivo...).
    Un plan con sus propios pasos (p. ej. los días de entreno andas menos) usa esos pasos."""
    congelar_pasados(db, usuario_id)
    for plan in db.query(PlanNutricionDB).filter(PlanNutricionDB.usuario_id == usuario_id,
                                                 PlanNutricionDB.modo == "mifflin_st_jeor").all():
        if plan.pasos_diarios is None:
            _copiar_metas(objetivos, plan)
            continue
        _copiar_metas(_calculo_plan(db, usuario_id, plan.pasos_diarios).objetivos, plan)
        if plan.es_principal:
            perfil = db.query(PerfilDB).filter(PerfilDB.usuario_id == usuario_id).first()
            if perfil:
                _copiar_metas(plan, perfil)


def _aplicar_modo(db, usuario_id: int, datos: PlanEntrada, plan: PlanNutricionDB) -> None:
    """Metas del plan según su método: con la calculadora automática las calcula el servidor con el perfil;
    con calorías totales se reparten 30/40/30; con macros exactos se guardan tal cual."""
    from app.services import profile_service  # import local: profile_service importa este módulo
    modo = datos.modo or (modo_de(plan) if plan.id else "manual_macros")
    plan.modo = modo
    plan.pasos_diarios = datos.pasos_diarios if modo == "mifflin_st_jeor" else None
    if modo == "mifflin_st_jeor":
        _copiar_metas(_calculo_plan(db, usuario_id, datos.pasos_diarios).objetivos, plan)
    elif modo == "manual_calorias" and datos.modo:
        _copiar_metas(profile_service.reparto_calorias(datos.calorias_objetivo), plan)
    else:
        _copiar_metas(datos, plan)


def comidas_principal(db, usuario_id: int) -> List[str]:
    return comidas_de(_planes(db, usuario_id, crear=False)[0])


# --- Operaciones de la API ---

def _a_modelo(plan: PlanNutricionDB) -> Plan:
    return Plan(id=plan.id, nombre=plan.nombre, es_principal=bool(plan.es_principal), dias_semana=_dias(plan),
                comidas=comidas_de(plan), modo=modo_de(plan), pasos_diarios=plan.pasos_diarios, **{c: round(getattr(plan, c) or 0.0, 1) for c in CAMPOS_METAS})


def _resumen(planes: List[PlanNutricionDB]) -> PlanesUsuario:
    semana = _plan_semanal(planes)
    return PlanesUsuario(planes=[_a_modelo(p) for p in planes], semana=[semana[d].id for d in range(7)])


def _plan_del_usuario(db, usuario_id: int, plan_id: int) -> Optional[PlanNutricionDB]:
    return db.query(PlanNutricionDB).filter(
        PlanNutricionDB.id == plan_id, PlanNutricionDB.usuario_id == usuario_id).first()


def listar_planes(usuario_id: int) -> PlanesUsuario:
    db = SessionLocal()
    try:
        return _resumen(_planes(db, usuario_id, crear=True))
    finally:
        db.close()


def crear_plan(datos: PlanEntrada, usuario_id: int) -> Plan:
    db = SessionLocal()
    try:
        _planes(db, usuario_id, crear=True)  # el principal siempre existe antes que los demás
        plan = PlanNutricionDB(usuario_id=usuario_id, nombre=datos.nombre.strip(), es_principal=0, dias_semana="")
        _aplicar_modo(db, usuario_id, datos, plan)
        _poner_comidas(plan, datos.comidas)
        db.add(plan)
        db.commit()
        db.refresh(plan)
        return _a_modelo(plan)
    finally:
        db.close()


def actualizar_plan(plan_id: int, datos: PlanEntrada, usuario_id: int) -> Optional[Plan]:
    db = SessionLocal()
    try:
        plan = _plan_del_usuario(db, usuario_id, plan_id)
        if not plan:
            return None
        congelar_pasados(db, usuario_id)
        plan.nombre = datos.nombre.strip()
        _aplicar_modo(db, usuario_id, datos, plan)
        _poner_comidas(plan, datos.comidas)
        if plan.es_principal:
            perfil = db.query(PerfilDB).filter(PerfilDB.usuario_id == usuario_id).first()
            if perfil:
                _copiar_metas(plan, perfil)
                perfil.modo_objetivo = modo_de(plan)
        db.commit()
        db.refresh(plan)
        return _a_modelo(plan)
    finally:
        db.close()


def eliminar_plan(plan_id: int, usuario_id: int) -> bool:
    """Borra un plan; sus días de la semana y sus cambios puntuales vuelven al plan principal."""
    db = SessionLocal()
    try:
        plan = _plan_del_usuario(db, usuario_id, plan_id)
        if not plan:
            return False
        if plan.es_principal:
            raise PlanNoValido("El plan principal no se puede borrar: son las metas de tu perfil.")
        congelar_pasados(db, usuario_id)
        db.query(PlanFechaDB).filter(PlanFechaDB.usuario_id == usuario_id, PlanFechaDB.plan_id == plan_id).delete()
        db.delete(plan)
        db.commit()
        return True
    finally:
        db.close()


def asignar_semana(datos: AsignacionSemana, usuario_id: int) -> PlanesUsuario:
    db = SessionLocal()
    try:
        planes = _planes(db, usuario_id, crear=True)
        por_id = {p.id: p for p in planes}
        if any(pid not in por_id for pid in datos.semana):
            raise PlanNoValido("Plan no encontrado")
        congelar_pasados(db, usuario_id)
        for plan in planes:
            plan.dias_semana = ",".join(str(d) for d, pid in enumerate(datos.semana) if pid == plan.id)
        db.commit()
        return _resumen(planes)
    finally:
        db.close()


def _dia(fecha: str, plan: PlanNutricionDB, semanal: PlanNutricionDB) -> PlanDelDia:
    return PlanDelDia(fecha=fecha, plan_id=plan.id, nombre=plan.nombre, calorias_objetivo=round(plan.calorias_objetivo, 1),
                      plan_semanal_id=semanal.id, cambiado=plan.id != semanal.id)


def obtener_semana(usuario_id: int, dia: Optional[str] = None) -> List[PlanDelDia]:
    """Plan de cada día de la semana (lunes a domingo) que contiene `dia` (por defecto, hoy)."""
    base = date.fromisoformat(dia) if dia else date.today()
    lunes = base - timedelta(days=base.weekday())
    fechas = [(lunes + timedelta(days=i)).isoformat() for i in range(7)]
    db = SessionLocal()
    try:
        aplicados = planes_por_fecha(db, usuario_id, fechas, crear=True)
        semana = _plan_semanal(_planes(db, usuario_id, crear=False))
        return [_dia(f, aplicados[f], semana[i]) for i, f in enumerate(fechas)]
    finally:
        db.close()


def cambiar_plan_fecha(usuario_id: int, fecha: str, plan_id: Optional[int]) -> PlanDelDia:
    """Usa otro plan solo en esa fecha. Elegir el plan que ya toca por semana (o null) quita el cambio."""
    dia_semana = date.fromisoformat(fecha).weekday()
    db = SessionLocal()
    try:
        planes = _planes(db, usuario_id, crear=True)
        semanal = _plan_semanal(planes)[dia_semana]
        if plan_id is not None and plan_id not in {p.id for p in planes}:
            raise PlanNoValido("Plan no encontrado")

        # Cambiarlo a mano en un día pasado le pone el plan elegido tal y como es ahora
        db.query(PlanCongeladoDB).filter(PlanCongeladoDB.usuario_id == usuario_id, PlanCongeladoDB.fecha == fecha).delete()
        cambio = db.query(PlanFechaDB).filter(PlanFechaDB.usuario_id == usuario_id, PlanFechaDB.fecha == fecha).first()
        if plan_id is None or plan_id == semanal.id:
            if cambio:
                db.delete(cambio)
        elif cambio:
            cambio.plan_id = plan_id
        else:
            db.add(PlanFechaDB(usuario_id=usuario_id, fecha=fecha, plan_id=plan_id))
        db.commit()
        return _dia(fecha, plan_de_fecha(db, usuario_id, fecha), semanal)
    finally:
        db.close()
