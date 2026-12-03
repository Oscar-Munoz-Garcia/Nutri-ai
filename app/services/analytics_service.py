from datetime import date, timedelta
from typing import List, Dict, Any
from app.db.session import SessionLocal
from app.db.models import RegistroConsumoDB, PerfilDB, PesoHistorialDB
from app.services import plan_service


def obtener_tendencias(usuario_id: int, dias: int = 7) -> Dict[str, Any]:
    db = SessionLocal()
    try:
        hoy = date.today()
        fechas = [(hoy - timedelta(days=i)).isoformat() for i in range(dias - 1, -1, -1)]

        pdb = db.query(PerfilDB).filter(PerfilDB.usuario_id == usuario_id).first()
        # Meta de cada día según su plan de nutrición; meta_calorias es la de hoy
        planes = plan_service.planes_por_fecha(db, usuario_id, fechas)
        metas_calorias = [planes[f].calorias_objetivo for f in fechas]
        meta_calorias = metas_calorias[-1] if metas_calorias else (pdb.calorias_objetivo if pdb else 2200.0)

        # Obtener consumos de las fechas solicitadas
        registros = db.query(RegistroConsumoDB).filter(
            RegistroConsumoDB.usuario_id == usuario_id,
            RegistroConsumoDB.fecha.in_(fechas)
        ).all()

        # Agrupar por fecha
        macros = ("calorias", "proteinas", "carbohidratos", "grasas")
        por_dia = {m: {f: 0.0 for f in fechas} for m in macros}
        con_registro = set()
        for r in registros:
            if r.fecha in por_dia["calorias"]:
                con_registro.add(r.fecha)
                for m in macros:
                    por_dia[m][r.fecha] += getattr(r, m) or 0.0

        # Etiquetas en formato dd/mm (ej: "21/10")
        etiquetas = []
        for f in fechas:
            d = date.fromisoformat(f)
            etiquetas.append(d.strftime("%d/%m"))

        # Historial de Peso
        pesos_db = db.query(PesoHistorialDB).filter(
            PesoHistorialDB.usuario_id == usuario_id,
            PesoHistorialDB.fecha.in_(fechas)
        ).all()
        peso_map = {p.fecha: p.peso_kg for p in pesos_db}
        pesos = [peso_map.get(f, pdb.peso_kg if pdb else 75.0) for f in fechas]

        # Medias solo de los días con algo apuntado: un día sin registros no es un día de 0 kcal
        n = max(1, len(con_registro))
        promedios = {m: round(sum(por_dia[m][f] for f in con_registro) / n, 1) for m in macros}

        return {
            "fechas": fechas,
            "etiquetas": etiquetas,
            "meta_calorias": meta_calorias,
            "metas_calorias": metas_calorias,
            **{m: [round(v, 1) for v in por_dia[m].values()] for m in macros},
            "pesos": pesos,
            "dias_con_registro": len(con_registro),
            **{f"promedio_{m}": promedios[m] for m in macros},
        }
    finally:
        db.close()