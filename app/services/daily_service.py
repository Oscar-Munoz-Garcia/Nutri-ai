import json
from datetime import date
from typing import Optional
from app.models.recipe import IngredienteReceta, sumar_ingredientes
from app.models.daily import ObjetivosMacros, PlanAplicado, RegistroConsumo, ResumenDiario
from app.db.session import SessionLocal
from app.db.models import RegistroConsumoDB, PerfilDB
from app.services import dia_libre_service, pantry_service, plan_service


def _fecha_hoy() -> str:
    return date.today().isoformat()


def obtener_o_crear_perfil_db(db, usuario_id: int) -> PerfilDB:
    """Devuelve el perfil del usuario, creándolo con valores por defecto si aún no existe."""
    pdb = db.query(PerfilDB).filter(PerfilDB.usuario_id == usuario_id).first()
    if not pdb:
        pdb = PerfilDB(usuario_id=usuario_id, nombre="Usuario")
        db.add(pdb)
        db.commit()
        db.refresh(pdb)
    return pdb


def establecer_objetivos(objetivos: ObjetivosMacros, usuario_id: int) -> ObjetivosMacros:
    db = SessionLocal()
    try:
        pdb = obtener_o_crear_perfil_db(db, usuario_id)
        pdb.calorias_objetivo = objetivos.calorias_objetivo
        pdb.proteinas_objetivo = objetivos.proteinas_objetivo
        pdb.carbohidratos_objetivo = objetivos.carbohidratos_objetivo
        pdb.grasas_objetivo = objetivos.grasas_objetivo
        plan_service.sincronizar_principal(db, pdb)
        db.commit()
        return objetivos
    finally:
        db.close()


def _con_ingredientes(registro: RegistroConsumo) -> RegistroConsumo:
    """Un plato con ingredientes vale lo que suman sus ingredientes (y pesa lo que pesan, si se sabe)."""
    totales = sumar_ingredientes(registro.ingredientes)
    if not totales:
        return registro.model_copy(update={"ingredientes": registro.ingredientes or None})
    gramos = sum(i.cantidad_gramos or 0 for i in registro.ingredientes)
    return registro.model_copy(update={**totales, "gramos": round(gramos, 1) if gramos > 0 else registro.gramos})


def _json_ingredientes(registro: RegistroConsumo) -> Optional[str]:
    if not registro.ingredientes:
        return None
    return json.dumps([i.model_dump(exclude_none=True) for i in registro.ingredientes], ensure_ascii=False)


# Opcionales: grasas saturadas (parte de las grasas), azúcares y fibra (parte de los carbohidratos),
# con el macro del que salen para escalarlos al cambiar la cantidad
EXTRAS = {"saturadas": "grasas", "azucares": "carbohidratos", "fibra": "carbohidratos"}


def _r1(x: Optional[float]) -> Optional[float]:
    return None if x is None else round(float(x), 1)


def _extras_corregidos(r: RegistroConsumoDB, datos: RegistroConsumo) -> dict:
    """Los que vienen en la corrección se guardan tal cual; los que no vienen pero ya estaban se escalan con
    su macro (80 g que eran 100 g: 0,8 veces las grasas y 0,8 veces las saturadas)."""
    nuevos = {}
    for c, macro in EXTRAS.items():
        valor, antes = getattr(datos, c), getattr(r, c)
        if valor is None and antes is not None:
            base, ahora = getattr(r, macro) or 0, getattr(datos, macro) or 0
            if not base:
                base, ahora = r.calorias or 0, datos.calorias or 0
            valor = antes * ahora / base if base else antes
        nuevos[c] = _r1(valor)
    return nuevos


def registrar_consumo(registro: RegistroConsumo, usuario_id: int, fecha: Optional[str] = None) -> RegistroConsumo:
    fecha_target = fecha or _fecha_hoy()
    registro = _con_ingredientes(registro)
    db = SessionLocal()
    try:
        nuevo = RegistroConsumoDB(
            usuario_id=usuario_id,
            fecha=fecha_target,
            nombre=registro.nombre,
            calorias=registro.calorias,
            proteinas=registro.proteinas,
            carbohidratos=registro.carbohidratos,
            grasas=registro.grasas,
            comida=(registro.comida or "").strip() or None,
            gramos=registro.gramos,
            unidad=(registro.unidad or "").strip() or None,
            cantidad=registro.cantidad if (registro.unidad or "").strip() else None,
            ingredientes=_json_ingredientes(registro),
            **{c: _r1(getattr(registro, c)) for c in EXTRAS}
        )
        db.add(nuevo)
        db.commit()
        nuevo_id = nuevo.id
    finally:
        db.close()
    # Cada alimento que se apunta (salvo recetas) queda en la despensa con sus macros por 100 g o por unidad
    if registro.origen:
        pantry_service.recordar_desde_registro(registro, usuario_id, fecha=fecha_target,
                                               solo_nuevos=registro.origen == "claude")
    return registro.model_copy(update={"id": nuevo_id, "origen": None})


def actualizar_registro_consumo(registro_id: int, datos: RegistroConsumo, usuario_id: int) -> Optional[RegistroConsumo]:
    """Corrige un alimento ya apuntado: cantidad (80 g que eran 100 g), unidades, comida o macros."""
    db = SessionLocal()
    try:
        r = db.query(RegistroConsumoDB).filter(
            RegistroConsumoDB.id == registro_id, RegistroConsumoDB.usuario_id == usuario_id
        ).first()
        if not r:
            return None
        datos = _con_ingredientes(datos)
        extras = _extras_corregidos(r, datos)  # antes de cambiar los macros: se escalan con ellos
        r.nombre = datos.nombre
        r.calorias, r.proteinas, r.carbohidratos, r.grasas = datos.calorias, datos.proteinas, datos.carbohidratos, datos.grasas
        r.comida = (datos.comida or "").strip() or None
        r.gramos = datos.gramos
        r.unidad = (datos.unidad or "").strip() or None
        r.cantidad = datos.cantidad if r.unidad else None
        r.ingredientes = _json_ingredientes(datos)
        for c, v in extras.items():
            setattr(r, c, v)
        db.commit()
        return _a_registro(r)
    finally:
        db.close()


def obtener_registro_consumo(registro_id: int, usuario_id: int):
    """Un alimento apuntado del usuario y su fecha (None si no es suyo o no existe)."""
    db = SessionLocal()
    try:
        r = db.query(RegistroConsumoDB).filter(
            RegistroConsumoDB.id == registro_id, RegistroConsumoDB.usuario_id == usuario_id
        ).first()
        return (_a_registro(r), r.fecha) if r else None
    finally:
        db.close()


def _leer_ingredientes(valor: Optional[str]):
    try:
        lista = json.loads(valor) if valor else None
        return [IngredienteReceta(**i) for i in lista] if isinstance(lista, list) and lista else None
    except (ValueError, TypeError):
        return None


def _a_registro(r: RegistroConsumoDB) -> RegistroConsumo:
    return RegistroConsumo(id=r.id, nombre=r.nombre, calorias=r.calorias, proteinas=r.proteinas,
                           carbohidratos=r.carbohidratos, grasas=r.grasas, comida=r.comida, gramos=r.gramos,
                           unidad=r.unidad, cantidad=r.cantidad, ingredientes=_leer_ingredientes(r.ingredientes),
                           saturadas=r.saturadas, azucares=r.azucares, fibra=r.fibra)


def eliminar_registro_consumo(registro_id: int, usuario_id: int) -> bool:
    db = SessionLocal()
    try:
        registro = db.query(RegistroConsumoDB).filter(
            RegistroConsumoDB.id == registro_id,
            RegistroConsumoDB.usuario_id == usuario_id
        ).first()
        if registro:
            db.delete(registro)
            db.commit()
            return True
        return False
    finally:
        db.close()


def obtener_resumen_diario(usuario_id: int, fecha: Optional[str] = None) -> ResumenDiario:
    fecha_target = fecha or _fecha_hoy()
    db = SessionLocal()
    try:
        obtener_o_crear_perfil_db(db, usuario_id)
        # Las metas del día son las del plan que toca esa fecha (entrenamiento, descanso...)
        plan = plan_service.plan_de_fecha(db, usuario_id, fecha_target, crear=True)
        objetivos = ObjetivosMacros(
            calorias_objetivo=plan.calorias_objetivo,
            proteinas_objetivo=plan.proteinas_objetivo,
            carbohidratos_objetivo=plan.carbohidratos_objetivo,
            grasas_objetivo=plan.grasas_objetivo
        )

        registros_db = db.query(RegistroConsumoDB).filter(
            RegistroConsumoDB.usuario_id == usuario_id,
            RegistroConsumoDB.fecha == fecha_target
        ).all()
        registros = [_a_registro(r) for r in registros_db]

        cal_tot = sum(r.calorias for r in registros)
        prot_tot = sum(r.proteinas for r in registros)
        carb_tot = sum(r.carbohidratos for r in registros)
        gras_tot = sum(r.grasas for r in registros)

        return ResumenDiario(
            fecha=fecha_target,
            plan=PlanAplicado(id=plan.id, nombre=plan.nombre, es_principal=bool(plan.es_principal),
                              comidas=plan_service.comidas_del_dia(db, usuario_id, fecha_target, plan),
                              comidas_plan=plan_service.comidas_de(plan),
                              comidas_editadas=plan_service.comidas_editadas(db, usuario_id, fecha_target) is not None),
            dia_libre=dia_libre_service.es_libre(db, usuario_id, fecha_target),
            calorias_totales=round(cal_tot, 1),
            proteinas_totales=round(prot_tot, 1),
            carbohidratos_totales=round(carb_tot, 1),
            grasas_totales=round(gras_tot, 1),
            objetivos=objetivos,
            calorias_restantes=round(max(0.0, objetivos.calorias_objetivo - cal_tot), 1),
            proteinas_restantes=round(max(0.0, objetivos.proteinas_objetivo - prot_tot), 1),
            carbohidratos_restantes=round(max(0.0, objetivos.carbohidratos_objetivo - carb_tot), 1),
            grasas_restantes=round(max(0.0, objetivos.grasas_objetivo - gras_tot), 1),
            registros=registros
        )
    finally:
        db.close()
