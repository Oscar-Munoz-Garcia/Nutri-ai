from sqlalchemy import inspect, text

# Columnas añadidas después de la creación inicial de las tablas.
# create_all() no altera tablas existentes, así que se añaden aquí con ALTER TABLE idempotente.
COLUMNAS_NUEVAS = {
    "recetas": {"ingredientes": "TEXT DEFAULT '[]'", "pasos": "TEXT DEFAULT '[]'"},
    # DEFAULT 1: los usuarios que ya existían no tienen que rellenar el cuestionario de alta
    "perfil": {"apellidos": "VARCHAR DEFAULT ''", "objetivo": "VARCHAR DEFAULT 'mantenimiento'", "registro_completo": "INTEGER DEFAULT 1",
               "dias_libres_semana": "INTEGER DEFAULT 1", "peso_objetivo_kg": "FLOAT", "pasos_diarios": "INTEGER"},
    "planes_nutricion": {"comidas": "TEXT", "modo": "VARCHAR", "pasos_diarios": "INTEGER"},
    "registros_consumo": {"comida": "VARCHAR", "gramos": "FLOAT", "unidad": "VARCHAR", "cantidad": "FLOAT", "ingredientes": "TEXT",
                          "saturadas": "FLOAT", "azucares": "FLOAT", "fibra": "FLOAT"},
    # Despensa con raciones por unidad (1 huevo, 1 cucharada...)
    "pantry": {"fecha_registro": "VARCHAR", "unidad": "VARCHAR", "gramos_unidad": "FLOAT", "calorias_unidad": "FLOAT",
               "proteinas_unidad": "FLOAT", "carbohidratos_unidad": "FLOAT", "grasas_unidad": "FLOAT",
               # Opcionales: grasas saturadas, azúcares y fibra
               "saturadas_100g": "FLOAT", "azucares_100g": "FLOAT", "fibra_100g": "FLOAT",
               "saturadas_unidad": "FLOAT", "azucares_unidad": "FLOAT", "fibra_unidad": "FLOAT"},
}

# Tablas cuyos datos pertenecen a un usuario concreto
TABLAS_POR_USUARIO = ["pantry", "recetas", "registros_consumo", "peso_historial"]


def _anadir_columnas_faltantes(conn) -> None:
    inspector = inspect(conn)
    for tabla, columnas in COLUMNAS_NUEVAS.items():
        if not inspector.has_table(tabla):
            continue
        existentes = {c["name"] for c in inspector.get_columns(tabla)}
        for nombre, tipo in columnas.items():
            if nombre not in existentes:
                conn.execute(text(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}"))


def _migracion_aplicada(conn, nombre: str) -> bool:
    conn.execute(text("CREATE TABLE IF NOT EXISTS migraciones_aplicadas (nombre VARCHAR PRIMARY KEY)"))
    return conn.execute(
        text("SELECT 1 FROM migraciones_aplicadas WHERE nombre = :n"), {"n": nombre}
    ).first() is not None


def _marcar_migracion(conn, nombre: str) -> None:
    conn.execute(text("INSERT INTO migraciones_aplicadas (nombre) VALUES (:n)"), {"n": nombre})


def _asignar_filas_huerfanas(conn) -> None:
    """Migración de UNA SOLA VEZ: las filas creadas antes del modo multiusuario no tienen usuario_id
    y se asignan al primer usuario registrado (el único que usaba la app entonces).
    Queda registrada en migraciones_aplicadas, así que una fila sin dueño que aparezca más adelante
    nunca se asigna a nadie: queda invisible para todos."""
    nombre = "asignar_filas_huerfanas_v1"
    if _migracion_aplicada(conn, nombre):
        return

    primer_usuario = conn.execute(text("SELECT MIN(id) FROM usuarios")).scalar()
    if primer_usuario is None:
        hay_huerfanas = any(
            conn.execute(text(f"SELECT 1 FROM {tabla} WHERE usuario_id IS NULL LIMIT 1")).first()
            for tabla in TABLAS_POR_USUARIO
        )
        if hay_huerfanas:
            return  # Datos antiguos sin ningún usuario aún: se asignarán al primero que se registre
    else:
        for tabla in TABLAS_POR_USUARIO:
            conn.execute(
                text(f"UPDATE {tabla} SET usuario_id = :uid WHERE usuario_id IS NULL"),
                {"uid": primer_usuario}
            )
    _marcar_migracion(conn, nombre)


def _borrar_contrasenas(conn) -> None:
    """Migración de UNA SOLA VEZ: ya solo se entra con Google, así que se borran los hashes de
    contraseña antiguos para que la base de datos no guarde ninguno."""
    nombre = "borrar_contrasenas_v1"
    if _migracion_aplicada(conn, nombre):
        return
    if inspect(conn).has_table("usuarios"):
        conn.execute(text("UPDATE usuarios SET password_hash = '!google'"))
    _marcar_migracion(conn, nombre)


def _modo_de_los_planes(conn) -> None:
    """Migración de UNA SOLA VEZ: los planes guardan ahora su método (macros exactos, calorías totales o
    calculadora automática). El plan principal hereda el del perfil y los demás quedan como macros exactos,
    que es como se crearon; no se cambia ninguna meta."""
    nombre = "modo_de_los_planes_v1"
    if _migracion_aplicada(conn, nombre):
        return
    if inspect(conn).has_table("planes_nutricion"):
        conn.execute(text(
            "UPDATE planes_nutricion SET modo = (SELECT p.modo_objetivo FROM perfil p WHERE p.usuario_id = planes_nutricion.usuario_id) "
            "WHERE es_principal = 1 AND modo IS NULL"
        ))
        conn.execute(text("UPDATE planes_nutricion SET modo = 'manual_macros' WHERE modo IS NULL"))
    _marcar_migracion(conn, nombre)


def aplicar_migraciones(engine) -> None:
    with engine.begin() as conn:
        _anadir_columnas_faltantes(conn)
        _asignar_filas_huerfanas(conn)
        _borrar_contrasenas(conn)
        _modo_de_los_planes(conn)
