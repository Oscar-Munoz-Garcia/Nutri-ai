import os
import secrets
from datetime import datetime, timedelta
from pathlib import Path
import jwt

# Archivo con la clave secreta generada en este ordenador (no se sube a git)
ARCHIVO_SECRETO = Path(os.getenv("JWT_SECRET_FILE", Path(__file__).resolve().parents[2] / "jwt_secret.key"))


def _clave_secreta() -> str:
    """JWT_SECRET del .env o, si no hay, una clave aleatoria que se crea una vez y se guarda en jwt_secret.key.
    Así la app nunca firma tokens con una clave conocida (importante en cuanto se publica con un túnel)."""
    clave = os.getenv("JWT_SECRET")
    if clave:
        return clave
    try:
        guardada = ARCHIVO_SECRETO.read_text(encoding="utf-8").strip()
        if guardada:
            return guardada
    except OSError:
        pass
    clave = secrets.token_urlsafe(48)
    try:
        ARCHIVO_SECRETO.write_text(clave, encoding="utf-8")
    except OSError:
        pass  # Sin permiso de escritura: la clave dura lo que dure el proceso
    return clave


SECRET_KEY = _clave_secreta()
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 30

def create_access_token(data: dict) -> str:
    """Genera un Token JWT con expiración."""
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Decodifica y valida un Token JWT. Los tokens del conector de Claude llevan audiencia propia
    y aquí se rechazan: solo sirven en /mcp."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except jwt.PyJWTError:
        return None
