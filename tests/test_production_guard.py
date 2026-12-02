import tempfile
import unittest
from pathlib import Path
from tools.check_production import check

class ProductionGuardTests(unittest.TestCase):
    def scan(self,code,extension=".py"):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/("sample"+extension)
            file.write_text(code)
            return check(file)

    def test_detects_common_runtime_mutations(self):
        for code in (
            "from unittest import mock",
            "import homeassistant as ha\nha.core.HomeAssistant.run = lambda: None",
            "import builtins\nbuiltins.setattr(object, 'foo', 1)",
            "import sys\nsys.modules.update({})",
            "from somewhere import SETTINGS\nSETTINGS['enabled'] = False",
            "object.__setattr__(instance, 'state', None)",
        ):
            with self.subTest(code=code):
                self.assertTrue(self.scan(code))
        self.assertTrue(self.scan("HTMLElement.prototype.foo = function() {};",".js"))

    def test_owned_state_and_read_only_imports_allowed(self):
        self.assertEqual(self.scan("import json\nclass Zone:\n    def update(self):\n        self.state = json.loads('{}')\n"),[])
