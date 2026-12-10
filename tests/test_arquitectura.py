"""Arquitectura: lo que importa y hace cada dominio de src/plc_gateway (leído, sin importar).

Las reglas son funciones que reciben la raíz del código, así la prueba negativa las ejecuta de verdad
sobre un árbol roto montado en `tmp_path`:

1. Un dominio solo usa los que le tocan, y de ellos lo que exponen en su `__init__.py`.
2. Los imports son relativos (también `from .. import x`) y no pasan de `..`.
3. La E/S (S7, MQTT, red, ficheros) solo en los adaptadores y en la deuda nombrada.
`__main__.py` es la raíz de composición y une los dominios.
"""

import ast
import importlib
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
LIBRERIAS_DE_ES = {"snap7", "paho", "socket", "requests", "httpx", "http", "urllib", "csv"}
LLAMADAS_DE_FICHEROS = {"open", "read_text", "write_text", "read_bytes", "write_bytes"}
ADAPTADORES = {"plc/s7.py", "simulador/s7.py", "publicacion/mqtt.py"}
# Lee el YAML con `read_text` dentro de la lógica de validación. Deuda conocida (issue de la reorganización):
# separar la lectura del fichero de `parse_config`. La prueba falla si deja de tener E/S y sigue aquí.
DEUDA = {"configuracion/config.py"}


def _arbol(fichero: Path) -> ast.AST:
    return ast.parse(fichero.read_text(encoding="utf-8"))


def _imports(fichero: Path):
    for nodo in ast.walk(_arbol(fichero)):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                yield 0, alias.name, ()
        elif isinstance(nodo, ast.ImportFrom):
            yield nodo.level, nodo.module or "", tuple(a.name for a in nodo.names)


def _ficheros(raiz: Path):
    return sorted(raiz.glob("*/*.py"))


def _relativa(fichero: Path) -> str:
    return f"{fichero.parent.name}/{fichero.name}"


def imports_prohibidos(raiz: Path, permitidos=PERMITIDOS) -> list[str]:
    fallos = []
    for fichero in _ficheros(raiz):
        dominio = fichero.parent.name
        donde = _relativa(fichero)
        for nivel, modulo, nombres in _imports(fichero):
            if nivel == 0:
                if modulo.split(".")[0] == raiz.name:
                    fallos.append(f"{donde}: import absoluto de {modulo}")
                continue
            if nivel == 1:
                continue
            if nivel > 2:
                fallos.append(f"{donde}: import relativo demasiado profundo")
                continue
            if modulo:
                destinos = [(modulo.partition(".")[0], modulo.partition(".")[2])]
            else:
                destinos = [(n, "") for n in nombres]
            for otro, resto in destinos:
                if otro == dominio:
                    continue
                if otro not in permitidos.get(dominio, set()):
                    fallos.append(f"{donde}: {dominio} no puede usar {otro}")
                elif resto:
                    fallos.append(f"{donde}: {otro} se usa por su __init__.py, no por {resto}")
    return fallos


def _usa_es(fichero: Path) -> list[str]:
    usos = [m for _, m, _ in _imports(fichero) if m.split(".")[0] in LIBRERIAS_DE_ES]
    for nodo in ast.walk(_arbol(fichero)):
        if isinstance(nodo, ast.Call):
            f = nodo.func
            nombre = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            if nombre in LLAMADAS_DE_FICHEROS:
                usos.append(f"{nombre}()")
    return usos


def es_fuera_de_adaptadores(raiz: Path, adaptadores=ADAPTADORES, deuda=DEUDA) -> list[str]:
    fallos = []
    for fichero in _ficheros(raiz):
        donde = _relativa(fichero)
        if donde in adaptadores or donde in deuda:
            continue
        for uso in _usa_es(fichero):
            fallos.append(f"{donde}: E/S fuera de un adaptador ({uso})")
    return fallos


def deuda_obsoleta(raiz: Path, adaptadores=ADAPTADORES, deuda=DEUDA) -> list[str]:
    fallos = []
    for donde in sorted(adaptadores | deuda):
        if not (raiz / donde).exists():
            fallos.append(f"{donde}: ya no existe")
        elif donde in deuda and not _usa_es(raiz / donde):
            fallos.append(f"{donde}: ya no tiene E/S propia, quítalo de DEUDA")
    return fallos


def dominios_distintos(raiz: Path, permitidos=PERMITIDOS) -> list[str]:
    carpetas = {p.name for p in raiz.iterdir() if p.is_dir() and p.name != "__pycache__"}
    fallos = [f"dominio no declarado: {c}" for c in sorted(carpetas - set(permitidos))]
    fallos += [
        f"ficheros sueltos: {p.name}"
        for p in raiz.glob("*.py")
        if p.name not in {"__init__.py", "__main__.py"}
    ]
    return fallos


# -- el código de verdad -------------------------------------------------------


def test_los_dominios_son_los_esperados():
    assert dominios_distintos(RAIZ) == []
    assert {p.name for p in RAIZ.iterdir() if p.is_dir() and p.name != "__pycache__"} == set(PERMITIDOS)


def test_un_dominio_solo_usa_el_init_de_los_que_le_tocan():
    assert imports_prohibidos(RAIZ) == []


def test_la_e_s_solo_esta_en_adaptadores_y_en_la_deuda_nombrada():
    assert es_fuera_de_adaptadores(RAIZ) == []


def test_la_deuda_nombrada_no_tiene_restos():
    assert deuda_obsoleta(RAIZ) == []


# -- pruebas negativas: un árbol roto, con una violación de cada regla ---------


def _montar(tmp_path: Path, ficheros: dict[str, str]) -> Path:
    raiz = tmp_path / "plc_gateway"
    for ruta, texto in ficheros.items():
        destino = raiz / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8")
    return raiz


def test_detecta_cada_violacion_de_import(tmp_path):
    raiz = _montar(
        tmp_path,
        {
            "etiquetas/a.py": "from ..plc.s7 import PlcReader\n",
            "etiquetas/b.py": "from .. import plc\n",
            "etiquetas/c.py": "from ... import algo\n",
            "etiquetas/d.py": "from plc_gateway.plc import PlcReader\n",
            "etiquetas/e.py": "def f():\n    from ..plc import PlcReader\n",
            "pasarela/f.py": "from ..publicacion.mqtt import MqttPublisher\n",
            "pasarela/g.py": "from ..publicacion import Publisher\nfrom ..etiquetas import Tag\n",
        },
    )
    fallos = imports_prohibidos(raiz)
    for esperado in (
        "etiquetas/a.py: etiquetas no puede usar plc",
        "etiquetas/b.py: etiquetas no puede usar plc",
        "etiquetas/c.py: import relativo demasiado profundo",
        "etiquetas/d.py: import absoluto de plc_gateway.plc",
        "etiquetas/e.py: etiquetas no puede usar plc",
        "pasarela/f.py: publicacion se usa por su __init__.py, no por mqtt",
    ):
        assert esperado in fallos, (esperado, fallos)
    assert not [f for f in fallos if f.startswith("pasarela/g.py")]


def test_detecta_la_e_s_fuera_de_los_adaptadores(tmp_path):
    raiz = _montar(
        tmp_path,
        {
            "pasarela/a.py": "import snap7\n",
            "pasarela/b.py": "import paho.mqtt.client\n",
            "pasarela/c.py": "import urllib.request\n",
            "pasarela/d.py": "import httpx\n",
            "pasarela/e.py": "import csv\n",
            "pasarela/f.py": "def f(p):\n    return open(p).read()\n",
            "pasarela/g.py": "def f(p):\n    return p.read_text()\n",
            "pasarela/limpio.py": "import json\n",
            "plc/s7.py": "import snap7\n",
        },
    )
    fallos = es_fuera_de_adaptadores(raiz)
    for letra in "abcdefg":
        assert any(f.startswith(f"pasarela/{letra}.py") for f in fallos), (letra, fallos)
    assert not [f for f in fallos if "limpio" in f or "s7.py" in f]


def test_detecta_dominios_y_ficheros_sueltos_y_deuda_que_sobra(tmp_path):
    raiz = _montar(
        tmp_path, {"inventado/x.py": "", "suelto.py": "", "configuracion/config.py": "import json\n"}
    )
    assert "dominio no declarado: inventado" in dominios_distintos(raiz)
    assert "ficheros sueltos: suelto.py" in dominios_distintos(raiz)
    fallos = deuda_obsoleta(raiz, adaptadores=set(), deuda={"configuracion/config.py", "plc/s7.py"})
    assert "configuracion/config.py: ya no tiene E/S propia, quítalo de DEUDA" in fallos
    assert "plc/s7.py: ya no existe" in fallos


# -- todos los imports, también los perezosos, llegan a algo que existe ------------


def imports_que_no_resuelven(raiz: Path) -> list[str]:
    """Resuelve cada import relativo de cada fichero (también dentro de funciones) y mira que el módulo
    exista y que cada nombre importado sea un atributo o un submódulo suyo."""
    fallos = []
    for fichero in sorted(raiz.rglob("*.py")):
        partes = fichero.relative_to(raiz.parent).with_suffix("").parts
        actual = list(partes[:-1])
        for nodo in ast.walk(_arbol(fichero)):
            if not isinstance(nodo, ast.ImportFrom) or nodo.level == 0:
                continue
            base = actual[: len(actual) - (nodo.level - 1)]
            destino = ".".join(base + ([nodo.module] if nodo.module else []))
            try:
                modulo = importlib.import_module(destino)
            except ImportError as error:
                fallos.append(f"{fichero.relative_to(raiz)}:{nodo.lineno}: no se importa {destino} ({error})")
                continue
            for alias in nodo.names:
                if not hasattr(modulo, alias.name):
                    try:
                        importlib.import_module(f"{destino}.{alias.name}")
                    except ImportError:
                        fallos.append(
                            f"{fichero.relative_to(raiz)}:{nodo.lineno}: {destino} no tiene {alias.name}"
                        )
    return fallos


def test_todos_los_imports_relativos_resuelven():
    assert imports_que_no_resuelven(RAIZ) == []


def test_detecta_un_import_perezoso_roto(tmp_path, monkeypatch):
    raiz = tmp_path / "paquete_roto"
    (raiz / "pasarela").mkdir(parents=True)
    (raiz / "__init__.py").write_text("", encoding="utf-8")
    (raiz / "pasarela" / "__init__.py").write_text("", encoding="utf-8")
    (raiz / "pasarela" / "w.py").write_text(
        "def main():\n    from .gateway import Gateway\n    from . import nada\n", encoding="utf-8"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    fallos = imports_que_no_resuelven(raiz)
    assert any("no se importa paquete_roto.pasarela.gateway" in f for f in fallos), fallos
    assert any("no tiene nada" in f for f in fallos), fallos
