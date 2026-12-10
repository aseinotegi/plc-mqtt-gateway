"""Arquitectura: lo que importa cada dominio de src/plc_gateway, leído de los ficheros (sin importarlos).

Un dominio solo usa los que le tocan, y de ellos lo que exponen en su `__init__.py`. La lógica no
importa librerías de E/S: S7 (snap7) y MQTT (paho) viven en `plc/s7.py`, `simulador/s7.py` y
`publicacion/mqtt.py`. `__main__.py` es la raíz de composición y une los dominios.
"""

import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1] / "src" / "plc_gateway"

PERMITIDOS = {
    "etiquetas": set(),
    "configuracion": {"etiquetas"},
    "plc": {"configuracion", "etiquetas"},
    "publicacion": {"configuracion"},
    "pasarela": {"configuracion", "etiquetas", "publicacion"},
    "simulador": set(),
}
LIBRERIAS_DE_ES = {"snap7", "paho", "socket", "requests", "http", "urllib"}
ADAPTADORES = {"plc/s7.py", "simulador/s7.py", "publicacion/mqtt.py"}


def _imports(fichero: Path):
    for nodo in ast.walk(ast.parse(fichero.read_text(encoding="utf-8"))):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                yield 0, alias.name, ()
        elif isinstance(nodo, ast.ImportFrom):
            yield nodo.level, nodo.module or "", tuple(a.name for a in nodo.names)


def _ficheros():
    return sorted(RAIZ.glob("*/*.py"))


def test_los_dominios_son_los_esperados():
    carpetas = {p.name for p in RAIZ.iterdir() if p.is_dir() and p.name != "__pycache__"}
    assert carpetas == set(PERMITIDOS)
    assert {p.name for p in RAIZ.glob("*.py")} == {"__init__.py", "__main__.py"}


def test_un_dominio_solo_usa_el_init_de_los_que_le_tocan():
    for fichero in _ficheros():
        dominio = fichero.parent.name
        for nivel, modulo, nombres in _imports(fichero):
            if nivel == 0:
                assert not modulo.startswith("plc_gateway"), f"{fichero}: usa imports relativos"
                continue
            if nivel == 1:
                continue
            assert nivel == 2, f"{fichero}: import relativo demasiado profundo"
            otro, _, resto = modulo.partition(".") if modulo else (nombres[0], "", "")
            if otro == dominio:
                continue
            assert otro in PERMITIDOS[dominio], f"{fichero}: {dominio} no puede usar {otro}"
            assert not resto, f"{fichero}: {otro} se usa por su __init__.py, no por {resto}"


def test_la_logica_no_importa_librerias_de_es():
    for fichero in _ficheros():
        relativa = f"{fichero.parent.name}/{fichero.name}"
        if relativa in ADAPTADORES:
            continue
        for _, modulo, _ in _imports(fichero):
            assert modulo.split(".")[0] not in LIBRERIAS_DE_ES, f"{relativa} importa {modulo}"


def test_los_adaptadores_existen():
    for relativa in ADAPTADORES:
        assert (RAIZ / relativa).exists(), relativa


def test_la_prueba_ve_un_import_prohibido(tmp_path):
    ejemplo = tmp_path / "x.py"
    ejemplo.write_text("from ..plc.s7 import PlcReader\nimport snap7\n", encoding="utf-8")
    assert [(n, m) for n, m, _ in _imports(ejemplo)] == [(2, "plc.s7"), (0, "snap7")]
