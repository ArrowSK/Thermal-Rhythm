"""Guard against runtime monkey patching and test-only code in production.

A conservative static check, not a proof of correctness. Test directories are excluded.
"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "thermal_rhythm"
BANNED_MODULES = {"unittest.mock", "pytest", "mock", "pytest_homeassistant"}
BANNED_NAMES = {"setattr", "delattr", "exec", "eval", "monkeypatch", "MagicMock", "AsyncMock"}

def check(path):
    source = path.read_text()
    if path.suffix == ".js":
        if re.search(r"\.prototype\s*(?:\.|\[)|Object\.defineProperty\s*\(|\beval\s*\(", source):
            return ["runtime prototype mutation or dynamic evaluation"]
        return []
    tree = ast.parse(source)
    errors = []
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
            imported.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module or ""]
            if node.module == "unittest" and any(alias.name == "mock" for alias in node.names):
                modules.append("unittest.mock")
            imported.update(alias.asname or alias.name for alias in node.names)
        else:
            continue
        if any(module == bad or module.startswith(bad + ".") for module in modules for bad in BANNED_MODULES):
            errors.append(f"{node.lineno}: test dependency in production")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BANNED_NAMES:
            errors.append(f"{node.lineno}: dynamic mutation or execution")
        if isinstance(node, ast.Attribute):
            if node.attr in ("__dict__", "__class__", "__bases__") and (isinstance(node.ctx, ast.Store) or node.attr == "__dict__"):
                errors.append(f"{node.lineno}: direct object internals")
            if isinstance(node.ctx, (ast.Store, ast.Del)) and isinstance(node.value, ast.Name) and node.value.id in imported:
                errors.append(f"{node.lineno}: imported object mutation")
        if isinstance(node, ast.Subscript) and isinstance(node.ctx, (ast.Store, ast.Del)):
            if isinstance(node.value, ast.Attribute) and node.value.attr == "modules":
                errors.append(f"{node.lineno}: module registry mutation")
    return errors

def main():
    files = sorted([*ROOT.rglob("*.py"), *ROOT.rglob("*.js")])
    problems = [f"{path.relative_to(ROOT)}: {error}" for path in files for error in check(path)]
    if problems:
        raise SystemExit("\n".join(problems))
    print(f"Production hygiene: {len(files)} Python/JavaScript files checked; no prohibited mutation or test dependencies.")

if __name__ == "__main__":
    main()
