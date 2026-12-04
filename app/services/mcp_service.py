"""Servidor MCP de NutriAI: las herramientas que usa Claude para leer y apuntar comidas en el Diario.

Transporte «Streamable HTTP» sin estado: cada POST a /mcp lleva un mensaje JSON-RPC y se responde con JSON.
Todas las herramientas trabajan solo con los datos del usuario dueño del token.
"""
import json
from datetime import date
from typing import Any, Dict, List, Optional

from app.db.session import SessionLocal
from app.models.daily import RegistroConsumo
from app.models.pantry import AlimentoPantryEntrada
from app.services import alimentos_service, daily_service, pantry_service, plan_service
from app.services.alimentos_service import _normalizar

VERSIONES = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
INFO_SERVIDOR = {"name": "nutriai", "title": "NutriAI Studio", "version": "1.0.0"}
INSTRUCCIONES = (
    "NutriAI es el diario de comidas y macros del usuario. Cuando diga lo que ha comido, apúntalo con "
    "registrar_alimentos (gramos o unidades de cada alimento y la comida del día: Desayuno, Comida, Cena...; las del día pueden diferir del plan si el usuario las editó). "
    "Los alimentos salen primero de su despensa (lo que ya ha comido otras veces, con sus macros por 100 g o "
    "por unidad, p. ej. 1 huevo), luego de sus recetas y de una base común: usa buscar_alimento si dudas. "
    "Los alimentos por unidad se apuntan con 'unidades' (2 huevos = unidades: 2). "
    "Si un alimento es ambiguo (p. ej. arroz cocido o crudo), la herramienta devuelve las opciones: "
    "elige la evidente o pregunta al usuario. Si no está en NutriAI, pasa sus valores por 100 g (con los gramos) "
    "o por unidad; lo que no estaba en su despensa se guarda ahí solo. Para guardar alimentos en la despensa "
    "sin apuntar nada en el Diario, usa guardar_en_despensa. Usa resumen_dia para ver lo que lleva y lo que le falta."
)


class ErrorHerramienta(Exception):
    """Error que Claude debe ver (isError=true) para corregir la llamada o preguntar al usuario."""


# ---------- utilidades ----------
def _fecha(valor: Optional[str]) -> str:
    if not valor:
        return date.today().isoformat()
    try:
        return date.fromisoformat(str(valor)).isoformat()
    except ValueError:
        raise ErrorHerramienta(f"Fecha inválida '{valor}': usa el formato YYYY-MM-DD.")


def _r1(x: Optional[float]) -> Optional[float]:
    return None if x is None else round(float(x), 1)


def _numero(item: dict, campo: str, minimo: float = 0.0, maximo: float = 100000.0) -> Optional[float]:
    valor = item.get(campo)
    if valor is None:
        return None
    try:
        valor = float(valor)
    except (TypeError, ValueError):
        raise ErrorHerramienta(f"'{campo}' debe ser un número.")
    if not minimo <= valor <= maximo:
        raise ErrorHerramienta(f"'{campo}' fuera de rango ({valor}).")
    return valor


def _comidas_del_dia(usuario_id: int, fecha: str) -> List[str]:
    db = SessionLocal()
    try:
        return plan_service.comidas_del_dia(db, usuario_id, fecha)
    finally:
        db.close()


def _comida_del_plan(nombre: Optional[str], comidas: List[str]) -> Optional[str]:
    if nombre is None or not str(nombre).strip():
        return None
    buscada = _normalizar(str(nombre))
    for c in comidas:
        if _normalizar(c) == buscada:
            return c
    raise ErrorHerramienta(
        f"'{nombre}' no es una comida de ese día. Usa una de estas: {', '.join(comidas)}."
    )


# ---------- herramientas ----------
def buscar_alimento(usuario_id: int, args: dict) -> dict:
    texto = str(args.get("texto") or "").strip()
    resultados = alimentos_service.buscar_alimentos(texto, usuario_id, limite=15)
    return {
        "resultados": [_resultado_busqueda(a) for a in resultados],
        "nota": ("Valores por 100 g (o por ración en recetas). Los que tienen 'por_unidad' se comen por unidades "
                 "(1 huevo, 1 cucharada...): apúntalos con 'unidades'. Si no aparece, registrar_alimentos acepta valores propios."),
    }


# Opcionales: grasas saturadas (de las grasas), azúcares y fibra (de los carbohidratos)
_EXTRAS = ("saturadas", "azucares", "fibra")


def _extras(alimento, sufijo: str, f: float) -> dict:
    """Los opcionales de un alimento ya guardado, para la cantidad comida (los que no se saben no se ponen)."""
    return {e: getattr(alimento, f"{e}{sufijo}") * f for e in _EXTRAS if getattr(alimento, f"{e}{sufijo}") is not None}


def _resultado_busqueda(a) -> dict:
    datos = {
        "nombre": a.nombre,
        "nombre_en": a.nombre_en,
        "origen": a.origen,
        "por": "ración" if a.por_racion else "100 g",
        "gramos_racion": a.gramos_racion,
        "calorias": _r1(a.calorias_100g),
        "proteinas": _r1(a.proteinas_100g),
        "carbohidratos": _r1(a.carbohidratos_100g),
        "grasas": _r1(a.grasas_100g),
    }
    if a.unidad:
        datos["por_unidad"] = {
            "unidad": a.unidad, "gramos_unidad": a.gramos_unidad, "calorias": _r1(a.calorias_unidad),
            "proteinas": _r1(a.proteinas_unidad), "carbohidratos": _r1(a.carbohidratos_unidad), "grasas": _r1(a.grasas_unidad),
            **{e: _r1(getattr(a, f"{e}_unidad")) for e in _EXTRAS if getattr(a, f"{e}_unidad") is not None},
        }
    # Opcionales: solo si se saben
    datos.update({e: _r1(getattr(a, f"{e}_100g")) for e in _EXTRAS if getattr(a, f"{e}_100g") is not None})
    return datos


def _elegir_alimento(usuario_id: int, nombre: str):
    resultados = alimentos_service.buscar_alimentos(nombre, usuario_id, limite=50)
    buscado = _normalizar(nombre)
    exactos = [a for a in resultados if buscado in (_normalizar(a.nombre), _normalizar(a.nombre_en or ""))]
    if exactos:
        return exactos[0]
    if len(resultados) == 1:
        return resultados[0]
    if not resultados:
        raise ErrorHerramienta(
            f"'{nombre}' no está en NutriAI. Vuelve a llamar con sus valores por 100 g "
            "(calorias_100g, proteinas_100g, carbohidratos_100g, grasas_100g) y los gramos, "
            "o con sus macros totales (calorias, proteinas, carbohidratos, grasas)."
        )
    opciones = ", ".join(a.nombre for a in resultados[:8])
    raise ErrorHerramienta(f"'{nombre}' es ambiguo. Usa el nombre exacto de una de estas opciones: {opciones}.")


def _escalar_ingrediente(i, f: float):
    return i.model_copy(update={
        "cantidad_gramos": round((i.cantidad_gramos or 0) * f, 1),
        "cantidad": round(i.cantidad * f, 2) if i.cantidad else None,
        **{c: round(getattr(i, c) * f, 1) for c in ("calorias", "proteinas", "carbohidratos", "grasas")}})


def _preparar(usuario_id: int, item: dict, comida: Optional[str]) -> RegistroConsumo:
    ingredientes = None
    nombre = str(item.get("nombre") or "").strip()
    if not nombre:
        raise ErrorHerramienta("Cada alimento necesita un 'nombre'.")
    gramos = _numero(item, "gramos", 0.1, 9999)
    raciones = _numero(item, "raciones", 0.05, 100)
    unidades = _numero(item, "unidades", 0.05, 500)
    unidad = str(item.get("unidad") or "").strip()[:30] or None
    totales = [_numero(item, c) for c in ("calorias", "proteinas", "carbohidratos", "grasas")]
    por100 = [_numero(item, c) for c in ("calorias_100g", "proteinas_100g", "carbohidratos_100g", "grasas_100g")]
    origen = "claude"
    extras = {}

    if any(v is not None for v in totales):
        # Macros totales que da Claude (un plato de restaurante, una etiqueta...)
        if any(v is None for v in totales):
            raise ErrorHerramienta(f"'{nombre}': con macros totales hacen falta los cuatro (calorias, proteinas, carbohidratos, grasas).")
        kcal, prot, carb, gras = totales
        extras = {e: v for e in _EXTRAS if (v := _numero(item, e)) is not None}
        if not (unidad and unidades):
            unidad = unidades = None
    elif any(v is not None for v in por100):
        if any(v is None for v in por100):
            raise ErrorHerramienta(f"'{nombre}': con valores por 100 g hacen falta los cuatro.")
        if gramos is None:
            raise ErrorHerramienta(f"'{nombre}': indica los gramos que se ha comido.")
        f = gramos / 100
        kcal, prot, carb, gras = (v * f for v in por100)
        extras = {e: v * f for e in _EXTRAS if (v := _numero(item, f"{e}_100g")) is not None}
        unidad = unidades = None
    else:
        alimento = _elegir_alimento(usuario_id, nombre)
        nombre = alimento.nombre
        unidad = None
        if alimento.por_racion:
            origen = "receta"
            raciones = raciones or unidades
            if raciones is None and gramos is not None and alimento.gramos_racion:
                raciones = gramos / alimento.gramos_racion
            raciones = raciones or 1.0
            if gramos is None and alimento.gramos_racion:
                gramos = alimento.gramos_racion * raciones
            if gramos is None and raciones != 1:
                # Sin peso conocido, las raciones van en el nombre, como en la app
                nombre = f"{nombre} · {raciones:g} raciones"
            kcal, prot, carb, gras = (alimento.calorias_100g * raciones, alimento.proteinas_100g * raciones,
                                      alimento.carbohidratos_100g * raciones, alimento.grasas_100g * raciones)
            if alimento.ingredientes:
                # Se guardan sus ingredientes para poder cambiarlos solo ese día
                ingredientes = [_escalar_ingrediente(i, raciones) for i in alimento.ingredientes]
        elif alimento.unidad and (unidades is not None or raciones is not None or gramos is None):
            # Alimento por unidades (1 huevo es 1 huevo, pese lo que pese)
            unidades = unidades or raciones
            if unidades is None:
                raise ErrorHerramienta(f"'{nombre}' va por unidades ({alimento.unidad}): indica cuántas con 'unidades'.")
            unidad = alimento.unidad
            if gramos is None and alimento.gramos_unidad:
                gramos = alimento.gramos_unidad * unidades
            kcal, prot, carb, gras = (alimento.calorias_unidad * unidades, alimento.proteinas_unidad * unidades,
                                      alimento.carbohidratos_unidad * unidades, alimento.grasas_unidad * unidades)
            extras = _extras(alimento, "_unidad", unidades)
        else:
            if gramos is None:
                raise ErrorHerramienta(f"'{nombre}': indica los gramos que se ha comido.")
            if not any((alimento.calorias_100g, alimento.proteinas_100g, alimento.carbohidratos_100g, alimento.grasas_100g)) \
                    and alimento.unidad and alimento.gramos_unidad:
                # Solo se saben sus valores por unidad: los gramos se pasan a unidades
                unidad, unidades = alimento.unidad, gramos / alimento.gramos_unidad
                kcal, prot, carb, gras = (alimento.calorias_unidad * unidades, alimento.proteinas_unidad * unidades,
                                          alimento.carbohidratos_unidad * unidades, alimento.grasas_unidad * unidades)
                extras = _extras(alimento, "_unidad", unidades)
            else:
                f = gramos / 100
                kcal, prot, carb, gras = (alimento.calorias_100g * f, alimento.proteinas_100g * f,
                                          alimento.carbohidratos_100g * f, alimento.grasas_100g * f)
                extras = _extras(alimento, "_100g", f)

    return RegistroConsumo(nombre=nombre[:120], calorias=round(kcal, 1), proteinas=round(prot, 1),
                           carbohidratos=round(carb, 1), grasas=round(gras, 1), comida=comida,
                           gramos=round(gramos, 1) if gramos else None, unidad=unidad,
                           cantidad=round(unidades, 2) if unidad and unidades else None, origen=origen,
                           ingredientes=ingredientes, **{e: round(v, 1) for e, v in extras.items()})


def _totales(resumen) -> dict:
    return {
        "consumido": {"calorias": resumen.calorias_totales, "proteinas": resumen.proteinas_totales,
                      "carbohidratos": resumen.carbohidratos_totales, "grasas": resumen.grasas_totales},
        "objetivo": {"calorias": resumen.objetivos.calorias_objetivo, "proteinas": resumen.objetivos.proteinas_objetivo,
                     "carbohidratos": resumen.objetivos.carbohidratos_objetivo, "grasas": resumen.objetivos.grasas_objetivo},
        "restante": {"calorias": resumen.calorias_restantes, "proteinas": resumen.proteinas_restantes,
                     "carbohidratos": resumen.carbohidratos_restantes, "grasas": resumen.grasas_restantes},
    }


def _registro(r: RegistroConsumo) -> dict:
    datos = {"id": r.id, "nombre": r.nombre, "comida": r.comida, "gramos": r.gramos, "calorias": r.calorias,
             "proteinas": r.proteinas, "carbohidratos": r.carbohidratos, "grasas": r.grasas}
    datos.update({e: getattr(r, e) for e in _EXTRAS if getattr(r, e) is not None})
    if r.unidad:
        datos.update(unidad=r.unidad, unidades=r.cantidad)
    if r.ingredientes:
        datos["ingredientes"] = [{"nombre": i.nombre, "gramos": i.cantidad_gramos or None, "unidad": i.unidad,
                                  "unidades": i.cantidad, "calorias": i.calorias} for i in r.ingredientes]
    return datos


def registrar_alimentos(usuario_id: int, args: dict) -> dict:
    fecha = _fecha(args.get("fecha"))
    alimentos = args.get("alimentos")
    if not isinstance(alimentos, list) or not alimentos:
        raise ErrorHerramienta("'alimentos' debe ser una lista con al menos un alimento.")
    if len(alimentos) > 30:
        raise ErrorHerramienta("Como mucho 30 alimentos por llamada.")
    comidas = _comidas_del_dia(usuario_id, fecha)
    comida_general = args.get("comida")

    # Primero se valida todo: si algo falla no se apunta nada (y repetir la llamada no duplica)
    preparados, errores = [], []
    for item in alimentos:
        if not isinstance(item, dict):
            errores.append("Cada alimento debe ser un objeto.")
            continue
        try:
            comida = _comida_del_plan(item.get("comida", comida_general), comidas)
            preparados.append(_preparar(usuario_id, item, comida))
        except ErrorHerramienta as exc:
            errores.append(str(exc))
    if errores:
        raise ErrorHerramienta("No se ha apuntado nada. " + " ".join(errores))

    nuevos = [r.nombre for r in preparados if r.origen != "receta" and not pantry_service.esta_en_despensa(usuario_id, r.nombre)]
    registrados = [daily_service.registrar_consumo(r, usuario_id, fecha=fecha) for r in preparados]
    resumen = daily_service.obtener_resumen_diario(usuario_id, fecha=fecha)
    datos = {"fecha": fecha, "registrados": [_registro(r) for r in registrados], "dia": _totales(resumen)}
    guardados = [n for n in nuevos if pantry_service.esta_en_despensa(usuario_id, n)]
    if guardados:
        datos["guardados_en_despensa"] = guardados
    return datos


_CAMPOS_100G = ("calorias_100g", "proteinas_100g", "carbohidratos_100g", "grasas_100g")
_CAMPOS_UNIDAD = ("calorias_unidad", "proteinas_unidad", "carbohidratos_unidad", "grasas_unidad")


def _preparar_despensa(usuario_id: int, item: dict) -> AlimentoPantryEntrada:
    nombre = str(item.get("nombre") or "").strip()[:120]
    if not nombre:
        raise ErrorHerramienta("Cada alimento necesita un 'nombre'.")
    unidad = str(item.get("unidad") or "").strip()[:30] or None
    gramos_unidad = _numero(item, "gramos_unidad", 0.1, 4999)
    por100 = [_numero(item, c, 0, 1000) for c in _CAMPOS_100G]
    poru = [_numero(item, c, 0, 5000) for c in _CAMPOS_UNIDAD]
    tiene100, tieneu = any(v is not None for v in por100), any(v is not None for v in poru)
    if tiene100 and any(v is None for v in por100):
        raise ErrorHerramienta(f"'{nombre}': con valores por 100 g hacen falta los cuatro.")
    if tieneu and any(v is None for v in poru):
        raise ErrorHerramienta(f"'{nombre}': con valores por unidad hacen falta los cuatro.")
    if tieneu and not unidad:
        raise ErrorHerramienta(f"'{nombre}': con valores por unidad indica la 'unidad' (huevo, cucharada...).")
    base = None
    if not tiene100 and not tieneu:
        # Solo el nombre: se copia de la base de NutriAI
        base = _elegir_alimento(usuario_id, nombre)
        if base.por_racion:
            raise ErrorHerramienta(f"'{nombre}' es una receta: las recetas no van en la despensa.")
        if base.origen == "despensa":
            raise ErrorHerramienta(f"'{base.nombre}' ya está en la despensa. Para cambiarlo, pasa sus valores.")
        nombre, por100 = base.nombre, [base.calorias_100g, base.proteinas_100g, base.carbohidratos_100g, base.grasas_100g]
        if not unidad and base.unidad:
            unidad, gramos_unidad = base.unidad, base.gramos_unidad
            poru = [base.calorias_unidad, base.proteinas_unidad, base.carbohidratos_unidad, base.grasas_unidad]
    if unidad and not tieneu and gramos_unidad is None and not any(v is not None for v in poru):
        raise ErrorHerramienta(f"'{nombre}': por unidad hacen falta sus valores por unidad o los 'gramos_unidad'.")
    if not tiene100 and tieneu and gramos_unidad:
        # Con el peso de la unidad también se saben sus valores por 100 g
        por100 = [v * 100 / gramos_unidad for v in poru]
    datos = {"nombre": nombre, "cantidad_gramos": 0.0, "unidad": unidad, "gramos_unidad": gramos_unidad}
    datos.update({c: round(v or 0.0, 1) for c, v in zip(_CAMPOS_100G, por100)})
    if unidad:
        datos.update({c: (None if v is None else round(v, 1)) for c, v in zip(_CAMPOS_UNIDAD, poru)})
    # Opcionales: grasas saturadas, azúcares y fibra (por 100 g y/o por unidad), o los de la base si los tiene
    for e in _EXTRAS:
        v100, vu = _numero(item, f"{e}_100g", 0, 1000), _numero(item, f"{e}_unidad", 0, 5000)
        if base is not None and v100 is None and vu is None:
            v100, vu = getattr(base, f"{e}_100g"), getattr(base, f"{e}_unidad")
        if v100 is None and vu is not None and gramos_unidad:
            v100 = vu * 100 / gramos_unidad
        datos[f"{e}_100g"] = None if v100 is None else round(v100, 1)
        if unidad:
            datos[f"{e}_unidad"] = None if vu is None else round(vu, 1)
    return AlimentoPantryEntrada(**datos)


def guardar_en_despensa(usuario_id: int, args: dict) -> dict:
    alimentos = args.get("alimentos")
    if not isinstance(alimentos, list) or not alimentos:
        raise ErrorHerramienta("'alimentos' debe ser una lista con al menos un alimento.")
    if len(alimentos) > 30:
        raise ErrorHerramienta("Como mucho 30 alimentos por llamada.")
    preparados, errores = [], []
    for item in alimentos:
        try:
            if not isinstance(item, dict):
                raise ErrorHerramienta("Cada alimento debe ser un objeto.")
            preparados.append(_preparar_despensa(usuario_id, item))
        except ErrorHerramienta as exc:
            errores.append(str(exc))
    if errores:
        raise ErrorHerramienta("No se ha guardado nada. " + " ".join(errores))
    guardados = []
    for a in preparados:
        existia = pantry_service.esta_en_despensa(usuario_id, a.nombre)
        g = pantry_service.agregar_alimento(a, usuario_id)
        datos = {"id": g.id, "nombre": g.nombre, "estado": "actualizado" if existia else "nuevo",
                 "por_100g": {c[:-5]: getattr(g, c) for c in _CAMPOS_100G}}
        datos["por_100g"].update({e: getattr(g, f"{e}_100g") for e in _EXTRAS if getattr(g, f"{e}_100g") is not None})
        if g.unidad:
            datos["por_unidad"] = {"unidad": g.unidad, "gramos": g.gramos_unidad,
                                   **{c[:-7]: getattr(g, c) for c in _CAMPOS_UNIDAD},
                                   **{e: getattr(g, f"{e}_unidad") for e in _EXTRAS if getattr(g, f"{e}_unidad") is not None}}
        guardados.append(datos)
    return {"guardados": guardados}


def resumen_dia(usuario_id: int, args: dict) -> dict:
    fecha = _fecha(args.get("fecha"))
    resumen = daily_service.obtener_resumen_diario(usuario_id, fecha=fecha)
    comidas = resumen.plan.comidas if resumen.plan else []
    por_comida: Dict[str, List[dict]] = {c: [] for c in comidas}
    sin_comida = []
    for r in resumen.registros:
        destino = next((c for c in comidas if r.comida and _normalizar(c) == _normalizar(r.comida)), None)
        (por_comida[destino] if destino else sin_comida).append(_registro(r))
    datos = {
        "fecha": fecha,
        "plan": resumen.plan.nombre if resumen.plan else None,
        "dia_libre": resumen.dia_libre,
        "comidas_del_plan": comidas,
        "registros_por_comida": por_comida,
        **_totales(resumen),
    }
    if sin_comida:
        datos["otros_registros"] = sin_comida
    return datos


def eliminar_registro(usuario_id: int, args: dict) -> dict:
    try:
        registro_id = int(args.get("registro_id"))
    except (TypeError, ValueError):
        raise ErrorHerramienta("'registro_id' debe ser el número (id) del registro, de resumen_dia.")
    if not daily_service.eliminar_registro_consumo(registro_id, usuario_id):
        raise ErrorHerramienta(f"No hay ningún registro tuyo con id {registro_id}.")
    return {"eliminado": registro_id}


_FECHA = {"type": "string", "description": "Día en formato YYYY-MM-DD. Por defecto, hoy."}
_NUM = {"type": "number", "minimum": 0}
_DESC_EXTRAS = {"saturadas": "grasas saturadas en g (parte de las grasas)",
                "azucares": "azúcares en g (parte de los carbohidratos)", "fibra": "fibra en g"}
_ESQUEMA_EXTRAS_100G = {f"{e}_100g": {**_NUM, "description": f"Opcional, por 100 g: {d}."} for e, d in _DESC_EXTRAS.items()}

HERRAMIENTAS = {
    "registrar_alimentos": {
        "funcion": registrar_alimentos,
        "titulo": "Apuntar comida en el Diario",
        "descripcion": (
            "Apunta en el Diario de NutriAI lo que ha comido el usuario. Para cada alimento basta con el nombre "
            "y los gramos (o las unidades si va por unidades, p. ej. 2 huevos): los macros salen de su despensa, "
            "de sus recetas (por raciones) o de la base de NutriAI. Si el alimento no está, pasa sus valores por "
            "100 g (con los gramos) o por unidad; si no estaba en su despensa, se guarda ahí para la próxima vez. "
            "Si algo falla (alimento ambiguo, comida que no es de ese día...) no se apunta nada y el error explica qué corregir."
        ),
        "esquema": {
            "type": "object",
            "properties": {
                "alimentos": {
                    "type": "array", "minItems": 1, "maxItems": 30,
                    "items": {
                        "type": "object",
                        "properties": {
                            "nombre": {"type": "string", "description": "Alimento o receta, p. ej. 'Arroz blanco cocido', 'Pechuga de pollo a la plancha'."},
                            "gramos": {"type": "number", "exclusiveMinimum": 0, "description": "Gramos comidos (obligatorio salvo recetas o macros totales)."},
                            "raciones": {"type": "number", "exclusiveMinimum": 0, "description": "Solo recetas: raciones comidas (por defecto 1)."},
                            "unidades": {"type": "number", "exclusiveMinimum": 0, "description": "Alimentos por unidad (huevo, cucharada, rebanada...): cuántas unidades."},
                            "unidad": {"type": "string", "description": "Con macros totales y 'unidades': nombre de la unidad (p. ej. 'galleta') para guardarlo por unidad en la despensa."},
                            "comida": {"type": "string", "description": "Comida del día para este alimento, si es distinta de la general."},
                            "calorias_100g": _NUM, "proteinas_100g": _NUM, "carbohidratos_100g": _NUM, "grasas_100g": _NUM,
                            "calorias": {**_NUM, "description": "Macros totales de lo comido (en lugar de buscarlo)."},
                            "proteinas": _NUM, "carbohidratos": _NUM, "grasas": _NUM,
                            **_ESQUEMA_EXTRAS_100G,
                            **{e: {**_NUM, "description": f"Opcional, total de lo comido: {d}."} for e, d in _DESC_EXTRAS.items()},
                        },
                        "required": ["nombre"],
                    },
                },
                "comida": {"type": "string", "description": "Comida del día (Desayuno, Comida, Cena...). Las de cada día salen en resumen_dia (comidas_del_plan) y pueden estar editadas solo ese día."},
                "fecha": _FECHA,
            },
            "required": ["alimentos"],
        },
        "anotaciones": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    },
    "guardar_en_despensa": {
        "funcion": guardar_en_despensa,
        "titulo": "Guardar alimentos en la despensa",
        "descripcion": (
            "Guarda alimentos en la despensa de NutriAI sin apuntar nada en el Diario, para usarlos después. "
            "Cada alimento va por 100 g (calorias_100g...) o por unidad (unidad + calorias_unidad..., p. ej. 1 huevo, "
            "1 cucharada; gramos_unidad es opcional). Con solo el nombre se copia de la base de NutriAI. "
            "Si ya estaba en la despensa, se actualizan sus valores."
        ),
        "esquema": {
            "type": "object",
            "properties": {
                "alimentos": {
                    "type": "array", "minItems": 1, "maxItems": 30,
                    "items": {
                        "type": "object",
                        "properties": {
                            "nombre": {"type": "string"},
                            "calorias_100g": _NUM, "proteinas_100g": _NUM, "carbohidratos_100g": _NUM, "grasas_100g": _NUM,
                            "unidad": {"type": "string", "description": "Ración por unidad: huevo, cucharada, rebanada... Sin ella va por 100 g."},
                            "gramos_unidad": {"type": "number", "exclusiveMinimum": 0, "description": "Peso de una unidad, si se sabe."},
                            "calorias_unidad": _NUM, "proteinas_unidad": _NUM, "carbohidratos_unidad": _NUM, "grasas_unidad": _NUM,
                            **_ESQUEMA_EXTRAS_100G,
                            **{f"{e}_unidad": {**_NUM, "description": f"Opcional, por unidad: {d}."} for e, d in _DESC_EXTRAS.items()},
                        },
                        "required": ["nombre"],
                    },
                },
            },
            "required": ["alimentos"],
        },
        "anotaciones": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    "resumen_dia": {
        "funcion": resumen_dia,
        "titulo": "Ver el Diario de un día",
        "descripcion": "Lo que lleva comido el usuario un día (por comidas, con el id de cada registro), su objetivo de calorías y macros según el plan de ese día y lo que le falta.",
        "esquema": {"type": "object", "properties": {"fecha": _FECHA}},
        "anotaciones": {"readOnlyHint": True, "openWorldHint": False},
    },
    "buscar_alimento": {
        "funcion": buscar_alimento,
        "titulo": "Buscar alimento",
        "descripcion": "Busca alimentos en NutriAI: la despensa del usuario (lo que ya ha comido, por 100 g o por unidad), sus recetas (por ración) y una base común. Sin texto, lista sus recetas.",
        "esquema": {"type": "object", "properties": {"texto": {"type": "string", "description": "Palabras del alimento, en español o inglés."}}},
        "anotaciones": {"readOnlyHint": True, "openWorldHint": False},
    },
    "eliminar_registro": {
        "funcion": eliminar_registro,
        "titulo": "Borrar un registro del Diario",
        "descripcion": "Borra un alimento apuntado en el Diario, por su id (sale en resumen_dia y en registrar_alimentos). Úsalo para corregir errores.",
        "esquema": {"type": "object", "properties": {"registro_id": {"type": "integer"}}, "required": ["registro_id"]},
        "anotaciones": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
    },
}


def lista_herramientas() -> List[dict]:
    return [
        {"name": nombre, "title": h["titulo"], "description": h["descripcion"], "inputSchema": h["esquema"],
         "annotations": {"title": h["titulo"], **h["anotaciones"]}}
        for nombre, h in HERRAMIENTAS.items()
    ]


# ---------- JSON-RPC ----------
def _error(id_, codigo: int, mensaje: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": codigo, "message": mensaje}}


def _resultado(id_, resultado: dict) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": resultado}


def llamar_herramienta(usuario_id: int, nombre: str, args: Any) -> dict:
    herramienta = HERRAMIENTAS.get(nombre)
    if not herramienta:
        raise KeyError(nombre)
    try:
        datos = herramienta["funcion"](usuario_id, args if isinstance(args, dict) else {})
    except ErrorHerramienta as exc:
        return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    return {"content": [{"type": "text", "text": json.dumps(datos, ensure_ascii=False)}], "structuredContent": datos}


def procesar_mensaje(usuario_id: int, mensaje: Any) -> Optional[dict]:
    """Respuesta a un mensaje JSON-RPC, o None si es una notificación o una respuesta."""
    if not isinstance(mensaje, dict) or mensaje.get("jsonrpc") != "2.0":
        return _error(None, -32600, "Invalid Request")
    if "method" not in mensaje:
        return None  # respuesta del cliente a algo nuestro: no pedimos nada, se ignora
    metodo, id_ = mensaje.get("method"), mensaje.get("id")
    es_notificacion = "id" not in mensaje
    params = mensaje.get("params") or {}
    if es_notificacion:
        return None

    if metodo == "initialize":
        pedida = params.get("protocolVersion") if isinstance(params, dict) else None
        return _resultado(id_, {
            "protocolVersion": pedida if pedida in VERSIONES else VERSIONES[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": INFO_SERVIDOR,
            "instructions": INSTRUCCIONES,
        })
    if metodo == "ping":
        return _resultado(id_, {})
    if metodo == "tools/list":
        return _resultado(id_, {"tools": lista_herramientas()})
    if metodo == "tools/call":
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return _error(id_, -32602, "Falta el nombre de la herramienta")
        try:
            return _resultado(id_, llamar_herramienta(usuario_id, params["name"], params.get("arguments") or {}))
        except KeyError:
            return _error(id_, -32602, f"Herramienta desconocida: {params['name']}")
    if metodo in ("resources/list", "prompts/list"):
        return _resultado(id_, {"resources": []} if metodo == "resources/list" else {"prompts": []})
    return _error(id_, -32601, f"Método no soportado: {metodo}")
