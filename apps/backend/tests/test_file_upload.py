from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.files import router
from app.schemas.project import ProjectCreate
from app.services.project_service import project_service


@pytest.mark.parametrize(("endpoint", "field"), [("", "file"), ("/batch", "files")])
def test_uploaded_file_is_registered(endpoint, field):
    app = FastAPI()
    app.include_router(router)
    project = project_service.create_project(ProjectCreate(
        project_name="合成上传回归", project_code=f"UPLOAD-{field}"
    ))
    url = f"/projects/{project['id']}/files"
    data = (Path(__file__).resolve().parents[1] / "sample_data" / "public_demo.csv").read_bytes()

    with TestClient(app) as client:
        response = client.post(f"{url}{endpoint}", files={field: ("synthetic.csv", data, "text/csv")})
        assert response.status_code == 200, response.text
        if endpoint:
            assert response.json()["errors"] == []
            assert response.json()["success_count"] == 1
        files = client.get(url).json()

    assert len(files) == 1
    assert files[0]["original_filename"] == "synthetic.csv"
    assert files[0]["import_status"] == "registered"
