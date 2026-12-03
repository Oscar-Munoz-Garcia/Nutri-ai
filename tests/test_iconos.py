"""La interfaz no usa emojis: todos los iconos son SVG de /static/iconos.js."""
import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿⏩-⏿▶◀⬅-⬇]")


def test_sin_emojis_en_la_interfaz():
    archivos = [APP / "templates" / "index.html", *sorted((APP / "static").glob("*.js"))]
    encontrados = [
        f"{a.name}:{n}: {linea.strip()[:80]}"
        for a in archivos
        for n, linea in enumerate(a.read_text(encoding="utf-8").splitlines(), 1)
        if EMOJI.search(linea)
    ]
    assert not encontrados, "Emojis en la interfaz:\n" + "\n".join(encontrados)


def test_iconos_usados_existen():
    definidos = set(re.findall(r'^\s*"([a-z-]+)": \'<', (APP / "static" / "iconos.js").read_text(encoding="utf-8"), re.M))
    usados = set()
    for a in [APP / "templates" / "index.html", *(APP / "static").glob("*.js")]:
        texto = a.read_text(encoding="utf-8")
        usados |= set(re.findall(r'data-ico="([a-z-]+)"', texto))
        usados |= set(re.findall(r'\bico\("([a-z-]+)"', texto))
        usados |= set(re.findall(r'conIcono\([^,]+, "([a-z-]+)"', texto))
    assert usados, "No se encontró ningún icono"
    assert usados <= definidos, f"Iconos sin definir: {usados - definidos}"
