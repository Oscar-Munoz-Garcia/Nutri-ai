from sqlalchemy import Column, String, Float, Integer, Text, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from app.db.session import Base


class UsuarioDB(Base):
    __tablename__ = "usuarios"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)

    perfil = relationship("PerfilDB", back_populates="usuario", uselist=False, cascade="all, delete-orphan")
    pantry = relationship("PantryDB", back_populates="usuario", cascade="all, delete-orphan")
    recetas = relationship("RecetaDB", back_populates="usuario", cascade="all, delete-orphan")
    registros = relationship("RegistroConsumoDB", back_populates="usuario", cascade="all, delete-orphan")
    planes = relationship("PlanNutricionDB", cascade="all, delete-orphan")
    planes_por_fecha = relationship("PlanFechaDB", cascade="all, delete-orphan")
    dias_libres = relationship("DiaLibreDB", cascade="all, delete-orphan")
    comidas_por_fecha = relationship("ComidasFechaDB", cascade="all, delete-orphan")
    planes_congelados = relationship("PlanCongeladoDB", cascade="all, delete-orphan")


class PerfilDB(Base):
    __tablename__ = "perfil"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True, unique=True)
    usuario = relationship("UsuarioDB", back_populates="perfil")

    nombre = Column(String, default="Usuario")
    apellidos = Column(String, default="")
    objetivo = Column(String, default="mantenimiento")
    # 0 hasta que el usuario nuevo rellena el cuestionario de alta
    registro_completo = Column(Integer, default=0)
    edad = Column(Integer, default=24)
    peso_kg = Column(Float, default=75.0)
    altura_cm = Column(Float, default=178.0)
    genero = Column(String, default="hombre")
    nivel_actividad = Column(String, default="moderado")
    modo_objetivo = Column(String, default="manual_macros")
    
    calorias_objetivo = Column(Float, default=2200.0)
    proteinas_objetivo = Column(Float, default=160.0)
    carbohidratos_objetivo = Column(Float, default=210.0)
    grasas_objetivo = Column(Float, default=70.0)
    # Cuántos días libres (comidas fuera) se permite marcar por semana
    dias_libres_semana = Column(Integer, default=1)
    # Peso al que quiere llegar y pasos que suele dar al día (los pasos suman al gasto en la calculadora)
    peso_objetivo_kg = Column(Float, nullable=True)
    pasos_diarios = Column(Integer, nullable=True)

class PesoHistorialDB(Base):
    __tablename__ = "peso_historial"

    id = Column(Integer, primary_key=True, autoincrement=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    fecha = Column(String, index=True)
    peso_kg = Column(Float)


class PantryDB(Base):
    __tablename__ = "pantry"

    id = Column(String, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    usuario = relationship("UsuarioDB", back_populates="pantry")

    nombre = Column(String, index=True)
    cantidad_gramos = Column(Float, default=100.0)
    calorias_100g = Column(Float, default=0.0)
    proteinas_100g = Column(Float, default=0.0)
    carbohidratos_100g = Column(Float, default=0.0)
    grasas_100g = Column(Float, default=0.0)
    fecha_registro = Column(String, nullable=True)
    # Ración por unidad (1 huevo, 1 cucharada...): sus macros son fijos por unidad, pese lo que pese.
    # Sin unidad, el alimento va por gramos con los valores *_100g.
    unidad = Column(String, nullable=True)
    gramos_unidad = Column(Float, nullable=True)
    calorias_unidad = Column(Float, nullable=True)
    proteinas_unidad = Column(Float, nullable=True)
    carbohidratos_unidad = Column(Float, nullable=True)
    grasas_unidad = Column(Float, nullable=True)
    # Opcionales: grasas saturadas (parte de las grasas), azúcares y fibra (parte de los carbohidratos)
    saturadas_100g = Column(Float, nullable=True)
    azucares_100g = Column(Float, nullable=True)
    fibra_100g = Column(Float, nullable=True)
    saturadas_unidad = Column(Float, nullable=True)
    azucares_unidad = Column(Float, nullable=True)
    fibra_unidad = Column(Float, nullable=True)


class RecetaDB(Base):
    __tablename__ = "recetas"

    id = Column(String, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    usuario = relationship("UsuarioDB", back_populates="recetas")

    nombre = Column(String, index=True)
    descripcion = Column(Text, default="")
    calorias_totales = Column(Float, default=0.0)
    proteinas_totales = Column(Float, default=0.0)
    carbohidratos_totales = Column(Float, default=0.0)
    grasas_totales = Column(Float, default=0.0)
    tiempo_preparacion_min = Column(Integer, default=15)
    utensilios_necesarios = Column(Text, default="Sartén")
    ingredientes = Column(Text, default="[]")
    pasos = Column(Text, default="[]")


class RegistroConsumoDB(Base):
    __tablename__ = "registros_consumo"

    id = Column(Integer, primary_key=True, autoincrement=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    usuario = relationship("UsuarioDB", back_populates="registros")

    fecha = Column(String, index=True)
    nombre = Column(String, index=True)
    calorias = Column(Float, default=0.0)
    proteinas = Column(Float, default=0.0)
    carbohidratos = Column(Float, default=0.0)
    grasas = Column(Float, default=0.0)
    # Comida del plan a la que pertenece (Desayuno, Cena...) y gramos, si se añadió por peso
    comida = Column(String, nullable=True)
    gramos = Column(Float, nullable=True)
    # Si se apuntó por unidades (2 huevos): la unidad y cuántas
    unidad = Column(String, nullable=True)
    cantidad = Column(Float, nullable=True)
    # Plato con ingredientes (JSON): se pueden cambiar o quitar solo en este registro
    ingredientes = Column(Text, nullable=True)
    # Opcionales (de lo comido): grasas saturadas, azúcares y fibra
    saturadas = Column(Float, nullable=True)
    azucares = Column(Float, nullable=True)
    fibra = Column(Float, nullable=True)

class AmistadDB(Base):
    """Solicitud de amistad entre dos usuarios. estado: 'pendiente' o 'aceptada' (una rechazada se borra)."""
    __tablename__ = "amistades"
    __table_args__ = (UniqueConstraint("solicitante_id", "destinatario_id", name="uq_amistad_par"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    solicitante_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    destinatario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    estado = Column(String, default="pendiente", nullable=False)
    fecha = Column(String)


class PlanNutricionDB(Base):
    """Plan de nutrición del usuario (p. ej. «Entrenamiento» 2300 kcal, «Descanso» 2000 kcal).
    El plan principal refleja los objetivos del perfil y se usa los días sin plan asignado."""
    __tablename__ = "planes_nutricion"

    id = Column(Integer, primary_key=True, autoincrement=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    nombre = Column(String, nullable=False)
    es_principal = Column(Integer, default=0)
    # Días de la semana en los que se aplica: "0,2,4" (0 = lunes ... 6 = domingo)
    dias_semana = Column(String, default="")

    calorias_objetivo = Column(Float, default=2200.0)
    proteinas_objetivo = Column(Float, default=160.0)
    carbohidratos_objetivo = Column(Float, default=210.0)
    grasas_objetivo = Column(Float, default=70.0)
    # Comidas del día en este plan, en orden: JSON '["Desayuno", "Comida", "Cena"]'
    comidas = Column(Text, nullable=True)
    # Cómo se calcularon las metas: manual_macros, manual_calorias o mifflin_st_jeor (se recalcula con el perfil)
    modo = Column(String, nullable=True)
    # Pasos de los días con este plan (calculadora automática); None = los del perfil
    pasos_diarios = Column(Integer, nullable=True)


class PlanFechaDB(Base):
    """Cambio puntual: en esta fecha se usa este plan en lugar del que toca por día de la semana."""
    __tablename__ = "planes_por_fecha"
    __table_args__ = (UniqueConstraint("usuario_id", "fecha", name="uq_plan_fecha"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    fecha = Column(String, nullable=False)
    plan_id = Column(Integer, ForeignKey("planes_nutricion.id"), nullable=False)


class ComidasFechaDB(Base):
    """Comidas de un día concreto cambiadas desde el Diario (añadir, renombrar o quitar una solo ese día);
    el plan no cambia. Sin fila, el día usa las comidas de su plan."""
    __tablename__ = "comidas_por_fecha"
    __table_args__ = (UniqueConstraint("usuario_id", "fecha", name="uq_comidas_fecha"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    fecha = Column(String, nullable=False)
    comidas = Column(Text, nullable=False)  # JSON '["Desayuno", "Comida", "Merienda", "Cena"]'


class PlanCongeladoDB(Base):
    """Plan con el que se vivió un día ya pasado, copiado tal cual estaba antes de editar los planes:
    cambiar un plan (p. ej. el principal de 2000 a 1800 kcal) no cambia las metas de los días anteriores.
    Sin fila, el día usa el plan que toca ahora."""
    __tablename__ = "planes_congelados"
    __table_args__ = (UniqueConstraint("usuario_id", "fecha", name="uq_plan_congelado"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    fecha = Column(String, nullable=False)
    plan_id = Column(Integer, nullable=True)  # sin clave ajena: el plan puede borrarse y el día lo conserva
    nombre = Column(String, nullable=False)
    es_principal = Column(Integer, default=0)
    calorias_objetivo = Column(Float)
    proteinas_objetivo = Column(Float)
    carbohidratos_objetivo = Column(Float)
    grasas_objetivo = Column(Float)
    comidas = Column(Text, nullable=True)
    modo = Column(String, nullable=True)


class DiaLibreDB(Base):
    """Día libre (comida fuera): no cuenta para las metas ni rompe la racha."""
    __tablename__ = "dias_libres"
    __table_args__ = (UniqueConstraint("usuario_id", "fecha", name="uq_dia_libre"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    fecha = Column(String, nullable=False)


# --- Conector de Claude (OAuth 2.1 del servidor MCP) ---
class OAuthClienteDB(Base):
    """Cliente OAuth registrado dinámicamente (RFC 7591), p. ej. Claude al añadir el conector."""
    __tablename__ = "oauth_clientes"

    client_id = Column(String, primary_key=True)
    nombre = Column(String, default="")
    redirect_uris = Column(Text, nullable=False)  # JSON con la lista de URLs de vuelta
    creado = Column(String)


class OAuthCodigoDB(Base):
    """Código de autorización de un solo uso (5 minutos) con su reto PKCE."""
    __tablename__ = "oauth_codigos"

    codigo_hash = Column(String, primary_key=True)
    client_id = Column(String, nullable=False)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    redirect_uri = Column(Text, nullable=False)
    code_challenge = Column(String, nullable=False)
    scope = Column(String, default="")
    caduca = Column(Integer, nullable=False)  # segundos desde 1970


class OAuthRefreshDB(Base):
    """Token de refresco del conector (se cambia por uno nuevo en cada uso)."""
    __tablename__ = "oauth_refresh"

    token_hash = Column(String, primary_key=True)
    client_id = Column(String, nullable=False)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    scope = Column(String, default="")
    caduca = Column(Integer, nullable=False)
