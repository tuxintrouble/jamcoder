"""What a guest's code may not do at the host (stdlib only).

A guest of a session runs Python at the host, with the host's rights. Python
has no sandbox that holds: through `__class__`, `getattr` with a built name
or an object of Renardo's that imported `os`, a determined guest gets out of
any list. This check is a hurdle against slips and blunt tries, not against
an attacker: the host plays only with people it trusts.

Renardo code needs none of it: players, patterns, `Clock`, `Scale`, `var`,
functions and loops of one's own pass.
"""

from __future__ import annotations

import ast

# names that reach the computer instead of the music
BLOCKED_NAMES = frozenset(
    {
        "open", "exec", "eval", "compile", "__import__", "getattr", "setattr", "delattr",
        "globals", "locals", "vars", "dir", "input", "breakpoint", "help", "exit", "quit",
        "memoryview", "os", "sys", "subprocess", "shutil", "socket", "pathlib", "importlib",
        "builtins", "ctypes", "signal", "threading", "multiprocessing", "pickle", "marshal",
        "io", "tempfile", "glob", "Path",
    }
)  # fmt: skip


def problem(code: str) -> tuple[str, int] | None:
    """What in `code` does not run as a guest's, and its line (1-based), or
    None. Code that does not parse passes: Renardo reports the error itself."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            return "import", node.lineno
        if isinstance(node, ast.Name) and node.id in BLOCKED_NAMES:
            return node.id, node.lineno
        if isinstance(node, ast.Name | ast.Attribute | ast.arg | ast.FunctionDef | ast.ClassDef):
            name = _name(node)
            if name.startswith("__") or (isinstance(node, ast.Attribute) and name.startswith("_")):
                return name, node.lineno  # into Python's insides, or an object's private parts
    return None


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.arg):
        return node.arg
    return getattr(node, "name", "")
