"""Comprobaciones de la configuración de Fly.io: que los datos vayan al disco persistente,
que la máquina no se apague sola y que el puerto coincida con el del Dockerfile."""
import re
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def _fly():
    return tomllib.loads((RAIZ / "fly.toml").read_text(encoding="utf-8"))


def test_datos_y_clave_en_el_volumen():
    conf = _fly()
    destino = conf["mounts"]["destination"]
    env = conf["env"]
    assert env["DATABASE_URL"] == f"sqlite:///{destino}/nutri_ai.db"
    assert env["JWT_SECRET_FILE"].startswith(destino + "/")
    assert env["BACKUP_DIR"].startswith(destino + "/")
    assert "JWT_SECRET" not in env and "GOOGLE_CLIENT_ID" not in env and "GROQ_API_KEY" not in env


def test_una_maquina_pequena_siempre_encendida():
    conf = _fly()
    http = conf["http_service"]
    assert http["auto_stop_machines"] == "off"
    assert http["min_machines_running"] == 1
    assert http["force_https"] is True
    vm = conf["vm"][0]
    assert vm["size"] == "shared-cpu-1x"


def test_puerto_coincide_con_dockerfile():
    dockerfile = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
    cmd = re.search(r"^CMD (.+)$", dockerfile, re.M).group(1)
    assert f'"{_fly()["http_service"]["internal_port"]}"' in cmd
    assert "--proxy-headers" in cmd


def test_imagen_sin_datos_locales():
    ignorados = (RAIZ / ".dockerignore").read_text(encoding="utf-8").split()
    for patron in (".env", "*.db", "jwt_secret.key", "backups"):
        assert patron in ignorados
