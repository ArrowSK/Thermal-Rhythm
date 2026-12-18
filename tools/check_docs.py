"""Check maintained guide links and settings reference coverage without dependencies."""
import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "thermal_rhythm"
GUIDES = [
    "README.md", "SECURITY.md", "docs/USER_GUIDE.md", "docs/BOILER.md", "docs/GETTING_STARTED.md",
    "docs/SETTINGS_GUIDE.md", "docs/TROUBLESHOOTING.md", "docs/MIGRATION_GUIDE.md",
    "docs/TECHNICAL_INDEX.md", "docs/SECURITY_PRIVACY.md", "docs/RELEASE_ACCEPTANCE.md",
    "docs/PERFORMANCE.md", "docs/SHARED_HEATING.md", "docs/CODE_REVIEW.md",
    "docs/PRODUCTION_VALIDATION.md",
]

def main():
    strings = json.loads((COMPONENT / "strings.json").read_text())
    english = json.loads((COMPONENT / "translations/en.json").read_text())
    assert strings == english, "English translation differs from source strings"
    parsed = ast.parse((COMPONENT / "config_flow.py").read_text())
    assignment = next(n for n in parsed.body if isinstance(n, ast.Assign)
                      and any(isinstance(t, ast.Name) and t.id == "SETTINGS_GROUPS" for t in n.targets))
    groups = ast.literal_eval(assignment.value)
    labels = strings["options"]["step"]["settings"]["data"]
    keys = [key for group in groups.values() for key in group]
    assert len(keys) == len(set(keys)) and set(keys) == set(labels), "Settings coverage mismatch"
    guide = (ROOT / "docs/SETTINGS_GUIDE.md").read_text()
    for group, fields in groups.items():
        section = strings["options"]["step"][group]["data"]
        for key in fields:
            assert section[key] == labels[key], f"Inconsistent label: {key}"
            label = labels[key].replace("|", r"\|")
            assert f"| {label} |" in guide, f"Missing setting: {key}"
    for path in GUIDES:
        file = ROOT / path
        for link in re.findall(r"\]\(([^)]+)\)", file.read_text()):
            if "://" in link or link.startswith("#"):
                continue
            target = link.split("#", 1)[0]
            assert (file.parent / target).exists(), f"Broken link in {path}: {link}"
    print(f"Documentation: {len(GUIDES)} guides; {len(keys)} settings; English labels match.")

if __name__ == "__main__":
    main()
