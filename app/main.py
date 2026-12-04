import re
import asyncio
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request, Response, Depends, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from typing import List, Optional
from pathlib import Path

from app.models.recipe import Receta, RecetaCrear
from app.models.daily import ComidasDia, ComidasDiaEntrada, ObjetivosMacros, RegistroConsumo, ResumenDiario
import app.services.comidas_dia_service as comidas_dia_service
import app.services.recipe_service as recipe_service
import app.services.daily_service as daily_service
import app.services.pantry_service as pantry_service
from app.models.pantry import AlimentoPantry, AlimentoPantryEntrada
from app.models.food import AlimentoPor100g
from app.models.shopping import SolicitudListaCompra, ListaCompra
import app.services.shopping_service as shopping_service

from app.models.profile import PerfilUsuario, PerfilActualizar, CuestionarioRegistro, CalculoAutomatico
import app.services.profile_service as profile_service
from app.db.session import init_db

from typing import Optional
import app.services.analytics_service as analytics_service
from app.models.auth import LoginGoogle, TokenResponse, UsuarioOut
from app.services.auth_service import login_google, obtener_usuario_actual, registro_completo, eliminar_cuenta
from app.core.config import settings
from app.db.models import UsuarioDB
import app.services.backup_service as backup_service
from datetime import date
import app.services.export_service as export_service
from app.models.metabolic import PesoEntrada, PesoRegistro, TDEEDinamico
import app.services.metabolic_service as metabolic_service
import app.services.streak_service as streak_service
import app.services.quicklog_service as quicklog_service
from app.models.quicklog import SolicitudRegistroRapido, RespuestaRegistroRapido
from app.models.plan import AsignacionSemana, CambioPlanDia, Plan, PlanDelDia, PlanEntrada, PlanesUsuario
import app.services.plan_service as plan_service
import app.services.alimentos_service as alimentos_service
from app.models.dia_libre import CambioDiaLibre, DiasLibresSemana
import app.services.dia_libre_service as dia_libre_service
from app.api.conector_claude import router as router_conector_claude



# Inicializar tablas de SQLite al arrancar la app
init_db()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Copia de seguridad diaria de nutri_ai.db mientras el servidor está en marcha (BACKUP_AUTO=0 la desactiva)
    tarea_backup = None
    if os.getenv("BACKUP_AUTO", "1") == "1":
        tarea_backup = asyncio.create_task(backup_service.bucle_backup_diario())
    yield
    if tarea_backup:
        tarea_backup.cancel()


app = FastAPI(
    title="NutriAI Engine API",
    version="1.2.0",
    description="Backend de NutriAI: diario de macros, despensa, recetas, planes y conector de Claude.",
    lifespan=lifespan
)

# Conector de Claude: servidor MCP en /mcp con su OAuth (ver docs/CONECTAR_CLAUDE.md)
app.include_router(router_conector_claude)

app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
@app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
def get_dashboard():
    template_path = Path(__file__).parent / "templates" / "index.html"
    if not template_path.exists():
        raise HTTPException(status_code=404, detail="Plantilla no encontrada.")
    with open(template_path, "r", encoding="utf-8") as f:
        html = f.read()
    # Cada script lleva la versión del archivo: tras publicar, el navegador (o la app instalada) no se queda
    # con el JS antiguo en caché. La página tampoco se guarda en caché.
    html = re.sub(r'src="/static/([\w.-]+\.js)"', _version_static, html)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


def _version_static(m: "re.Match") -> str:
    ruta = Path(__file__).parent / "static" / m.group(1)
    version = int(ruta.stat().st_mtime) if ruta.exists() else 0
    return f'src="/static/{m.group(1)}?v={version}"'


@app.get("/manifest.json", include_in_schema=False)
def get_manifest():
    manifest_path = Path(__file__).parent / "templates" / "manifest.json"
    if not manifest_path.exists():
        raise HTTPException(status_code=404, detail="Manifest no encontrado.")
    with open(manifest_path, "r", encoding="utf-8") as f:
        return Response(content=f.read(), media_type="application/json")


# --- ENDPOINTS DE DIARIO Y MACROS ---
# Las fechas se validan con datetime.date: así un 29 de febrero solo existe en años bisiestos
def _validar_fecha(fecha: str) -> str:
    try:
        return date.fromisoformat(fecha).isoformat()
    except ValueError:
        raise HTTPException(status_code=422, detail="Fecha inválida, usa el formato YYYY-MM-DD.")


@app.get("/api/v1/diario/resumen", response_model=ResumenDiario, tags=["Diario"])
def obtener_resumen_diario(fecha: Optional[str] = None, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Resumen de un día cualquiera (por defecto, hoy) con las metas del plan que tocaba ese día."""
    return daily_service.obtener_resumen_diario(current_user.id, fecha=_validar_fecha(fecha) if fecha else None)


@app.post("/api/v1/diario/consumo", response_model=RegistroConsumo, tags=["Diario"])
def registrar_consumo(registro: RegistroConsumo, fecha: Optional[str] = None,
                      current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Registra una comida en `fecha` (YYYY-MM-DD, por defecto hoy): sirve para apuntar lo de ayer o de hace años."""
    return daily_service.registrar_consumo(registro, current_user.id, fecha=_validar_fecha(fecha) if fecha else None)


@app.get("/api/v1/diario/comidas", response_model=ComidasDia, tags=["Diario"])
def obtener_comidas_dia(fecha: Optional[str] = None, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Comidas de un día (por defecto hoy): las de su plan o las editadas ese día, con cuántos alimentos tiene cada una."""
    return comidas_dia_service.obtener(current_user.id, _validar_fecha(fecha) if fecha else date.today().isoformat())


@app.put("/api/v1/diario/comidas", response_model=ComidasDia, tags=["Diario"])
def guardar_comidas_dia(datos: ComidasDiaEntrada, fecha: Optional[str] = None,
                        current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Cambia las comidas solo de ese día (el plan no cambia): añadir, renombrar (con `original`) o quitar.
    Quitar una comida con alimentos apuntados da 409; renombrarla mueve sus alimentos al nuevo nombre."""
    try:
        return comidas_dia_service.guardar(current_user.id, _validar_fecha(fecha) if fecha else date.today().isoformat(), datos)
    except comidas_dia_service.ComidasNoValidas as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except comidas_dia_service.ComidaConAlimentos as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/v1/diario/racha", tags=["Diario"])
def obtener_racha(dias: int = 112, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return streak_service.obtener_racha(current_user.id, dias=dias)


@app.get("/api/v1/diario/calendario", tags=["Diario"])
def obtener_calendario_mes(mes: Optional[str] = None, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Calendario de constancia de un mes (`mes` = YYYY-MM, por defecto el actual): nivel de cada día hasta hoy."""
    hoy = date.today()
    try:
        anio, num = (int(x) for x in mes.split("-")) if mes else (hoy.year, hoy.month)
        date(anio, num, 1)
    except (ValueError, TypeError):
        raise HTTPException(status_code=422, detail="Mes inválido, usa el formato YYYY-MM.")
    return streak_service.obtener_mes(current_user.id, anio, num)


@app.put("/api/v1/diario/consumo/{registro_id}", response_model=RegistroConsumo, tags=["Diario"])
def actualizar_consumo(registro_id: int, registro: RegistroConsumo, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Corrige un alimento apuntado: cantidad (80 g que eran 100 g), unidades, comida o macros."""
    actualizado = daily_service.actualizar_registro_consumo(registro_id, registro, current_user.id)
    if not actualizado:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    return actualizado


@app.post("/api/v1/diario/interpretar", response_model=RespuestaRegistroRapido, tags=["Diario"])
async def interpretar_registro_rapido(solicitud: SolicitudRegistroRapido, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return await quicklog_service.interpretar_texto(solicitud.texto, current_user.id)


@app.put("/api/v1/diario/objetivos", response_model=ObjetivosMacros, tags=["Diario"])
def actualizar_objetivos(objetivos: ObjetivosMacros, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return daily_service.establecer_objetivos(objetivos, current_user.id)


# --- ENDPOINTS DE PLANES DE NUTRICIÓN (varios planes, asignados por día de la semana o por fecha) ---
@app.get("/api/v1/planes", response_model=PlanesUsuario, tags=["Planes"])
def listar_planes(current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return plan_service.listar_planes(current_user.id)


@app.post("/api/v1/planes", response_model=Plan, tags=["Planes"])
def crear_plan(datos: PlanEntrada, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return plan_service.crear_plan(datos, current_user.id)


@app.put("/api/v1/planes/semana", response_model=PlanesUsuario, tags=["Planes"])
def asignar_planes_semana(datos: AsignacionSemana, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    try:
        return plan_service.asignar_semana(datos, current_user.id)
    except plan_service.PlanNoValido as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/v1/planes/calendario", response_model=List[PlanDelDia], tags=["Planes"])
def calendario_planes(fecha: Optional[str] = None, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Plan de cada día (lunes a domingo) de la semana que contiene `fecha` (por defecto, hoy)."""
    return plan_service.obtener_semana(current_user.id, _validar_fecha(fecha) if fecha else None)


@app.put("/api/v1/planes/calendario/{fecha}", response_model=PlanDelDia, tags=["Planes"])
def cambiar_plan_dia(fecha: str, datos: CambioPlanDia, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Cambia el plan solo para esa fecha; plan_id null (o el plan que ya toca) vuelve al de la semana."""
    try:
        return plan_service.cambiar_plan_fecha(current_user.id, _validar_fecha(fecha), datos.plan_id)
    except plan_service.PlanNoValido as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.put("/api/v1/planes/{plan_id}", response_model=Plan, tags=["Planes"])
def actualizar_plan(plan_id: int, datos: PlanEntrada, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    plan = plan_service.actualizar_plan(plan_id, datos, current_user.id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan no encontrado")
    return plan


@app.delete("/api/v1/planes/{plan_id}", tags=["Planes"])
def eliminar_plan(plan_id: int, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    try:
        if not plan_service.eliminar_plan(plan_id, current_user.id):
            raise HTTPException(status_code=404, detail="Plan no encontrado")
    except plan_service.PlanNoValido as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"status": "ok", "message": "Plan eliminado"}


# --- ENDPOINTS DE DÍAS LIBRES (comidas fuera: no cuentan para las metas ni la racha) ---
@app.get("/api/v1/dias-libres", response_model=DiasLibresSemana, tags=["Diario"])
def dias_libres_semana(fecha: Optional[str] = None, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Días libres de la semana (lunes a domingo) que contiene `fecha` (por defecto, hoy) y el límite semanal."""
    return dia_libre_service.obtener_semana(current_user.id, _validar_fecha(fecha) if fecha else None)


@app.put("/api/v1/dias-libres/{fecha}", response_model=DiasLibresSemana, tags=["Diario"])
def marcar_dia_libre(fecha: str, datos: CambioDiaLibre, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    try:
        return dia_libre_service.marcar(current_user.id, _validar_fecha(fecha), datos.libre)
    except dia_libre_service.LimiteDiasLibres as exc:
        raise HTTPException(status_code=409, detail=str(exc))


# --- ENDPOINTS DE RECETAS ---
@app.get("/api/v1/recetas", response_model=List[Receta], tags=["Recetas"])
def listar_recetas(current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return recipe_service.obtener_todas_las_recetas(current_user.id)


@app.post("/api/v1/recetas", response_model=Receta, tags=["Recetas"])
def guardar_receta(receta: RecetaCrear, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return recipe_service.crear_nueva_receta(receta, current_user.id)


@app.put("/api/v1/recetas/{receta_id}", response_model=Receta, tags=["Recetas"])
def editar_receta(receta_id: str, receta: RecetaCrear, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Cambia un plato (lo ya apuntado en el Diario no cambia)."""
    actualizada = recipe_service.actualizar_receta(receta_id, receta, current_user.id)
    if not actualizada:
        raise HTTPException(status_code=404, detail="Receta no encontrada.")
    return actualizada


@app.delete("/api/v1/recetas/{receta_id}", tags=["Recetas"])
def borrar_receta(receta_id: str, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    if not recipe_service.eliminar_receta(receta_id, current_user.id):
        raise HTTPException(status_code=404, detail="Receta no encontrada.")
    return {"status": "ok"}


@app.get("/api/v1/alimentos/recientes", response_model=List[AlimentoPor100g], tags=["Diario"])
def alimentos_recientes(current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Lo último que has apuntado (a mano o con Claude), sin platos: para añadirlo otra vez con un toque."""
    return alimentos_service.recientes(current_user.id)


@app.post("/api/v1/recetas/{receta_id}/consumir", tags=["Recetas"])
def consumir_receta(receta_id: str, fecha: Optional[str] = None, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    receta = recipe_service.obtener_receta(receta_id, current_user.id)
    if not receta:
        raise HTTPException(status_code=404, detail="Receta no encontrada.")
    
    registro = RegistroConsumo(
        nombre=receta.nombre,
        calorias=receta.calorias_totales,
        proteinas=receta.proteinas_totales,
        carbohidratos=receta.carbohidratos_totales,
        grasas=receta.grasas_totales,
        ingredientes=receta.ingredientes if receta.ingredientes and all(i.con_macros() for i in receta.ingredientes) else None
    )
    registro = daily_service.registrar_consumo(registro, current_user.id, fecha=_validar_fecha(fecha) if fecha else None)
    return {
        "status": "ok",
        "mensaje": f"Receta '{receta.nombre}' registrada en tu diario.",
        "registro": registro
    }


# --- ENDPOINTS DE DESPENSA (alimentos por 100 g o por unidad; se rellena sola con el Diario) ---
@app.get("/api/v1/despensa", response_model=List[AlimentoPantry], tags=["Despensa"])
def listar_despensa(current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return pantry_service.obtener_despensa(current_user.id)


@app.post("/api/v1/despensa", response_model=AlimentoPantry, tags=["Despensa"])
def agregar_alimento_despensa(alimento: AlimentoPantryEntrada, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return pantry_service.agregar_alimento(alimento, current_user.id)


@app.put("/api/v1/despensa/{item_id}", response_model=AlimentoPantry, tags=["Despensa"])
def editar_alimento_despensa(item_id: str, alimento: AlimentoPantryEntrada, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Cambia el nombre, la ración (100 g o una unidad: huevo, cucharada...) y los macros de un alimento."""
    item = pantry_service.actualizar_alimento(item_id, alimento, current_user.id)
    if not item:
        raise HTTPException(status_code=404, detail="Ítem no encontrado en despensa")
    return item


@app.get("/api/v1/alimentos/buscar", response_model=List[AlimentoPor100g], tags=["Diario"])
def buscar_alimentos(q: str = "", current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Tus recetas (por ración) y alimentos por 100 g de tu despensa y de la base común; sin texto, tus recetas."""
    return alimentos_service.buscar_alimentos(q, current_user.id)


# --- ENDPOINT DE LISTA DE LA COMPRA ---
@app.post("/api/v1/compra/lista", response_model=ListaCompra, tags=["Lista de la compra"])
def generar_lista_compra(solicitud: SolicitudListaCompra, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return shopping_service.generar_lista_compra(solicitud, usuario_id=current_user.id)


# --- ENDPOINTS DE PERFIL DE USUARIO ---
@app.get("/api/v1/perfil", response_model=PerfilUsuario, tags=["Perfil"])
def obtener_perfil(current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return profile_service.obtener_perfil(current_user.id)


@app.get("/api/v1/perfil/calculo", response_model=CalculoAutomatico, tags=["Perfil"])
def obtener_calculo_automatico(pasos: Optional[int] = Query(default=None, ge=0, le=100000),
                                current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Desglose de la calculadora automática con tu perfil: metabolismo basal, actividad, pasos y objetivo.
    Con `pasos` se calcula con esos pasos (los de un plan concreto) en lugar de los del perfil."""
    return profile_service.calculo_automatico(current_user.id, pasos=pasos)


@app.put("/api/v1/perfil", response_model=PerfilUsuario, tags=["Perfil"])
def actualizar_perfil(datos: PerfilActualizar, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return profile_service.actualizar_perfil(datos, current_user.id)


@app.get("/api/v1/analitica/tendencias", tags=["Analítica"])
def obtener_tendencias(dias: int = 7, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return analytics_service.obtener_tendencias(current_user.id, dias=dias)


@app.delete("/api/v1/diario/consumo/{registro_id}", tags=["Diario"])
def eliminar_consumo(registro_id: int, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    exito = daily_service.eliminar_registro_consumo(registro_id, current_user.id)
    if not exito:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    return {"status": "ok", "message": "Registro eliminado con éxito"}


@app.delete("/api/v1/pantry/{item_id}", tags=["Despensa"])
def eliminar_pantry_item(item_id: str, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    exito = pantry_service.eliminar_item_pantry(item_id, current_user.id)
    if not exito:
        raise HTTPException(status_code=404, detail="Ítem no encontrado en despensa")
    return {"status": "ok", "message": "Ítem eliminado de la despensa"}


@app.post("/api/v1/auth/google", response_model=TokenResponse, tags=["Autenticación"])
def login_con_google(datos: LoginGoogle):
    return login_google(datos.credential)


@app.get("/api/v1/auth/config", tags=["Autenticación"])
def configuracion_auth():
    # El Client ID de Google es público (va en la página); no es un secreto
    return {"google_client_id": settings.GOOGLE_CLIENT_ID}


@app.get("/api/v1/auth/me", response_model=UsuarioOut, tags=["Autenticación"])
def obtener_mi_perfil(current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return UsuarioOut(
        id=current_user.id, username=current_user.username, email=current_user.email,
        registro_completo=registro_completo(current_user)
    )


@app.delete("/api/v1/auth/cuenta", tags=["Autenticación"])
def borrar_mi_cuenta(current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Elimina la cuenta del usuario y todos sus datos (no se puede deshacer)."""
    eliminar_cuenta(current_user.id)
    return {"mensaje": "Cuenta eliminada"}


@app.post("/api/v1/auth/completar-registro", response_model=PerfilUsuario, tags=["Autenticación"])
def completar_registro(datos: CuestionarioRegistro, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Cuestionario de alta de un usuario nuevo: nombre, apellidos, edad, peso y objetivo."""
    return profile_service.completar_registro(datos, current_user.id)

# --- ENDPOINTS DE EXCEL E IMPORTACIÓN ---
@app.get("/api/v1/exportar/excel", tags=["Excel"])
def exportar_excel(desde: Optional[date] = None, hasta: Optional[date] = None, idioma: str = "es",
                   current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    """Excel con una fila por día entre `desde` y `hasta`: consumido/meta de kcal y macros."""
    hasta = hasta or date.today()
    desde = desde or hasta.replace(day=1)
    try:
        contenido = export_service.generar_reporte(current_user.id, desde, hasta, idioma)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    nombre = f"nutriai_{current_user.username}_{desde.isoformat()}_{hasta.isoformat()}.xlsx"
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


# --- ENDPOINTS DE TELEMETRÍA METABÓLICA (PESO Y TDEE DINÁMICO) ---
@app.get("/api/v1/peso", response_model=List[PesoRegistro], tags=["Metabolismo"])
def listar_pesos(dias: int = 90, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return metabolic_service.listar_pesos(current_user.id, dias=dias)


@app.post("/api/v1/peso", response_model=PesoRegistro, tags=["Metabolismo"])
def registrar_peso(entrada: PesoEntrada, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    try:
        return metabolic_service.registrar_peso(entrada, current_user.id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Fecha inválida, usa el formato YYYY-MM-DD.")


@app.delete("/api/v1/peso/{peso_id}", tags=["Metabolismo"])
def eliminar_peso(peso_id: int, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    if not metabolic_service.eliminar_peso(peso_id, current_user.id):
        raise HTTPException(status_code=404, detail="Pesaje no encontrado")
    return {"status": "ok", "message": "Pesaje eliminado"}


@app.get("/api/v1/metabolismo/tdee", response_model=TDEEDinamico, tags=["Metabolismo"])
def obtener_tdee_dinamico(dias: int = 28, current_user: UsuarioDB = Depends(obtener_usuario_actual)):
    return metabolic_service.obtener_tdee_dinamico(current_user.id, dias=max(7, min(dias, 120)))
