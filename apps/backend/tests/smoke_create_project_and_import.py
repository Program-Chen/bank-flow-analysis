from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.sqlite import run_sqlite_migrations
from app.services.import_service import import_service
from app.services.project_service import project_service


def main() -> None:
    run_sqlite_migrations()
    project = project_service.create_project(
        SimpleNamespace(
            project_name="public-sample-018",
            project_code="DEMO-2026-001",
            description="MVP 演示项目",
            investigation_start_date="2024-01-01",
            investigation_end_date="2024-12-31",
        )
    )
    sample = Path(__file__).resolve().parents[1] / "sample_data" / "sample_transactions.csv"
    source_file = import_service.register_file(
        project_id=project["id"],
        temp_path=sample,
        original_filename=sample.name,
    )
    print({"project_id": project["id"], "source_file_id": source_file["id"], "duplicate": source_file["duplicate"]})


if __name__ == "__main__":
    main()
