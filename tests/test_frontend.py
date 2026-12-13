"""Frontend modules must parse as ES modules: a single syntax error blanks the whole dashboard."""
import shutil
import subprocess
from pathlib import Path

import pytest

JS = sorted((Path(__file__).resolve().parent.parent / "web" / "assets" / "js").rglob("*.js"))
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
@pytest.mark.parametrize("path", JS, ids=lambda p: p.name)
def test_js_module_parses(path):
    r = subprocess.run([NODE, "--input-type=module", "--check"], input=path.read_text(encoding="utf-8"),
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, f"{path.name}: {r.stderr.strip()}"
