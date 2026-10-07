#!/usr/bin/env python3
"""Import a fabricated CSV through the existing pipeline into an isolated root."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description="生成纯合成演示项目，不读取已有用户数据")
    parser.add_argument("--output", type=Path, required=True, help="独立的演示运行目录")
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    if output == ROOT or (output / "data" / "app.sqlite").exists():
        parser.error("请使用没有数据库的独立目录，演示脚本不会覆盖现有项目")
    os.environ["BANK_FLOW_ROOT_DIR"] = str(output)
    sys.path.insert(0, str(ROOT / "apps/backend"))

    from app.db.init_db import init_databases
    from app.db.sqlite import get_sqlite_connection
    from app.schemas.project import ProjectCreate
    from app.services.analysis_refresh_service import analysis_refresh_service
    from app.services.entity_service import entity_service
    from app.services.import_service import import_service
    from app.services.project_service import project_service
    from app.services.settings_service import settings_service

    init_databases()
    settings_service.update({"ollama_enabled": False})
    project = project_service.create_project(ProjectCreate(
        project_name="合成演示项目 · 无真实资料", project_code="PUBLIC-DEMO",
        description="人物、单位、账户和金额全部为合成样本，仅展示软件功能。",
        investigation_start_date="2026-06-01", investigation_end_date="2026-06-30",
    ))
    source = import_service.register_file(
        project_id=project["id"], temp_path=ROOT / "apps/backend/sample_data/public_demo.csv",
        original_filename="合成演示交易流水.csv",
    )
    parsed = import_service.parse_registered_file(project_id=project["id"], source_file_id=source["id"])
    people = entity_service.list_entities(project["id"], "person")
    by_name = {person["person_name"]: person["id"] for person in people}
    if "演示人员甲" in by_name:
        entity_service.update_person_profile(project["id"], by_name["演示人员甲"], {
            "work_unit": "演示单位", "job_title": "项目经办人", "case_role": "合成样本主要对象",
            "verification_status": "verified", "source_type": "synthetic_demo",
            "source_text": "该档案完全为演示编造，不对应任何真实人员。",
        })
    if "演示人员甲" in by_name and "演示人员乙" in by_name:
        with get_sqlite_connection() as conn:
            conn.execute(
                """INSERT INTO entity_relations (
                    id, project_id, subject_type, subject_id, subject_text,
                    relation_type, target_type, target_id, target_text,
                    confidence, verification_status, source_text
                ) VALUES ('demo-spouse', ?, 'person', ?, '演示人员甲',
                    '配偶', 'person', ?, '演示人员乙', 1, 'verified', '合成演示关系')""",
                (project["id"], by_name["演示人员甲"], by_name["演示人员乙"]),
            )
    result = analysis_refresh_service.refresh(project["id"])
    print(json.dumps({"project_id": project["id"], "synthetic": True,
                      "transactions": parsed["transaction_count"], "analysis": result}, ensure_ascii=False))


if __name__ == "__main__":
    main()
