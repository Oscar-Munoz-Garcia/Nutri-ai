from pydantic import BaseModel, Field
from typing import Optional, Union
from app.models.daily import RegistroConsumo, ResumenDiario


class AlimentoPantryEntrada(BaseModel):
    """Alimento de la despensa. Va por gramos (valores *_100g) o, si tiene unidad, por unidades
    (1 huevo, 1 cucharada...) con los valores *_unidad fijos por unidad."""
    nombre: str = Field(..., min_length=1, max_length=120, description="Nombre del alimento")
    cantidad_gramos: float = Field(default=100.0, ge=0, description="Cantidad disponible en gramos (lista de la compra)")
    calorias_100g: float = Field(default=0.0, ge=0, description="Calorías por cada 100g")
    proteinas_100g: float = Field(default=0.0, ge=0, description="Proteínas en gramos por cada 100g")
    carbohidratos_100g: float = Field(default=0.0, ge=0, description="Carbohidratos en gramos por cada 100g")
    grasas_100g: float = Field(default=0.0, ge=0, description="Grasas en gramos por cada 100g")
    unidad: Optional[str] = Field(default=None, max_length=30, description="Ración por unidad: huevo, cucharada, rebanada...; null = por 100 g")
    gramos_unidad: Optional[float] = Field(default=None, gt=0, lt=5000, description="Peso aproximado de una unidad (opcional)")
    calorias_unidad: Optional[float] = Field(default=None, ge=0)
    proteinas_unidad: Optional[float] = Field(default=None, ge=0)
    carbohidratos_unidad: Optional[float] = Field(default=None, ge=0)
    grasas_unidad: Optional[float] = Field(default=None, ge=0)
    # Opcionales: grasas saturadas (de las grasas), azúcares y fibra (de los carbohidratos); null = no se sabe
    saturadas_100g: Optional[float] = Field(default=None, ge=0, description="Grasas saturadas por 100 g (opcional)")
    azucares_100g: Optional[float] = Field(default=None, ge=0, description="Azúcares por 100 g (opcional)")
    fibra_100g: Optional[float] = Field(default=None, ge=0, description="Fibra por 100 g (opcional)")
    saturadas_unidad: Optional[float] = Field(default=None, ge=0)
    azucares_unidad: Optional[float] = Field(default=None, ge=0)
    fibra_unidad: Optional[float] = Field(default=None, ge=0)


class AlimentoPantry(AlimentoPantryEntrada):
    id: Optional[Union[str, int]] = Field(default=None, description="ID único del alimento en despensa")
    fecha_registro: Optional[str] = Field(default=None, description="Última vez que se añadió o se comió")


# Alias y re-exportaciones para compatibilidad completa en pantry_service.py y main.py
AlimentoDespensa = AlimentoPantry
AlimentoDespensaEntrada = AlimentoPantryEntrada
ItemDespensa = AlimentoPantry

RegistroComidaEntrada = RegistroConsumo
RegistroComidaSalida = RegistroConsumo
ResumenDiarioMacros = ResumenDiario
