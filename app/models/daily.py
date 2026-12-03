from pydantic import BaseModel, Field
from typing import List, Optional

from app.models.recipe import IngredienteReceta


class ObjetivosMacros(BaseModel):
    calorias_objetivo: float = Field(default=2200.0, description="Objetivo diario de calorías")
    proteinas_objetivo: float = Field(default=160.0, description="Objetivo diario de proteínas en gramos")
    carbohidratos_objetivo: float = Field(default=210.0, description="Objetivo diario de carbohidratos en gramos")
    grasas_objetivo: float = Field(default=70.0, description="Objetivo diario de grasas en gramos")


class RegistroConsumo(BaseModel):
    id: Optional[int] = Field(default=None, description="ID del registro en el diario (solo en respuestas)")
    nombre: str = Field(..., description="Nombre del alimento o receta consumida")
    calorias: float = Field(..., description="Calorías aportadas")
    proteinas: float = Field(..., description="Proteínas aportadas en gramos")
    carbohidratos: float = Field(..., description="Carbohidratos aportados en gramos")
    grasas: float = Field(..., description="Grasas aportadas en gramos")
    comida: Optional[str] = Field(default=None, max_length=30, description="Comida del plan a la que pertenece (Desayuno, Cena...)")
    gramos: Optional[float] = Field(default=None, gt=0, lt=10000, description="Gramos consumidos, si se añadió por peso")
    unidad: Optional[str] = Field(default=None, max_length=30, description="Unidad de la ración si se apuntó por unidades (huevo, cucharada...)")
    cantidad: Optional[float] = Field(default=None, gt=0, lt=1000, description="Cuántas unidades, si se apuntó por unidades")
    ingredientes: Optional[List[IngredienteReceta]] = Field(
        default=None, max_length=60,
        description="Plato con ingredientes: sus macros suman los del registro; cambiarlos solo afecta a este día")
    origen: Optional[str] = Field(default=None, max_length=20,
                                  description="Solo al registrar: 'receta' no toca la despensa; cualquier otro valor "
                                              "guarda el alimento en la despensa con sus macros por 100 g o por unidad")


class PlanAplicado(BaseModel):
    id: int
    nombre: str
    es_principal: bool
    comidas: List[str] = Field(default_factory=list, description="Comidas del día según el plan, en orden")


class ResumenDiario(BaseModel):
    fecha: Optional[str] = None
    plan: Optional[PlanAplicado] = Field(default=None, description="Plan de nutrición que se aplica ese día")
    dia_libre: bool = Field(default=False, description="Día libre (comida fuera): no cuenta para las metas")
    calorias_totales: float
    proteinas_totales: float
    carbohidratos_totales: float
    grasas_totales: float
    objetivos: ObjetivosMacros
    calorias_restantes: float
    proteinas_restantes: float
    carbohidratos_restantes: float
    grasas_restantes: float
    registros: List[RegistroConsumo]