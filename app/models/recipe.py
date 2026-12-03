from pydantic import BaseModel, Field
from typing import List, Optional, Union


class IngredienteReceta(BaseModel):
    """Ingrediente de un plato. Con sus macros (los de esa cantidad), el plato suma los de todos sus
    ingredientes y, apuntado en el Diario, se puede cambiar la cantidad de cada uno."""
    nombre: str = Field(..., min_length=1, max_length=120, description="Nombre del ingrediente")
    cantidad_gramos: float = Field(default=0.0, ge=0, lt=100000, description="Gramos del ingrediente (0 si va solo por unidades y no se sabe su peso)")
    unidad: Optional[str] = Field(default=None, max_length=30, description="Si va por unidades: huevo, cucharada...")
    cantidad: Optional[float] = Field(default=None, gt=0, lt=10000, description="Cuántas unidades, si va por unidades")
    calorias: Optional[float] = Field(default=None, ge=0, description="Calorías de esta cantidad")
    proteinas: Optional[float] = Field(default=None, ge=0)
    carbohidratos: Optional[float] = Field(default=None, ge=0)
    grasas: Optional[float] = Field(default=None, ge=0)

    def con_macros(self) -> bool:
        return None not in (self.calorias, self.proteinas, self.carbohidratos, self.grasas)


def sumar_ingredientes(ingredientes) -> Optional[dict]:
    """Totales de un plato con ingredientes con macros; None si no tiene o alguno no los trae."""
    if not ingredientes or not all(i.con_macros() for i in ingredientes):
        return None
    return {c: round(sum(getattr(i, c) for i in ingredientes), 1) for c in ("calorias", "proteinas", "carbohidratos", "grasas")}


class RecetaCrear(BaseModel):
    nombre: str = Field(..., description="Nombre de la receta")
    descripcion: Optional[str] = Field(default="", description="Descripción o instrucciones breves")
    calorias_totales: float = Field(..., description="Calorías totales de la porción")
    proteinas_totales: float = Field(..., description="Proteínas totales en gramos")
    carbohidratos_totales: float = Field(..., description="Carbohidratos totales en gramos")
    grasas_totales: float = Field(..., description="Grasas totales en gramos")
    tiempo_preparacion_min: int = Field(default=15, description="Tiempo de preparación en minutos")
    utensilios_necesarios: List[str] = Field(default=["Sartén"], description="Lista de utensilios o electrodomésticos necesarios")
    ingredientes: Optional[List[IngredienteReceta]] = Field(
        default=[], max_length=60,
        description="Ingredientes del plato con sus cantidades; si traen sus macros, los totales del plato son su suma")
    pasos: Optional[List[str]] = Field(default=[], description="Pasos de elaboración para el modo cocina (si un paso menciona 'X min' se ofrece un temporizador)")


class Receta(RecetaCrear):
    id: Union[str, int] = Field(..., description="ID único de la receta (acepta texto o número)")


# Alias para garantizar compatibilidad con imports en main.py y recipe_service.py
RecetaEntrada = RecetaCrear
RecetaSalida = Receta