import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_public_release import inspect_content
from validate_public_seed import validate_public_seed


@pytest.mark.parametrize("path", ["data/app.sqlite", "build/output.exe", "docs/backup.zip", ".env"])
def test_release_rejects_private_artifacts(path):
    assert inspect_content(Path(path), b"")[0]["kind"] == "private_or_generated_artifact"


def test_secret_report_never_repeats_secret():
    token = "gh" + "p_" + "x" * 30
    findings = inspect_content(Path("example.py"), token.encode())
    assert findings[0]["kind"] == "credential_token"
    assert token not in json.dumps(findings)
    assert not inspect_content(Path("example.py"), b'api_key = "placeholder"')


def test_public_seed_rejects_forged_empty_manifest(tmp_path):
    seed = tmp_path / "empty"
    subprocess.run([sys.executable, str(ROOT / "scripts/prepare_windows_seed.py"), "--output", str(seed)], check=True, capture_output=True)
    assert validate_public_seed(seed)["contains_user_data"] is False
    database = seed / "data/app.sqlite"
    with sqlite3.connect(database) as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('fake-1', '合成测试', 'FAKE')")
    manifest_path = seed / "seed-manifest.json"
    manifest = json.loads(manifest_path.read_text())
    with database.open("rb") as handle:
        manifest["app_sqlite_sha256"] = hashlib.file_digest(handle, "sha256").hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="用户记录"):
        validate_public_seed(seed)


def test_private_project_requires_explicit_opt_in(tmp_path):
    result = subprocess.run([sys.executable, str(ROOT / "scripts/prepare_windows_seed.py"), "--project-id", "fake-project", "--output", str(tmp_path / "seed")], capture_output=True)
    assert result.returncode != 0
    assert not (tmp_path / "seed").exists()
