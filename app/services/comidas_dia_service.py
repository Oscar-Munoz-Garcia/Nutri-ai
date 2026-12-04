"""Comidas de un día concreto, editadas desde el engranaje del Diario: añadir una comida, renombrarla
(p. ej. «Pre-entreno» que hoy fue «Desayuno») o quitarla solo ese día, sin tocar el plan.
Una comida con alimentos apuntados no se puede quitar; al renombrarla sus alimentos pasan al nuevo nombre."""
import json
from typing import Dict, List

from app.db.models import ComidasFechaDB, RegistroConsumoDB
from app.db.session import SessionLocal
from app.models.daily import ComidasDia, ComidasDiaEntrada
from app.services import plan_service


class ComidasNoValidas(ValueError):
    pass


class ComidaConAlimentos(ValueError):
    pass


def _clave(nombre) -> str:
    return " ".join(str(nombre or "").split()).lower()


def _registros(db, usuario_id: int, fecha: str) -> List[RegistroConsumoDB]:
    return db.query(RegistroConsumoDB).filter(
        RegistroConsumoDB.usuario_id == usuario_id, RegistroConsumoDB.fecha == fecha).all()


def _alimentos_por_comida(comidas: List[str], registros: List[RegistroConsumoDB]) -> Dict[str, int]:
    cuenta = {c: 0 for c in comidas}
    por_clave = {_clave(c): c for c in comidas}
    for r in registros:
        comida = por_clave.get(_clave(r.comida))
        if comida:
            cuenta[comida] += 1
    return cuenta


def _estado(db, usuario_id: int, fecha: str) -> ComidasDia:
    plan = plan_service.plan_de_fecha(db, usuario_id, fecha, crear=True)
    comidas = plan_service.comidas_del_dia(db, usuario_id, fecha, plan)
    return ComidasDia(fecha=fecha, comidas=comidas, comidas_plan=plan_service.comidas_de(plan),
                      editadas=plan_service.comidas_editadas(db, usuario_id, fecha) is not None,
                      alimentos=_alimentos_por_comida(comidas, _registros(db, usuario_id, fecha)))


def obtener(usuario_id: int, fecha: str) -> ComidasDia:
    db = SessionLocal()
    try:
        return _estado(db, usuario_id, fecha)
    finally:
        db.close()


def guardar(usuario_id: int, fecha: str, datos: ComidasDiaEntrada) -> ComidasDia:
    db = SessionLocal()
    try:
        plan = plan_service.plan_de_fecha(db, usuario_id, fecha, crear=True)
        actuales = plan_service.comidas_del_dia(db, usuario_id, fecha, plan)
        actuales_por_clave = {_clave(c): c for c in actuales}

        nombres = [c.nombre for c in datos.comidas]
        claves = [_clave(n) for n in nombres]
        repetidas = sorted({n for n, k in zip(nombres, claves) if claves.count(k) > 1})
        if repetidas:
            raise ComidasNoValidas(f"Hay comidas repetidas: {', '.join(repetidas)}. Cada comida necesita un nombre distinto.")

        # Qué comida de antes es cada una (las que no venían de ninguna son nuevas)
        renombres: Dict[str, str] = {}
        for c in datos.comidas:
            original = actuales_por_clave.get(_clave(c.original)) if c.original else None
            if original is not None and _clave(original) not in renombres:
                renombres[_clave(original)] = c.nombre

        registros = _registros(db, usuario_id, fecha)
        con_alimentos = {c: n for c, n in _alimentos_por_comida(actuales, registros).items() if n}
        quitadas = [c for c in con_alimentos if _clave(c) not in renombres]
        if quitadas:
            detalle = "; ".join(f"«{c}» tiene {n} alimento{'s' if n != 1 else ''}" for c, n in ((c, con_alimentos[c]) for c in quitadas))
            raise ComidaConAlimentos(
                f"No se puede quitar una comida con alimentos registrados ({detalle}). "
                "Mueve o borra antes esos alimentos, o cámbiale el nombre.")

        # Los alimentos de una comida renombrada pasan al nuevo nombre
        for r in registros:
            nuevo = renombres.get(_clave(r.comida))
            if nuevo is not None and r.comida != nuevo:
                r.comida = nuevo

        fila = db.query(ComidasFechaDB).filter(ComidasFechaDB.usuario_id == usuario_id, ComidasFechaDB.fecha == fecha).first()
        if nombres == plan_service.comidas_de(plan):
            if fila:
                db.delete(fila)  # vuelve a ser igual que el plan: el día sigue al plan otra vez
        elif fila:
            fila.comidas = json.dumps(nombres, ensure_ascii=False)
        else:
            db.add(ComidasFechaDB(usuario_id=usuario_id, fecha=fecha, comidas=json.dumps(nombres, ensure_ascii=False)))
        db.commit()
        return _estado(db, usuario_id, fecha)
    finally:
        db.close()
