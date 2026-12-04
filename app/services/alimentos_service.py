"""Buscador de alimentos para añadirlos al diario: primero las recetas y la despensa del usuario
y después una base de alimentos comunes con valores medios por 100 g (tablas BEDCA / USDA)."""
import json
import unicodedata
from typing import List

from app.db.models import PantryDB, RecetaDB, RegistroConsumoDB
from app.db.session import SessionLocal
from app.models.recipe import IngredienteReceta
from app.models.food import AlimentoPor100g

# nombre, nombre en inglés, kcal, proteínas, carbohidratos, grasas (por 100 g)
BASE_ALIMENTOS = [
    ("Arroz blanco cocido", "White rice, cooked", 130, 2.7, 28.2, 0.3),
    ("Arroz blanco crudo", "White rice, raw", 358, 6.7, 79.0, 0.6),
    ("Arroz integral cocido", "Brown rice, cooked", 123, 2.7, 25.6, 1.0),
    ("Pasta cocida", "Pasta, cooked", 158, 5.8, 30.9, 0.9),
    ("Pasta cruda", "Pasta, raw", 359, 12.5, 72.0, 1.5),
    ("Pan blanco", "White bread", 265, 8.9, 49.0, 3.2),
    ("Pan integral", "Wholemeal bread", 247, 13.0, 41.0, 3.4),
    ("Copos de avena", "Rolled oats", 379, 13.2, 67.7, 6.5),
    ("Patata cocida", "Potato, boiled", 87, 1.9, 20.1, 0.1),
    ("Boniato asado", "Sweet potato, baked", 90, 2.0, 20.7, 0.2),
    ("Quinoa cocida", "Quinoa, cooked", 120, 4.4, 21.3, 1.9),
    ("Pechuga de pollo cruda", "Chicken breast, raw", 110, 23.1, 0.0, 1.6),
    ("Pechuga de pollo a la plancha", "Chicken breast, grilled", 165, 31.0, 0.0, 3.6),
    ("Muslo de pollo", "Chicken thigh", 177, 24.0, 0.0, 8.9),
    ("Pechuga de pavo", "Turkey breast", 104, 24.0, 0.0, 0.7),
    ("Ternera magra", "Lean beef", 131, 21.5, 0.0, 5.0),
    ("Carne picada de ternera", "Ground beef", 254, 17.2, 0.0, 20.0),
    ("Lomo de cerdo", "Pork loin", 143, 21.0, 0.0, 6.5),
    ("Jamón serrano", "Serrano ham", 241, 30.5, 0.0, 13.0),
    ("Jamón cocido", "Cooked ham", 113, 18.0, 1.5, 3.7),
    ("Salmón", "Salmon", 208, 20.4, 0.0, 13.4),
    ("Merluza", "Hake", 86, 17.8, 0.0, 1.3),
    ("Atún al natural (lata)", "Tuna in water (canned)", 116, 25.5, 0.0, 0.8),
    ("Atún en aceite (lata)", "Tuna in oil (canned)", 198, 29.1, 0.0, 8.2),
    ("Gambas", "Prawns", 85, 18.0, 0.9, 0.9),
    ("Huevo", "Egg", 143, 12.6, 0.7, 9.5),
    ("Clara de huevo", "Egg white", 52, 10.9, 0.7, 0.2),
    ("Tofu", "Tofu", 144, 15.8, 2.8, 8.7),
    ("Lentejas cocidas", "Lentils, cooked", 116, 9.0, 20.1, 0.4),
    ("Garbanzos cocidos", "Chickpeas, cooked", 164, 8.9, 27.4, 2.6),
    ("Alubias cocidas", "Beans, cooked", 127, 8.7, 22.8, 0.5),
    ("Leche entera", "Whole milk", 63, 3.2, 4.7, 3.6),
    ("Leche semidesnatada", "Semi-skimmed milk", 46, 3.3, 4.8, 1.6),
    ("Leche desnatada", "Skimmed milk", 34, 3.4, 4.9, 0.1),
    ("Bebida de avena", "Oat drink", 45, 0.5, 6.6, 1.5),
    ("Yogur natural", "Plain yogurt", 61, 3.5, 4.7, 3.3),
    ("Yogur griego", "Greek yogurt", 115, 6.4, 4.0, 8.4),
    ("Yogur proteico / skyr", "Skyr / protein yogurt", 63, 11.0, 4.0, 0.2),
    ("Queso fresco batido 0%", "Quark 0% fat", 50, 8.0, 3.8, 0.2),
    ("Queso fresco", "Fresh cheese", 174, 12.4, 2.5, 12.8),
    ("Queso curado", "Cured cheese", 402, 25.0, 1.3, 33.0),
    ("Mozzarella", "Mozzarella", 280, 22.2, 2.2, 20.3),
    ("Proteína whey (polvo)", "Whey protein (powder)", 380, 78.0, 6.0, 5.5),
    ("Tomate", "Tomato", 18, 0.9, 3.9, 0.2),
    ("Tomate triturado", "Crushed tomato", 32, 1.6, 5.4, 0.3),
    ("Tomate frito", "Tomato sauce", 74, 1.5, 9.4, 3.4),
    ("Lechuga", "Lettuce", 15, 1.4, 2.9, 0.2),
    ("Espinacas", "Spinach", 23, 2.9, 3.6, 0.4),
    ("Brócoli", "Broccoli", 34, 2.8, 6.6, 0.4),
    ("Calabacín", "Courgette", 17, 1.2, 3.1, 0.3),
    ("Pimiento", "Pepper", 26, 1.0, 6.0, 0.3),
    ("Cebolla", "Onion", 40, 1.1, 9.3, 0.1),
    ("Zanahoria", "Carrot", 41, 0.9, 9.6, 0.2),
    ("Champiñones", "Mushrooms", 22, 3.1, 3.3, 0.3),
    ("Plátano", "Banana", 89, 1.1, 22.8, 0.3),
    ("Manzana", "Apple", 52, 0.3, 13.8, 0.2),
    ("Naranja", "Orange", 47, 0.9, 11.8, 0.1),
    ("Fresas", "Strawberries", 32, 0.7, 7.7, 0.3),
    ("Arándanos", "Blueberries", 57, 0.7, 14.5, 0.3),
    ("Kiwi", "Kiwi", 61, 1.1, 14.7, 0.5),
    ("Aguacate", "Avocado", 160, 2.0, 8.5, 14.7),
    ("Aceite de oliva", "Olive oil", 884, 0.0, 0.0, 100.0),
    ("Mantequilla", "Butter", 717, 0.9, 0.1, 81.1),
    ("Crema de cacahuete", "Peanut butter", 588, 25.1, 20.0, 50.4),
    ("Almendras", "Almonds", 579, 21.2, 21.6, 49.9),
    ("Nueces", "Walnuts", 654, 15.2, 13.7, 65.2),
    ("Chocolate negro 85%", "Dark chocolate 85%", 600, 11.0, 19.0, 50.0),
    ("Miel", "Honey", 304, 0.3, 82.4, 0.0),
    ("Azúcar", "Sugar", 387, 0.0, 100.0, 0.0),
]


# Alimentos de la base que se comen por unidades: unidad, unidad en inglés y peso medio de una unidad (g).
# Sus macros por unidad son fijos: 1 huevo es 1 huevo, pese lo que pese.
UNIDADES_BASE = {
    "Huevo": ("huevo", "egg", 60),
    "Clara de huevo": ("clara", "egg white", 33),
    "Plátano": ("plátano", "banana", 120),
    "Manzana": ("manzana", "apple", 180),
    "Naranja": ("naranja", "orange", 150),
    "Kiwi": ("kiwi", "kiwi", 75),
    "Aceite de oliva": ("cucharada", "tablespoon", 10),
    "Crema de cacahuete": ("cucharada", "tablespoon", 16),
    "Miel": ("cucharada", "tablespoon", 21),
    "Mantequilla": ("cucharadita", "teaspoon", 5),
    "Pan blanco": ("rebanada", "slice", 30),
    "Pan integral": ("rebanada", "slice", 30),
    "Yogur natural": ("yogur", "yogurt", 125),
    "Yogur griego": ("yogur", "yogurt", 125),
}


def _normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", (texto or "").lower())
    return "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn").strip()


def _coincide(consulta: str, *nombres: str) -> bool:
    """Todas las palabras de la búsqueda aparecen en alguno de los nombres ('pollo plancha', 'arroz coc')."""
    palabras = _normalizar(consulta).split()
    return any(all(p in _normalizar(n) for p in palabras) for n in nombres if n)


def _gramos_receta(receta: RecetaDB):
    try:
        ingredientes = json.loads(receta.ingredientes or "[]")
        total = sum(float(i.get("cantidad_gramos") or 0) for i in ingredientes)
    except (ValueError, TypeError, AttributeError):
        return None
    return round(total, 1) if total > 0 else None


def _ingredientes_receta(receta: RecetaDB):
    """Ingredientes del plato con sus macros (los de platos antiguos, solo con nombre y gramos, no sirven para editarlo)."""
    try:
        lista = [IngredienteReceta(**i) for i in json.loads(receta.ingredientes or "[]")]
    except (ValueError, TypeError):
        return None
    return lista if lista and all(i.con_macros() for i in lista) else None


def _receta(r: RecetaDB) -> AlimentoPor100g:
    """Una receta se añade por raciones: sus totales son los de una ración (la receta entera)."""
    return AlimentoPor100g(nombre=r.nombre, origen="receta", receta_id=str(r.id), por_racion=True,
                           ingredientes=_ingredientes_receta(r),
                           gramos_racion=_gramos_receta(r), calorias_100g=r.calorias_totales or 0.0,
                           proteinas_100g=r.proteinas_totales or 0.0, carbohidratos_100g=r.carbohidratos_totales or 0.0,
                           grasas_100g=r.grasas_totales or 0.0)


def listar_recetas(usuario_id: int) -> List[AlimentoPor100g]:
    db = SessionLocal()
    try:
        return [_receta(r) for r in db.query(RecetaDB).filter(RecetaDB.usuario_id == usuario_id).order_by(RecetaDB.nombre).all()]
    finally:
        db.close()


def recientes(usuario_id: int, limite: int = 40) -> List[AlimentoPor100g]:
    """Alimentos de la despensa del más reciente al más antiguo: lo último que has apuntado (a mano o con Claude)."""
    db = SessionLocal()
    try:
        items = db.query(PantryDB).filter(PantryDB.usuario_id == usuario_id).all()
        ultimos = db.query(RegistroConsumoDB.nombre).filter(RegistroConsumoDB.usuario_id == usuario_id).order_by(
            RegistroConsumoDB.id.desc()).limit(400).all()
    finally:
        db.close()
    por_nombre = {_normalizar(p.nombre): p for p in items}
    orden = []
    # Primero en el orden en que se apuntaron (los platos no están en la despensa y no salen)
    for (nombre,) in ultimos:
        p = por_nombre.pop(_normalizar(nombre or ""), None)
        if p:
            orden.append(p)
    # Luego el resto de la despensa (añadidos a mano o por Claude sin apuntarlos)
    orden += sorted(por_nombre.values(), key=lambda p: (p.fecha_registro or "", p.nombre or ""), reverse=True)
    return [_de_despensa(p) for p in orden[:limite]]


def buscar_alimentos(consulta: str, usuario_id: int, limite: int = 12) -> List[AlimentoPor100g]:
    consulta = (consulta or "").strip()
    if not consulta:
        # Sin texto: las recetas del usuario, para elegirlas con un toque al abrir el «+»
        return listar_recetas(usuario_id)[:limite]
    db = SessionLocal()
    try:
        despensa = db.query(PantryDB).filter(PantryDB.usuario_id == usuario_id).all()
        recetas = db.query(RecetaDB).filter(RecetaDB.usuario_id == usuario_id).order_by(RecetaDB.nombre).all()
    finally:
        db.close()

    resultados = [_receta(r) for r in recetas if _coincide(consulta, r.nombre)]
    propios = [_de_despensa(p) for p in despensa if _coincide(consulta, p.nombre)]
    resultados += propios
    # Un alimento común que ya está en la despensa sale solo una vez: con los valores de la despensa
    ya = {_normalizar(a.nombre) for a in propios}
    resultados += [
        _de_base(fila) for fila in BASE_ALIMENTOS
        if _coincide(consulta, fila[0], fila[1]) and _normalizar(fila[0]) not in ya and _normalizar(fila[1]) not in ya
    ]
    return resultados[:limite]


def _de_despensa(p: PantryDB) -> AlimentoPor100g:
    unidad = (p.unidad or "").strip() or None
    return AlimentoPor100g(
        nombre=p.nombre, origen="despensa", id_despensa=str(p.id), calorias_100g=p.calorias_100g or 0.0,
        proteinas_100g=p.proteinas_100g or 0.0, carbohidratos_100g=p.carbohidratos_100g or 0.0,
        grasas_100g=p.grasas_100g or 0.0, unidad=unidad, gramos_unidad=p.gramos_unidad if unidad else None,
        calorias_unidad=(p.calorias_unidad or 0.0) if unidad else None,
        proteinas_unidad=(p.proteinas_unidad or 0.0) if unidad else None,
        carbohidratos_unidad=(p.carbohidratos_unidad or 0.0) if unidad else None,
        grasas_unidad=(p.grasas_unidad or 0.0) if unidad else None,
        saturadas_100g=p.saturadas_100g, azucares_100g=p.azucares_100g, fibra_100g=p.fibra_100g,
        saturadas_unidad=p.saturadas_unidad if unidad else None, azucares_unidad=p.azucares_unidad if unidad else None,
        fibra_unidad=p.fibra_unidad if unidad else None)


def _de_base(fila) -> AlimentoPor100g:
    es, en, kcal, prot, carb, gras = fila
    extra = {}
    if es in UNIDADES_BASE:
        unidad, unidad_en, g = UNIDADES_BASE[es]
        f = g / 100
        extra = dict(unidad=unidad, unidad_en=unidad_en, gramos_unidad=g, calorias_unidad=round(kcal * f, 1),
                     proteinas_unidad=round(prot * f, 1), carbohidratos_unidad=round(carb * f, 1),
                     grasas_unidad=round(gras * f, 1))
    return AlimentoPor100g(nombre=es, nombre_en=en, origen="base", calorias_100g=kcal, proteinas_100g=prot,
                           carbohidratos_100g=carb, grasas_100g=gras, **extra)
