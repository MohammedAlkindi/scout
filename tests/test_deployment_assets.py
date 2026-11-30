"""Exercise the production entrypoint, not just the local development mount."""
import json
import os
from pathlib import Path
import subprocess
import sys


def test_production_entrypoint_serves_built_browser_modules():
    if not Path("public/assets/main.js").exists():
        # CI's initial Python pass precedes the frontend build. The postbuild
        # and browser passes run the asset check after compilation.
        return
    script = """
from fastapi.testclient import TestClient
from app import app
response = TestClient(app).get('/assets/main.js')
assert response.status_code == 200, response.text
assert 'fetchRecommendation' in response.text
"""
    subprocess.run([sys.executable, "-c", script], env={**os.environ, "VERCEL": "1"}, check=True)


def test_pwa_manifest_and_service_worker():
    manifest = Path("public/manifest.json")
    assert manifest.exists()
    data = json.loads(manifest.read_text("utf8"))
    assert data["name"] == "Scout - Field Planning for Photographers"
    assert data["display"] == "standalone"
    assert data["start_url"] == "/"

    sw = Path("public/sw.js")
    assert sw.exists()
    sw_text = sw.read_text("utf8")
    assert "addEventListener('fetch'" in sw_text
    assert "addEventListener('install'" in sw_text


def test_service_worker_precaches_exactly_the_built_modules():
    """A module missing from the precache list breaks the offline field plan."""
    import re

    sw_text = Path("public/sw.js").read_text("utf8")
    listed = set(re.findall(r"'(/assets/[^']+\.js)'", sw_text))
    source = {
        "/assets/" + path.relative_to("src").with_suffix(".js").as_posix()
        for path in Path("src").rglob("*.ts")
    }
    assert listed == source
