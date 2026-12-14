"""Verify the frozen UI selection independently of source-based UI tests."""
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
bundle_assets = run_path(str(ROOT / "packaging/bundle_assets.py"))["bundle_assets"]


class PackagingAssetsTests(unittest.TestCase):
    def test_all_runtime_ui_modules_are_selected(self):
        selected = set(bundle_assets(ROOT))
        modules = {p.relative_to(ROOT) for p in (ROOT / "ui/js").rglob("*")
                   if p.is_file() and p.suffix.lower() in (".js", ".mjs")}
        self.assertIn(Path("ui/js/market-workbench.mjs"), modules)
        self.assertFalse(modules - selected, str(modules - selected))

    def test_unrecognized_module_fails_closed(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "ui/js/extra/new-module.mjs"
            module.parent.mkdir(parents=True)
            module.write_text("export const test = true;\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "UI modules missing from package allowlist"):
                list(bundle_assets(root))
