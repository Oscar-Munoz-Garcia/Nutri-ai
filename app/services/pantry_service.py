"""Despensa: los alimentos del usuario con sus macros por 100 g o por unidad (1 huevo, 1 cucharada...).
Se rellena sola con cada alimento que se apunta en el Diario (desde la app o desde Claude) y es de donde
el buscador y el conector de Claude sacan primero los alimentos."""
import uuid
from datetime import date
from typing import List, Optional
from app.models.daily import RegistroConsumo
from app.models.pantry import AlimentoPantry, AlimentoPantryEntrada
from app.db.session import SessionLocal
from app.db.models import PantryDB

CAMPOS_100G = ("calorias_100g", "proteinas_100g", "carbohidratos_100g", "grasas_100g")
CAMPOS_UNIDAD = ("calorias_unidad", "proteinas_unidad", "carbohidratos_unidad", "grasas_unidad")
CAMPOS_REGISTRO = ("calorias", "proteinas", "carbohidratos", "grasas")
# Opcionales (null = no se sabe): grasas saturadas, azúcares y fibra
EXTRAS_100G = ("saturadas_100g", "azucares_100g", "fibra_100g")
EXTRAS_UNIDAD = ("saturadas_unidad", "azucares_unidad", "fibra_unidad")
EXTRAS_REGISTRO = ("saturadas", "azucares", "fibra")


def _r1(x: Optional[float]) -> Optional[float]:
    return None if x is None else round(float(x), 1)


def _a_modelo(item: PantryDB) -> AlimentoPantry:
    return AlimentoPantry(
        id=item.id,
        nombre=item.nombre,
        cantidad_gramos=item.cantidad_gramos or 0.0,
        fecha_registro=item.fecha_registro,
        unidad=item.unidad or None,
        gramos_unidad=item.gramos_unidad,
        **{c: _r1(getattr(item, c) or 0.0) for c in CAMPOS_100G},
        **{c: _r1(getattr(item, c)) if item.unidad else None for c in CAMPOS_UNIDAD},
        **{c: _r1(getattr(item, c)) for c in EXTRAS_100G},
        **{c: _r1(getattr(item, c)) if item.unidad else None for c in EXTRAS_UNIDAD}
    )


def _normalizar(nombre: str) -> str:
    return " ".join((nombre or "").strip().lower().split())


def _buscar_por_nombre(db, usuario_id: int, nombre: str) -> Optional[PantryDB]:
    buscado = _normalizar(nombre)
    existentes = db.query(PantryDB).filter(PantryDB.usuario_id == usuario_id).all()
    return next((i for i in existentes if _normalizar(i.nombre) == buscado), None)


def _poner_valores(item: PantryDB, alimento: AlimentoPantryEntrada) -> None:
    for c in CAMPOS_100G:
        setattr(item, c, getattr(alimento, c))
    unidad = (alimento.unidad or "").strip() or None
    item.unidad = unidad
    item.gramos_unidad = alimento.gramos_unidad if unidad else None
    for c, c100 in zip(CAMPOS_UNIDAD, CAMPOS_100G):
        valor = getattr(alimento, c)
        # Sin valores por unidad pero con su peso, salen de los de 100 g
        if valor is None and unidad and alimento.gramos_unidad:
            valor = getattr(alimento, c100) * alimento.gramos_unidad / 100
        setattr(item, c, _r1(valor or 0.0) if unidad else None)
    # Los opcionales se quedan vacíos si no se ponen (por unidad, salen de los de 100 g si se sabe el peso)
    for c in EXTRAS_100G:
        setattr(item, c, _r1(getattr(alimento, c)))
    for c, c100 in zip(EXTRAS_UNIDAD, EXTRAS_100G):
        valor = getattr(alimento, c)
        if valor is None and unidad and alimento.gramos_unidad and getattr(alimento, c100) is not None:
            valor = getattr(alimento, c100) * alimento.gramos_unidad / 100
        setattr(item, c, _r1(valor) if unidad else None)


def obtener_despensa(usuario_id: int) -> List[AlimentoPantry]:
    db = SessionLocal()
    try:
        items = db.query(PantryDB).filter(PantryDB.usuario_id == usuario_id).order_by(PantryDB.nombre).all()
        return [_a_modelo(i) for i in items]
    finally:
        db.close()


def agregar_alimento(alimento: AlimentoPantryEntrada, usuario_id: int) -> AlimentoPantry:
    """Añade un alimento a la despensa del usuario. Si ya existe uno con el mismo nombre, suma la cantidad
    y actualiza sus valores."""
    db = SessionLocal()
    try:
        item = _buscar_por_nombre(db, usuario_id, alimento.nombre)
        if item:
            item.cantidad_gramos = (item.cantidad_gramos or 0.0) + alimento.cantidad_gramos
        else:
            item = PantryDB(id=str(uuid.uuid4())[:8], usuario_id=usuario_id, nombre=alimento.nombre.strip(),
                            cantidad_gramos=alimento.cantidad_gramos)
            db.add(item)
        item.fecha_registro = date.today().isoformat()
        _poner_valores(item, alimento)
        db.commit()
        db.refresh(item)
        return _a_modelo(item)
    finally:
        db.close()


def actualizar_alimento(item_id: str, alimento: AlimentoPantryEntrada, usuario_id: int) -> Optional[AlimentoPantry]:
    """Edita un alimento de la despensa: nombre, ración (100 g o una unidad) y sus macros."""
    db = SessionLocal()
    try:
        item = db.query(PantryDB).filter(PantryDB.id == item_id, PantryDB.usuario_id == usuario_id).first()
        if not item:
            return None
        item.nombre = alimento.nombre.strip()
        item.cantidad_gramos = alimento.cantidad_gramos
        _poner_valores(item, alimento)
        db.commit()
        db.refresh(item)
        return _a_modelo(item)
    finally:
        db.close()


def esta_en_despensa(usuario_id: int, nombre: str) -> bool:
    db = SessionLocal()
    try:
        return _buscar_por_nombre(db, usuario_id, nombre) is not None
    finally:
        db.close()


def recordar_desde_registro(registro: RegistroConsumo, usuario_id: int, fecha: Optional[str] = None,
                            solo_nuevos: bool = False) -> Optional[AlimentoPantry]:
    """Guarda en la despensa un alimento que se acaba de apuntar en el Diario, con sus macros por 100 g
    (si se sabe cuánto pesaba) y/o por unidad (si se apuntó por unidades). Las recetas no se guardan.
    Con solo_nuevos, un alimento que ya está en la despensa no se toca (lo que apunta Claude)."""
    if (registro.origen or "").lower() == "receta":
        return None
    nombre = (registro.nombre or "").strip()
    unidad = (registro.unidad or "").strip() or None
    por_unidades = bool(unidad and registro.cantidad)
    if not nombre or not (registro.gramos or por_unidades):
        return None
    db = SessionLocal()
    try:
        item = _buscar_por_nombre(db, usuario_id, nombre)
        if item and solo_nuevos:
            return None
        if not item:
            item = PantryDB(id=str(uuid.uuid4())[:8], usuario_id=usuario_id, nombre=nombre[:120], cantidad_gramos=0.0)
            db.add(item)
        item.fecha_registro = fecha or date.today().isoformat()
        if registro.gramos:
            f = 100 / registro.gramos
            for c, campo in zip(CAMPOS_100G, CAMPOS_REGISTRO):
                setattr(item, c, _r1(getattr(registro, campo) * f))
            # Los opcionales solo se cambian si vienen en lo apuntado
            for c, campo in zip(EXTRAS_100G, EXTRAS_REGISTRO):
                if getattr(registro, campo) is not None:
                    setattr(item, c, _r1(getattr(registro, campo) * f))
        if por_unidades:
            item.unidad = unidad
            item.gramos_unidad = _r1(registro.gramos / registro.cantidad) if registro.gramos else item.gramos_unidad
            for c, campo in zip(CAMPOS_UNIDAD, CAMPOS_REGISTRO):
                setattr(item, c, _r1(getattr(registro, campo) / registro.cantidad))
            for c, campo in zip(EXTRAS_UNIDAD, EXTRAS_REGISTRO):
                if getattr(registro, campo) is not None:
                    setattr(item, c, _r1(getattr(registro, campo) / registro.cantidad))
        db.commit()
        db.refresh(item)
        return _a_modelo(item)
    finally:
        db.close()


def eliminar_item_pantry(item_id: str, usuario_id: int) -> bool:
    db = SessionLocal()
    try:
        item = db.query(PantryDB).filter(PantryDB.id == item_id, PantryDB.usuario_id == usuario_id).first()
        if item:
            db.delete(item)
            db.commit()
            return True
        return False
    finally:
        db.close()
