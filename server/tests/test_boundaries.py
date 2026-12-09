"""The shape of the server, checked by reading its source: who may import whom, who may talk to the outside,
where a checked quote may be made, and that nothing is left lying around unused.

CLAUDE.md states these as rules for whoever edits the code. Here they are a test, so a change that breaks one
fails at once and says which rule, instead of waiting for a reviewer to notice.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AHA = ROOT / "server" / "aha"
MODULES = {path.stem: ast.parse(path.read_text()) for path in sorted(AHA.glob("*.py")) if path.stem != "__init__"}

# Lowest first. A module may import only from layers below its own, so nothing can loop back,
# and `text` (the word-for-word rule) depends on nothing else in AHA.
LAYERS = [
    {"text", "replay", "usage", "cache", "graph"},
    {"llm", "web", "sources", "excerpt"},
    {"known"},
    {"find"},
    {"server"},
]
TALKS_TO_CLAUDE = {"llm"}
GOES_ON_THE_NETWORK = {"web", "sources"}
NETWORK_IMPORTS = {"urllib.request", "socket", "http.client", "requests", "httpx", "aiohttp"}
MAKES_CHECKED_QUOTES = {"text"}
# Used only by existing tests, which agents may not edit. Each should go when its tests are next opened.
ONLY_TESTS_USE = {"cache.is_open", "find._outside_pages"}


def imports(tree: ast.Module) -> set[str]:
    """Every module this one imports, by full name; AHA's own modules as `aha.<name>`."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # from . import llm / from .text import Page
                found |= {f"aha.{node.module}"} if node.module else {f"aha.{alias.name}" for alias in node.names}
            elif node.module:  # `from urllib import request` counts as urllib.request too
                found |= {node.module} | {f"{node.module}.{alias.name}" for alias in node.names}
    return found


def own(tree: ast.Module) -> set[str]:
    return {name.split(".")[1] for name in imports(tree) if name.startswith("aha.")}


def test_every_module_has_a_layer():
    placed = set().union(*LAYERS)
    assert set(MODULES) == placed, "a new module needs a place in LAYERS; a removed one needs taking out"
    assert sum(len(layer) for layer in LAYERS) == len(placed), "a module is in two layers"


def test_a_module_imports_only_from_layers_below_it():
    below: set[str] = set()
    for layer in LAYERS:
        for name in sorted(layer):
            too_high = own(MODULES[name]) - below
            assert not too_high, f"{name}.py imports {sorted(too_high)}, which are not in a layer below it"
        below |= layer


def test_only_llm_talks_to_claude():
    callers = {name for name, tree in MODULES.items() if any(i.split(".")[0] == "anthropic" for i in imports(tree))}
    assert callers == TALKS_TO_CLAUDE


def test_only_web_and_sources_go_on_the_network():
    callers = {name for name, tree in MODULES.items() if imports(tree) & NETWORK_IMPORTS}
    assert callers == GOES_ON_THE_NETWORK


def type_notes(tree: ast.Module) -> set[int]:
    """Every node that sits inside a type annotation, where naming a type makes nothing."""
    notes: list[ast.expr | None] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.arg | ast.AnnAssign):
            notes.append(node.annotation)
        elif isinstance(node, ast.FunctionDef):
            notes.append(node.returns)
    return {id(inner) for note in notes if note for inner in ast.walk(note)}


def test_a_checked_quote_is_made_only_by_the_check():
    """Outside text.py, `CheckedQuote` may be imported and written in type annotations, and nothing else:
    not called, not cast to, not given another name to be called by."""
    makers = set()
    for name, tree in MODULES.items():
        notes = type_notes(tree)
        for node in ast.walk(tree):
            named_here = getattr(node, "id", None) or getattr(node, "attr", None)
            if named_here == "CheckedQuote" and id(node) not in notes:
                makers.add(name)
    assert makers == MAKES_CHECKED_QUOTES


def top_level_names(tree: ast.Module) -> list[str]:
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.ClassDef):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names += [target.id for target in node.targets if isinstance(target, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.append(node.target.id)
    return names


def test_nothing_in_the_server_is_left_unused():
    """Every top-level function, class and constant in aha/ is used by the product: the server itself,
    the browser tests that drive it, or tools/. A name only the unit tests use is dead code with a test.
    Matching is by name alone, so an unused function that shares its name with a used one is not noticed."""
    product = [*AHA.glob("*.py"), *(ROOT / "browser_test").glob("*.py"), *(ROOT / "tools").glob("*.py")]
    used: set[str] = set()
    for path in product:
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Name):
                used.add(node.id)
            elif isinstance(node, ast.Attribute):
                used.add(node.attr)
    unused = {f"{module}.{name}" for module, tree in MODULES.items() for name in top_level_names(tree) if name not in used}
    assert unused == ONLY_TESTS_USE
