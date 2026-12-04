from app.models.recipe import IngredienteReceta
from pydantic import BaseModel, Field
from typing import List, Optional


class AlimentoPor100g(BaseModel):
    """Alimento del buscador del diario: valores por 100 g para calcular los macros de los gramos que se coman."""
    nombre: str
    nombre_en: Optional[str] = Field(default=None, description="Nombre en inglés (solo alimentos de la base)")
    origen: str = Field(..., description="'despensa' (tus alimentos), 'receta' (tus recetas) o 'base' (alimentos comunes)")
    id_despensa: Optional[str] = Field(default=None, description="Solo alimentos de la despensa")
    receta_id: Optional[str] = Field(default=None, description="Solo recetas")
    por_racion: bool = Field(default=False, description="True en recetas: los valores *_100g son de una ración (la receta entera)")
    gramos_racion: Optional[float] = Field(default=None, description="Peso de una ración, si la receta tiene los gramos de sus ingredientes")
    ingredientes: Optional[List[IngredienteReceta]] = Field(default=None, description="Solo platos: ingredientes de una ración con sus macros")
    calorias_100g: float
    proteinas_100g: float
    carbohidratos_100g: float
    grasas_100g: float
    # Ración por unidad (1 huevo, 1 cucharada...): si hay unidad, es la ración por defecto
    unidad: Optional[str] = Field(default=None, description="Unidad de la ración (huevo, cucharada...); null = por gramos")
    unidad_en: Optional[str] = Field(default=None, description="Unidad en inglés (solo alimentos de la base)")
    gramos_unidad: Optional[float] = Field(default=None, description="Peso aproximado de una unidad, si se sabe")
    calorias_unidad: Optional[float] = None
    proteinas_unidad: Optional[float] = None
    carbohidratos_unidad: Optional[float] = None
    grasas_unidad: Optional[float] = None
    # Opcionales: grasas saturadas, azúcares y fibra (null = no se sabe)
    saturadas_100g: Optional[float] = None
    azucares_100g: Optional[float] = None
    fibra_100g: Optional[float] = None
    saturadas_unidad: Optional[float] = None
    azucares_unidad: Optional[float] = None
    fibra_unidad: Optional[float] = None
