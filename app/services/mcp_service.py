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
from app.models.recipe import IngredienteReceta, RecetaCrear, sumar_ingredientes
from app.services import alimentos_service, daily_service, pantry_service, plan_service, recipe_service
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
    "sin apuntar nada en el Diario, usa guardar_en_despensa. Para cambiar la cantidad de algo ya apuntado (p. ej. 'añade 1 g más de miel' "
    "o 'eran 150 g, no 200') o moverlo a otra comida, usa editar_registro con su id de resumen_dia: no apuntes una línea aparte "
    "ni lo borres para apuntarlo de nuevo. Usa resumen_dia para ver lo que lleva y lo que le falta. "
    "Sus platos (recetas, por ración) se ven con ver_platos, se crean con crear_plato (con sus ingredientes y cantidades, "
    "o con sus macros a mano; p. ej. cuando diseñéis un plato juntos y quiera guardarlo con un nombre) y se cambian con "
    "editar_plato (nombre, ingredientes, cantidades). Guardar un plato no lo apunta en el Diario."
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


def _id_registro(args: dict) -> int:
    try:
        return int(args.get("registro_id"))
    except (TypeError, ValueError):
        raise ErrorHerramienta("'registro_id' debe ser el número (id) del registro, de resumen_dia.")


def _factor_cantidad(r: RegistroConsumo, args: dict) -> float:
    """Cuántas veces la cantidad apuntada es la nueva (13 g de miel que eran 12 g: 13/12)."""
    gramos = _numero(args, "gramos", 0.1, 9999)
    unidades = _numero(args, "unidades", 0.05, 500)
    sumar_g = _numero(args, "sumar_gramos", -9999, 9999)
    sumar_u = _numero(args, "sumar_unidades", -500, 500)
    multiplicar = _numero(args, "multiplicar", 0.01, 100)
    pedidos = [v for v in (gramos, unidades, sumar_g, sumar_u, multiplicar) if v is not None]
    if len(pedidos) > 1:
        raise ErrorHerramienta("Indica solo una forma de cambiar la cantidad: gramos, unidades, sumar_gramos, sumar_unidades o multiplicar.")
    if not pedidos:
        return 1.0
    if multiplicar is not None:
        return multiplicar
    if sumar_g is not None or gramos is not None:
        if not r.gramos:
            if r.unidad and r.cantidad:
                raise ErrorHerramienta(f"'{r.nombre}' va por unidades ({r.cantidad:g} {r.unidad}) y no se sabe su peso: usa 'unidades' o 'sumar_unidades'.")
            raise ErrorHerramienta(f"'{r.nombre}' se apuntó sin gramos: usa 'multiplicar' (p. ej. 1.5 para la mitad más).")
        nuevo = r.gramos + sumar_g if sumar_g is not None else gramos
        if nuevo < 0.1:
            raise ErrorHerramienta(f"Quedarían {nuevo:g} g de '{r.nombre}'. Para quitarlo entero usa eliminar_registro.")
        return nuevo / r.gramos
    if not (r.unidad and r.cantidad):
        raise ErrorHerramienta(f"'{r.nombre}' no va por unidades: usa 'gramos' o 'sumar_gramos'.")
    nuevo = r.cantidad + sumar_u if sumar_u is not None else unidades
    if nuevo < 0.05:
        raise ErrorHerramienta(f"Quedarían {nuevo:g} {r.unidad} de '{r.nombre}'. Para quitarlo entero usa eliminar_registro.")
    return nuevo / r.cantidad


def _escalar_ingrediente_registro(i, f: float):
    """Como _escalar_ingrediente, pero respetando los ingredientes sin macros (apuntados a mano en la app)."""
    return i.model_copy(update={
        "cantidad_gramos": round((i.cantidad_gramos or 0) * f, 1),
        "cantidad": round(i.cantidad * f, 2) if i.cantidad else None,
        **{c: round(getattr(i, c) * f, 1) for c in _MACROS if getattr(i, c) is not None}})


def editar_registro(usuario_id: int, args: dict) -> dict:
    registro_id = _id_registro(args)
    encontrado = daily_service.obtener_registro_consumo(registro_id, usuario_id)
    if not encontrado:
        raise ErrorHerramienta(f"No hay ningún registro tuyo con id {registro_id}.")
    r, fecha = encontrado
    f = _factor_cantidad(r, args)
    comida = r.comida
    if args.get("comida") is not None and str(args.get("comida")).strip():
        comida = _comida_del_plan(args.get("comida"), _comidas_del_dia(usuario_id, fecha))
    if f == 1.0 and comida == r.comida:
        raise ErrorHerramienta("No hay nada que cambiar: indica la nueva cantidad (gramos, unidades, sumar_gramos, "
                               "sumar_unidades o multiplicar) o la 'comida' a la que moverlo.")
    antes = _registro(r)
    # Todo cambia en proporción: macros, opcionales (saturadas, azúcares, fibra) e ingredientes del plato
    datos = r.model_copy(update={
        "comida": comida,
        "gramos": round(r.gramos * f, 1) if r.gramos else None,
        "cantidad": round(r.cantidad * f, 2) if r.unidad and r.cantidad else None,
        **{c: round(getattr(r, c) * f, 1) for c in _MACROS},
        **{e: round(getattr(r, e) * f, 1) for e in _EXTRAS if getattr(r, e) is not None},
        "ingredientes": [_escalar_ingrediente_registro(i, f) for i in r.ingredientes] if r.ingredientes and f != 1.0 else r.ingredientes,
    })
    actualizado = daily_service.actualizar_registro_consumo(registro_id, datos, usuario_id)
    resumen = daily_service.obtener_resumen_diario(usuario_id, fecha=fecha)
    return {"fecha": fecha, "antes": antes, "ahora": _registro(actualizado), "dia": _totales(resumen)}


# ---------- platos ----------
_MACROS = ("calorias", "proteinas", "carbohidratos", "grasas")
_KCAL_G = {"proteinas": 4, "carbohidratos": 4, "grasas": 9}


def _plato(r) -> dict:
    """Un plato (por ración) como lo ve Claude."""
    datos = {"id": r.id, "nombre": r.nombre,
             "por_racion": {"calorias": _r1(r.calorias_totales), "proteinas": _r1(r.proteinas_totales),
                            "carbohidratos": _r1(r.carbohidratos_totales), "grasas": _r1(r.grasas_totales)},
             "con_ingredientes": bool(sumar_ingredientes(r.ingredientes))}
    if r.ingredientes:
        datos["ingredientes"] = [{k: v for k, v in {
            "nombre": i.nombre, "gramos": _r1(i.cantidad_gramos) or None, "unidad": i.unidad, "unidades": i.cantidad,
            **{c: _r1(getattr(i, c)) for c in _MACROS}}.items() if v is not None} for i in r.ingredientes]
    if r.descripcion:
        datos["descripcion"] = r.descripcion
    if r.pasos:
        datos["pasos"] = r.pasos
    return datos


def _texto_lista(valor, campo: str, maximo: int = 40) -> Optional[List[str]]:
    if valor is None:
        return None
    if isinstance(valor, str):
        valor = [p for p in valor.split("\n")]
    if not isinstance(valor, list):
        raise ErrorHerramienta(f"'{campo}' debe ser una lista de textos.")
    return [str(p).strip()[:500] for p in valor if str(p).strip()][:maximo]


def _buscar_plato(usuario_id: int, ref) -> Any:
    """Un plato del usuario por su id o su nombre (exacto o parte única de él)."""
    texto = str(ref or "").strip()
    if not texto:
        raise ErrorHerramienta("Indica el plato con 'plato' (su nombre o su id, de ver_platos).")
    platos = recipe_service.obtener_todas_las_recetas(usuario_id)
    for p in platos:
        if str(p.id) == texto:
            return p
    buscado = _normalizar(texto)
    exactos = [p for p in platos if _normalizar(p.nombre) == buscado]
    if exactos:
        return exactos[0]
    parecidos = [p for p in platos if alimentos_service._coincide(texto, p.nombre)]
    if len(parecidos) == 1:
        return parecidos[0]
    if parecidos:
        raise ErrorHerramienta(f"'{texto}' puede ser varios platos: {', '.join(p.nombre for p in parecidos[:8])}. Usa el nombre exacto.")
    raise ErrorHerramienta(f"No tienes ningún plato llamado '{texto}'. Usa ver_platos para ver los que hay.")


def _nombre_libre(usuario_id: int, nombre: str, salvo_id: Optional[str] = None) -> str:
    nombre = str(nombre or "").strip()[:120]
    if not nombre:
        raise ErrorHerramienta("El plato necesita un 'nombre'.")
    repetido = next((p for p in recipe_service.obtener_todas_las_recetas(usuario_id)
                     if _normalizar(p.nombre) == _normalizar(nombre) and str(p.id) != str(salvo_id)), None)
    if repetido:
        raise ErrorHerramienta(f"Ya tienes un plato llamado '{repetido.nombre}' (id {repetido.id}). "
                               "Para cambiarlo usa editar_plato; si es otro, ponle otro nombre.")
    return nombre


def _macros_manuales(datos: dict) -> Optional[dict]:
    """Macros por ración puestos a mano: con tres de los cuatro se calcula el que falta (kcal = 4·P + 4·C + 9·G)."""
    if not isinstance(datos, dict):
        raise ErrorHerramienta("'macros' debe ser un objeto con calorias, proteinas, carbohidratos y grasas.")
    m = {c: _numero(datos, c, 0, 20000) for c in _MACROS}
    faltan = [c for c, v in m.items() if v is None]
    if len(faltan) > 1:
        raise ErrorHerramienta("En 'macros' hacen falta al menos tres de los cuatro valores (calorias, proteinas, carbohidratos, grasas).")
    if faltan == ["calorias"]:
        m["calorias"] = sum(m[c] * k for c, k in _KCAL_G.items())
    elif faltan:
        c = faltan[0]
        resto = m["calorias"] - sum(m[x] * k for x, k in _KCAL_G.items() if x != c)
        m[c] = max(0.0, resto / _KCAL_G[c])
    return {c: round(v, 1) for c, v in m.items()}


def _preparar_ingredientes(usuario_id: int, items, raciones: float = 1.0) -> tuple:
    """Ingredientes de una ración del plato y los alimentos que hay que guardar en la despensa.
    Cada ingrediente se resuelve como en registrar_alimentos (despensa, platos, base o valores propios)."""
    if not isinstance(items, list):
        raise ErrorHerramienta("'ingredientes' debe ser una lista.")
    if len(items) > 60:
        raise ErrorHerramienta("Como mucho 60 ingredientes por plato.")
    ingredientes, para_despensa, errores = [], [], []
    for item in items:
        try:
            if not isinstance(item, dict):
                raise ErrorHerramienta("Cada ingrediente debe ser un objeto.")
            r = _preparar(usuario_id, item, None)
        except ErrorHerramienta as exc:
            errores.append(str(exc))
            continue
        if r.origen != "receta":
            para_despensa.append(r)
        ingredientes.append(IngredienteReceta(
            nombre=r.nombre, cantidad_gramos=round((r.gramos or 0) / raciones, 1), unidad=r.unidad,
            cantidad=round(r.cantidad / raciones, 2) if r.unidad and r.cantidad else None,
            **{c: round(getattr(r, c) / raciones, 1) for c in _MACROS}))
    if errores:
        raise ErrorHerramienta("No se ha guardado nada. " + " ".join(errores))
    return ingredientes, para_despensa


def _guardar_en_despensa_nuevos(usuario_id: int, registros) -> List[str]:
    guardados = []
    for r in registros:
        if not pantry_service.esta_en_despensa(usuario_id, r.nombre) and \
                pantry_service.recordar_desde_registro(r, usuario_id, solo_nuevos=True):
            guardados.append(r.nombre)
    return guardados


def _raciones(args: dict) -> float:
    return _numero(args, "raciones", 0.1, 100) or 1.0


def _datos_plato(nombre: str, ingredientes, macros: Optional[dict], base=None, args: Optional[dict] = None) -> RecetaCrear:
    args = args or {}
    totales = sumar_ingredientes(ingredientes) if ingredientes else None
    if totales is None:
        totales = macros or (None if base is None else {"calorias": base.calorias_totales, "proteinas": base.proteinas_totales,
                                                         "carbohidratos": base.carbohidratos_totales, "grasas": base.grasas_totales})
    if totales is None:
        raise ErrorHerramienta("El plato necesita 'ingredientes' (con sus cantidades) o sus 'macros' por ración.")
    descripcion = args.get("descripcion")
    pasos = _texto_lista(args.get("pasos"), "pasos")
    return RecetaCrear(
        nombre=nombre,
        descripcion=(str(descripcion).strip()[:2000] if descripcion is not None else (base.descripcion if base else "")),
        calorias_totales=totales["calorias"], proteinas_totales=totales["proteinas"],
        carbohidratos_totales=totales["carbohidratos"], grasas_totales=totales["grasas"],
        tiempo_preparacion_min=base.tiempo_preparacion_min if base else 15,
        utensilios_necesarios=base.utensilios_necesarios if base else ["Sartén"],
        ingredientes=ingredientes or [],
        pasos=pasos if pasos is not None else (base.pasos if base else []),
    )


def ver_platos(usuario_id: int, args: dict) -> dict:
    texto = str(args.get("texto") or "").strip()
    platos = recipe_service.obtener_todas_las_recetas(usuario_id)
    if texto:
        platos = [p for p in platos if alimentos_service._coincide(texto, p.nombre)]
    return {"platos": [_plato(p) for p in platos],
            "nota": "Macros por ración. Para apuntar uno en el Diario usa registrar_alimentos con su nombre (y 'raciones')."}


def crear_plato(usuario_id: int, args: dict) -> dict:
    nombre = _nombre_libre(usuario_id, args.get("nombre"))
    raciones = _raciones(args)
    ingredientes, para_despensa = [], []
    if args.get("ingredientes"):
        ingredientes, para_despensa = _preparar_ingredientes(usuario_id, args["ingredientes"], raciones)
    macros = None
    if args.get("macros") is not None:
        if ingredientes:
            raise ErrorHerramienta("Usa 'ingredientes' o 'macros', no los dos: con ingredientes los macros se suman solos.")
        macros = _macros_manuales(args["macros"])
    datos = _datos_plato(nombre, ingredientes, macros, args=args)
    plato = recipe_service.crear_nueva_receta(datos, usuario_id)
    guardados = _guardar_en_despensa_nuevos(usuario_id, para_despensa)
    respuesta = {"creado": _plato(plato)}
    if guardados:
        respuesta["guardados_en_despensa"] = guardados
    return respuesta


def _indice_ingrediente(ingredientes, nombre) -> int:
    buscado = _normalizar(str(nombre or ""))
    if not buscado:
        raise ErrorHerramienta("Cada ingrediente a cambiar o quitar necesita su 'nombre'.")
    for n, i in enumerate(ingredientes):
        if _normalizar(i.nombre) == buscado:
            return n
    parecidos = [n for n, i in enumerate(ingredientes) if alimentos_service._coincide(str(nombre), i.nombre)]
    if len(parecidos) == 1:
        return parecidos[0]
    nombres = ", ".join(i.nombre for i in ingredientes) or "ninguno"
    raise ErrorHerramienta(f"El plato no tiene el ingrediente '{nombre}'. Tiene: {nombres}.")


def _nueva_cantidad(i, item: dict):
    """El mismo ingrediente con otra cantidad (sus macros cambian en proporción)."""
    gramos = _numero(item, "gramos", 0.1, 9999)
    unidades = _numero(item, "unidades", 0.05, 500)
    if unidades is not None and i.unidad and i.cantidad:
        f = unidades / i.cantidad
    elif gramos is not None and i.cantidad_gramos:
        f = gramos / i.cantidad_gramos
    elif gramos is None and unidades is None:
        raise ErrorHerramienta(f"'{i.nombre}': indica sus nuevos 'gramos' (o 'unidades').")
    else:
        como = f"por unidades ({i.unidad}): usa 'unidades'" if i.unidad else "por gramos: usa 'gramos'"
        raise ErrorHerramienta(f"'{i.nombre}' va {como}.")
    nuevo = _escalar_ingrediente(i, f)
    if gramos is not None and not i.unidad:
        nuevo = nuevo.model_copy(update={"cantidad_gramos": round(gramos, 1)})
    return nuevo


def editar_plato(usuario_id: int, args: dict) -> dict:
    plato = _buscar_plato(usuario_id, args.get("plato"))
    nombre = plato.nombre
    if args.get("nuevo_nombre"):
        nombre = _nombre_libre(usuario_id, args["nuevo_nombre"], salvo_id=plato.id)
    raciones = _raciones(args)
    ingredientes = list(plato.ingredientes or [])
    para_despensa, macros = [], None

    if args.get("macros") is not None:
        if any(args.get(k) for k in ("ingredientes", "anadir", "cambiar", "quitar")):
            raise ErrorHerramienta("Con 'macros' el plato pasa a macros a mano: no cambies ingredientes en la misma llamada.")
        macros, ingredientes = _macros_manuales(args["macros"]), []
    elif args.get("ingredientes") is not None:
        if any(args.get(k) for k in ("anadir", "cambiar", "quitar")):
            raise ErrorHerramienta("'ingredientes' sustituye la lista entera: no uses también anadir, cambiar o quitar.")
        ingredientes, para_despensa = _preparar_ingredientes(usuario_id, args["ingredientes"], raciones)
        if not ingredientes:
            raise ErrorHerramienta("'ingredientes' no puede estar vacía: para ponerle macros a mano usa 'macros'.")
    else:
        errores = []
        for item in (args.get("quitar") or []):
            try:
                nombre_i = item.get("nombre") if isinstance(item, dict) else item
                ingredientes.pop(_indice_ingrediente(ingredientes, nombre_i))
            except ErrorHerramienta as exc:
                errores.append(str(exc))
        for item in (args.get("cambiar") or []):
            try:
                if not isinstance(item, dict):
                    raise ErrorHerramienta("Cada ingrediente a cambiar debe ser un objeto con 'nombre' y 'gramos' o 'unidades'.")
                n = _indice_ingrediente(ingredientes, item.get("nombre"))
                ingredientes[n] = _nueva_cantidad(ingredientes[n], item)
            except ErrorHerramienta as exc:
                errores.append(str(exc))
        if args.get("anadir"):
            try:
                nuevos, para_despensa = _preparar_ingredientes(usuario_id, args["anadir"], raciones)
                for i in nuevos:
                    try:
                        # Si ya estaba, se sustituye por el nuevo
                        ingredientes[_indice_ingrediente(ingredientes, i.nombre)] = i
                    except ErrorHerramienta:
                        ingredientes.append(i)
            except ErrorHerramienta as exc:
                errores.append(str(exc).replace("No se ha guardado nada. ", ""))
        if errores:
            raise ErrorHerramienta("No se ha cambiado nada. " + " ".join(errores))
        if (args.get("quitar") or args.get("cambiar") or args.get("anadir")) and ingredientes \
                and not sumar_ingredientes(ingredientes):
            raise ErrorHerramienta("Este plato tiene ingredientes sin macros (de una versión antigua): "
                                   "pásale la lista entera con 'ingredientes' o sus 'macros'.")
        if not ingredientes and plato.ingredientes and args.get("quitar"):
            raise ErrorHerramienta("No se puede quitar todos los ingredientes: pon sus 'macros' a mano o borra el plato.")

    # Sin ingredientes con macros (solo cambia el nombre, la descripción...) conserva los macros que tenía
    datos = _datos_plato(nombre, ingredientes, macros, base=plato, args=args)
    actualizado = recipe_service.actualizar_receta(plato.id, datos, usuario_id)
    guardados = _guardar_en_despensa_nuevos(usuario_id, para_despensa)
    respuesta = {"actualizado": _plato(actualizado),
                 "nota": "Lo que ya estaba apuntado en el Diario con este plato no cambia."}
    if guardados:
        respuesta["guardados_en_despensa"] = guardados
    return respuesta


def eliminar_plato(usuario_id: int, args: dict) -> dict:
    plato = _buscar_plato(usuario_id, args.get("plato"))
    recipe_service.eliminar_receta(plato.id, usuario_id)
    return {"eliminado": {"id": plato.id, "nombre": plato.nombre},
            "nota": "Lo que ya estaba apuntado en el Diario con este plato no cambia."}


_FECHA = {"type": "string", "description": "Día en formato YYYY-MM-DD. Por defecto, hoy."}
_NUM = {"type": "number", "minimum": 0}
_DESC_EXTRAS = {"saturadas": "grasas saturadas en g (parte de las grasas)",
                "azucares": "azúcares en g (parte de los carbohidratos)", "fibra": "fibra en g"}
_ESQUEMA_EXTRAS_100G = {f"{e}_100g": {**_NUM, "description": f"Opcional, por 100 g: {d}."} for e, d in _DESC_EXTRAS.items()}

_ESQUEMA_INGREDIENTE = {
    "type": "object",
    "properties": {
        "nombre": {"type": "string", "description": "Ingrediente, p. ej. 'Ñoquis de patata', 'Pechuga de pollo', 'Tomate triturado'."},
        "gramos": {"type": "number", "exclusiveMinimum": 0, "description": "Gramos del ingrediente (obligatorio salvo si va por unidades o con macros totales)."},
        "unidades": {"type": "number", "exclusiveMinimum": 0, "description": "Ingredientes por unidad (huevo, cucharada...): cuántas."},
        "unidad": {"type": "string", "description": "Con macros totales y 'unidades': nombre de la unidad para guardarlo por unidad en la despensa."},
        "calorias_100g": _NUM, "proteinas_100g": _NUM, "carbohidratos_100g": _NUM, "grasas_100g": _NUM,
        "calorias": {**_NUM, "description": "Macros totales de esta cantidad (en lugar de buscarlo)."},
        "proteinas": _NUM, "carbohidratos": _NUM, "grasas": _NUM,
        **_ESQUEMA_EXTRAS_100G,
    },
    "required": ["nombre"],
}
_ESQUEMA_MACROS = {
    "type": "object",
    "description": "Macros de una ración puestos a mano (sin ingredientes). Con tres de los cuatro se calcula el que falta.",
    "properties": {"calorias": _NUM, "proteinas": _NUM, "carbohidratos": _NUM, "grasas": _NUM},
}
_ESQUEMA_RACIONES = {"type": "number", "exclusiveMinimum": 0,
                     "description": "Raciones que salen con las cantidades de los ingredientes dados (por defecto 1); el plato se guarda por ración."}
_ESQUEMA_PLATO_REF = {"type": "string", "description": "Nombre del plato (o su id, de ver_platos)."}
_ESQUEMA_PASOS = {"type": "array", "items": {"type": "string"}, "description": "Pasos de elaboración (opcional)."}

HERRAMIENTAS = {
    "registrar_alimentos": {
        "funcion": registrar_alimentos,
        "titulo": "Apuntar comida en el Diario",
        "descripcion": (
            "Apunta en el Diario de NutriAI lo que ha comido el usuario. Para cada alimento basta con el nombre "
            "y los gramos (o las unidades si va por unidades, p. ej. 2 huevos): los macros salen de su despensa, "
            "de sus recetas (por raciones) o de la base de NutriAI. Si el alimento no está, pasa sus valores por "
            "100 g (con los gramos) o por unidad; si no estaba en su despensa, se guarda ahí para la próxima vez. "
            "Si algo falla (alimento ambiguo, comida que no es de ese día...) no se apunta nada y el error explica qué corregir. "
            "Si el usuario pide más (o menos) de algo que ya está apuntado ese día en esa comida (\"añade 1 g más de miel\"), "
            "no lo apuntes otra vez: usa editar_registro para cambiar la cantidad de esa línea."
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
        "descripcion": "Borra un alimento apuntado en el Diario, por su id (sale en resumen_dia y en registrar_alimentos). Úsalo para quitar algo apuntado por error; para cambiar su cantidad o su comida usa editar_registro.",
        "esquema": {"type": "object", "properties": {"registro_id": {"type": "integer"}}, "required": ["registro_id"]},
        "anotaciones": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
    },
    "editar_registro": {
        "funcion": editar_registro,
        "titulo": "Cambiar la cantidad de algo apuntado",
        "descripcion": (
            "Cambia un alimento ya apuntado en el Diario, por su id (sale en resumen_dia y en registrar_alimentos): "
            "su cantidad y/o la comida en la que está. Úsalo siempre que el usuario pida más o menos de algo que ya "
            "tiene apuntado (\"añade 1 g más de miel\": sumar_gramos 1; \"eran 150 g\": gramos 150; \"un huevo más\": "
            "sumar_unidades 1) en vez de apuntar una línea aparte. Calorías, macros, saturadas, azúcares, fibra e "
            "ingredientes del plato cambian en proporción. 'comida' lo mueve a otra comida de ese día. "
            "Para quitarlo entero usa eliminar_registro."
        ),
        "esquema": {
            "type": "object",
            "properties": {
                "registro_id": {"type": "integer", "description": "Id del registro (de resumen_dia)."},
                "gramos": {"type": "number", "exclusiveMinimum": 0, "description": "Nueva cantidad total en gramos."},
                "sumar_gramos": {"type": "number", "description": "Gramos que se suman a lo apuntado (negativo para restar)."},
                "unidades": {"type": "number", "exclusiveMinimum": 0, "description": "Nuevo total de unidades (alimentos por unidad: huevo, cucharada...)."},
                "sumar_unidades": {"type": "number", "description": "Unidades que se suman a lo apuntado (negativo para restar)."},
                "multiplicar": {"type": "number", "exclusiveMinimum": 0, "description": "Multiplica la cantidad (p. ej. 2 = el doble, 0.5 = la mitad); para lo apuntado sin gramos ni unidades."},
                "comida": {"type": "string", "description": "Comida del día a la que se mueve (Desayuno, Comida, Cena...)."},
            },
            "required": ["registro_id"],
        },
        "anotaciones": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    },
    "ver_platos": {
        "funcion": ver_platos,
        "titulo": "Ver los platos",
        "descripcion": "Lista los platos (recetas) del usuario con sus macros por ración y sus ingredientes con cantidades. Con texto, solo los que coinciden.",
        "esquema": {"type": "object", "properties": {"texto": {"type": "string", "description": "Palabras del nombre del plato (opcional)."}}},
        "anotaciones": {"readOnlyHint": True, "openWorldHint": False},
    },
    "crear_plato": {
        "funcion": crear_plato,
        "titulo": "Crear un plato",
        "descripcion": (
            "Guarda un plato nuevo en la pestaña Platos de NutriAI (no apunta nada en el Diario). Dos formas: "
            "con 'ingredientes' (nombre y gramos o unidades de cada uno; los macros salen de su despensa, sus platos "
            "o la base de NutriAI, o pasa sus valores por 100 g si no están; los que no estaban se guardan en su despensa) "
            "y el plato suma sus macros; o con 'macros' por ración a mano. Si las cantidades son para varias raciones, "
            "indica 'raciones'. Si ya hay un plato con ese nombre da error: usa editar_plato."
        ),
        "esquema": {
            "type": "object",
            "properties": {
                "nombre": {"type": "string", "description": "Nombre del plato, p. ej. 'Ñoquis con pollo y tomate'."},
                "ingredientes": {"type": "array", "minItems": 1, "maxItems": 60, "items": _ESQUEMA_INGREDIENTE},
                "raciones": _ESQUEMA_RACIONES,
                "macros": _ESQUEMA_MACROS,
                "descripcion": {"type": "string"},
                "pasos": _ESQUEMA_PASOS,
            },
            "required": ["nombre"],
        },
        "anotaciones": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    },
    "editar_plato": {
        "funcion": editar_plato,
        "titulo": "Editar un plato",
        "descripcion": (
            "Cambia un plato guardado: nombre ('nuevo_nombre'), ingredientes, macros, descripción o pasos. Para los "
            "ingredientes: 'anadir' (nuevos, como en crear_plato; si ya estaba se sustituye), 'cambiar' (cantidad de uno "
            "que ya tiene: nombre + gramos o unidades, sus macros cambian en proporción), 'quitar' (nombres), o "
            "'ingredientes' para sustituir la lista entera. 'macros' lo pasa a macros a mano. Lo que no indiques no cambia, "
            "y lo ya apuntado en el Diario tampoco. Si algo falla no se cambia nada."
        ),
        "esquema": {
            "type": "object",
            "properties": {
                "plato": _ESQUEMA_PLATO_REF,
                "nuevo_nombre": {"type": "string"},
                "anadir": {"type": "array", "items": _ESQUEMA_INGREDIENTE, "description": "Ingredientes que se añaden."},
                "cambiar": {"type": "array", "items": {"type": "object", "properties": {
                    "nombre": {"type": "string"}, "gramos": {"type": "number", "exclusiveMinimum": 0},
                    "unidades": {"type": "number", "exclusiveMinimum": 0}}, "required": ["nombre"]},
                    "description": "Nueva cantidad de ingredientes que ya tiene."},
                "quitar": {"type": "array", "items": {"type": "string"}, "description": "Nombres de ingredientes que se quitan."},
                "ingredientes": {"type": "array", "minItems": 1, "maxItems": 60, "items": _ESQUEMA_INGREDIENTE,
                                 "description": "Lista entera nueva de ingredientes (sustituye a la que tiene)."},
                "raciones": {**_ESQUEMA_RACIONES, "description": "Raciones que salen con las cantidades de 'ingredientes' o 'anadir' (por defecto 1)."},
                "macros": _ESQUEMA_MACROS,
                "descripcion": {"type": "string"},
                "pasos": _ESQUEMA_PASOS,
            },
            "required": ["plato"],
        },
        "anotaciones": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    },
    "eliminar_plato": {
        "funcion": eliminar_plato,
        "titulo": "Borrar un plato",
        "descripcion": "Borra un plato guardado (pide confirmación al usuario antes). Lo ya apuntado en el Diario no cambia.",
        "esquema": {"type": "object", "properties": {"plato": _ESQUEMA_PLATO_REF}, "required": ["plato"]},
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
