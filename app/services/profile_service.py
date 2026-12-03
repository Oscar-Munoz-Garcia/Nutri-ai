from typing import Optional
from app.models.profile import PerfilUsuario, PerfilActualizar, CuestionarioRegistro, CalculoAutomatico
from app.models.metabolic import PesoEntrada
from app.models.daily import ObjetivosMacros
from app.db.session import SessionLocal
from app.services import daily_service, plan_service

# Ajuste sobre el gasto calórico de mantenimiento según la meta del usuario
AJUSTE_OBJETIVO_KCAL = {"perder_grasa": -400, "mantenimiento": 0, "ganar_masa": 300}

# Sin pasos, el factor de actividad lo cubre todo (entreno y movimiento diario).
FACTORES_ACTIVIDAD = {"sedentario": 1.2, "ligero": 1.375, "moderado": 1.55, "intenso": 1.725}
# Con pasos, el movimiento del día se suma aparte y el factor solo cubre el entrenamiento.
FACTORES_ENTRENO = {"sedentario": 1.2, "ligero": 1.3, "moderado": 1.4, "intenso": 1.5}
# Los primeros ~3000 pasos ya van en el factor sedentario (1,2); cada paso extra gasta unas 0,0004 kcal por kg
PASOS_BASE = 3000
KCAL_PASO_POR_KG = 0.0004


def calcular_automatico(perfil: PerfilUsuario) -> CalculoAutomatico:
    """Calorías y macros de la calculadora automática: Mifflin-St Jeor × actividad + pasos ± objetivo."""
    if perfil.genero == "hombre":
        tmb = (10 * perfil.peso_kg) + (6.25 * perfil.altura_cm) - (5 * perfil.edad) + 5
    else:
        tmb = (10 * perfil.peso_kg) + (6.25 * perfil.altura_cm) - (5 * perfil.edad) - 161

    pasos = perfil.pasos_diarios or 0
    factores = FACTORES_ENTRENO if pasos > 0 else FACTORES_ACTIVIDAD
    factor = factores.get(perfil.nivel_actividad, factores["moderado"])
    kcal_pasos = max(0, pasos - PASOS_BASE) * KCAL_PASO_POR_KG * perfil.peso_kg
    mantenimiento = tmb * factor + kcal_pasos
    ajuste = AJUSTE_OBJETIVO_KCAL.get(perfil.objetivo, 0)
    calorias = round(mantenimiento + ajuste, 1)

    prot_g = round(perfil.peso_kg * 2.0, 1)
    grasas_g = round((calorias * 0.25) / 9.0, 1)
    calorias_restantes = calorias - (prot_g * 4.0) - (grasas_g * 9.0)
    carbs_g = round(max(0.0, calorias_restantes / 4.0), 1)

    return CalculoAutomatico(
        tmb=round(tmb), factor_actividad=factor, kcal_actividad=round(tmb * factor),
        pasos_diarios=perfil.pasos_diarios, kcal_pasos=round(kcal_pasos), mantenimiento=round(mantenimiento),
        objetivo=perfil.objetivo, ajuste_objetivo=ajuste,
        objetivos=ObjetivosMacros(calorias_objetivo=calorias, proteinas_objetivo=prot_g,
                                  carbohidratos_objetivo=carbs_g, grasas_objetivo=grasas_g)
    )


def calcular_mifflin_st_jeor(perfil: PerfilUsuario) -> ObjetivosMacros:
    return calcular_automatico(perfil).objetivos


def _perfil_calculo(pdb) -> PerfilUsuario:
    return PerfilUsuario(
        nombre=pdb.nombre or "Usuario", edad=pdb.edad, peso_kg=pdb.peso_kg, altura_cm=pdb.altura_cm,
        genero=pdb.genero, nivel_actividad=pdb.nivel_actividad, objetivo=pdb.objetivo or "mantenimiento",
        pasos_diarios=pdb.pasos_diarios
    )


def calculo_automatico(usuario_id: int, pasos: Optional[int] = None) -> CalculoAutomatico:
    db = SessionLocal()
    try:
        datos = _perfil_calculo(daily_service.obtener_o_crear_perfil_db(db, usuario_id))
        if pasos is not None:
            datos.pasos_diarios = pasos
        return calcular_automatico(datos)
    finally:
        db.close()


def reparto_calorias(cal: float) -> ObjetivosMacros:
    """Modo «calorías totales»: 30 % proteína, 40 % carbohidratos y 30 % grasa."""
    return ObjetivosMacros(calorias_objetivo=cal, proteinas_objetivo=round((cal * 0.30) / 4.0, 1),
                           carbohidratos_objetivo=round((cal * 0.40) / 4.0, 1), grasas_objetivo=round((cal * 0.30) / 9.0, 1))


def obtener_perfil(usuario_id: int) -> PerfilUsuario:
    db = SessionLocal()
    try:
        pdb = daily_service.obtener_o_crear_perfil_db(db, usuario_id)
        macros = ObjetivosMacros(
            calorias_objetivo=pdb.calorias_objetivo,
            proteinas_objetivo=pdb.proteinas_objetivo,
            carbohidratos_objetivo=pdb.carbohidratos_objetivo,
            grasas_objetivo=pdb.grasas_objetivo
        )
        return PerfilUsuario(
            nombre=pdb.nombre,
            apellidos=pdb.apellidos or "",
            objetivo=pdb.objetivo or "mantenimiento",
            edad=pdb.edad,
            peso_kg=pdb.peso_kg,
            altura_cm=pdb.altura_cm,
            genero=pdb.genero,
            nivel_actividad=pdb.nivel_actividad,
            modo_objetivo=pdb.modo_objetivo,
            objetivos_diarios=macros,
            dias_libres_semana=1 if pdb.dias_libres_semana is None else pdb.dias_libres_semana,
            comidas=plan_service.comidas_principal(db, usuario_id),
            peso_objetivo_kg=pdb.peso_objetivo_kg,
            pasos_diarios=pdb.pasos_diarios
        )
    finally:
        db.close()


def actualizar_perfil(datos: PerfilActualizar, usuario_id: int) -> PerfilUsuario:
    db = SessionLocal()
    try:
        pdb = daily_service.obtener_o_crear_perfil_db(db, usuario_id)

        if datos.nombre is not None: pdb.nombre = datos.nombre
        if datos.apellidos is not None: pdb.apellidos = datos.apellidos
        if datos.objetivo is not None: pdb.objetivo = datos.objetivo
        if datos.edad is not None: pdb.edad = datos.edad
        if datos.peso_kg is not None: pdb.peso_kg = datos.peso_kg
        if datos.altura_cm is not None: pdb.altura_cm = datos.altura_cm
        if datos.genero is not None: pdb.genero = datos.genero
        if datos.nivel_actividad is not None: pdb.nivel_actividad = datos.nivel_actividad
        if datos.dias_libres_semana is not None: pdb.dias_libres_semana = datos.dias_libres_semana
        enviados = datos.model_fields_set
        if "peso_objetivo_kg" in enviados: pdb.peso_objetivo_kg = datos.peso_objetivo_kg
        if "pasos_diarios" in enviados: pdb.pasos_diarios = datos.pasos_diarios or None

        # Sin modo (p. ej. al guardar los datos personales) se conservan el método y las metas
        cambia_modo = datos.modo_objetivo is not None
        modo = datos.modo_objetivo or pdb.modo_objetivo or "manual_macros"
        pdb.modo_objetivo = modo
        calculo = calcular_mifflin_st_jeor(_perfil_calculo(pdb))

        nuevos_macros = None
        if modo == "manual_macros" and cambia_modo:
            prot = datos.proteinas_g if datos.proteinas_g is not None else pdb.proteinas_objetivo
            carb = datos.carbohidratos_g if datos.carbohidratos_g is not None else pdb.carbohidratos_objetivo
            gras = datos.grasas_g if datos.grasas_g is not None else pdb.grasas_objetivo
            cal = round((prot * 4.0) + (carb * 4.0) + (gras * 9.0), 1)
            nuevos_macros = ObjetivosMacros(calorias_objetivo=cal, proteinas_objetivo=prot, carbohidratos_objetivo=carb, grasas_objetivo=gras)
        elif modo == "manual_calorias" and cambia_modo:
            nuevos_macros = reparto_calorias(datos.calorias_totales if datos.calorias_totales is not None else pdb.calorias_objetivo)
        elif modo == "mifflin_st_jeor":
            nuevos_macros = calculo

        if nuevos_macros:
            pdb.calorias_objetivo = nuevos_macros.calorias_objetivo
            pdb.proteinas_objetivo = nuevos_macros.proteinas_objetivo
            pdb.carbohidratos_objetivo = nuevos_macros.carbohidratos_objetivo
            pdb.grasas_objetivo = nuevos_macros.grasas_objetivo
        plan_service.sincronizar_principal(db, pdb, datos.comidas)
        # Los demás planes con la calculadora automática siguen al perfil (peso, pasos, objetivo...)
        plan_service.recalcular_automaticos(db, usuario_id, calculo)

        db.commit()
        db.refresh(pdb)

        return obtener_perfil(usuario_id)
    finally:
        db.close()


def completar_registro(datos: CuestionarioRegistro, usuario_id: int) -> PerfilUsuario:
    """Guarda el cuestionario de alta, calcula los objetivos diarios y marca el registro como completo."""
    actualizar_perfil(PerfilActualizar(
        nombre=datos.nombre.strip(), apellidos=datos.apellidos.strip(), edad=datos.edad,
        peso_kg=datos.peso_kg, altura_cm=datos.altura_cm, genero=datos.genero,
        nivel_actividad=datos.nivel_actividad, objetivo=datos.objetivo,
        modo_objetivo="mifflin_st_jeor", comidas=datos.comidas
    ), usuario_id)
    # Primer pesaje del historial, para que el TDEE dinámico tenga punto de partida
    from app.services import metabolic_service  # import local: metabolic_service importa este módulo
    metabolic_service.registrar_peso(PesoEntrada(peso_kg=datos.peso_kg), usuario_id)

    db = SessionLocal()
    try:
        pdb = daily_service.obtener_o_crear_perfil_db(db, usuario_id)
        pdb.registro_completo = 1
        db.commit()
    finally:
        db.close()
    return obtener_perfil(usuario_id)
