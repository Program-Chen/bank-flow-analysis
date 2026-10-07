import json
import re
import urllib.error
import urllib.request
from datetime import date
from uuid import uuid4

from app.db.sqlite import get_sqlite_connection
from app.db.duckdb import get_duckdb_connection
from app.services.log_service import write_operation_log
from app.services.account_identity_service import account_identity_service


class EntityService:
    _company_suffixes = (
        "公司", "集团", "事务所", "合作社", "银行", "支行", "分行", "信用社", "联社", "农商行",
        "委员会", "人民政府", "政府", "财政局", "财政所", "管理局", "中心", "医院", "学校",
        "研究院", "协会", "学会", "基金会", "事业单位", "村", "社区", "商店", "厂",
    )

    def list_entities(self, project_id: str, entity_type: str) -> list[dict]:
        mapping = {"person": ("project_people", "person_name"), "company": ("project_companies", "company_name"), "account": ("project_accounts", "account_number")}
        if entity_type not in mapping:
            raise ValueError("不支持的实体类型")
        table, label = mapping[entity_type]
        with get_sqlite_connection() as conn:
            if entity_type == "person":
                rows = conn.execute(
                    """SELECT pp.*, pp.person_name AS display_name,
                              COUNT(DISTINCT pa.id) AS account_count,
                              SUM(CASE WHEN pa.verification_status = 'verified' THEN 1 ELSE 0 END) AS verified_account_count,
                              (SELECT COUNT(*) FROM entity_relations er
                               WHERE er.project_id = pp.project_id
                                 AND (er.subject_id = pp.id OR er.target_id = pp.id
                                      OR er.subject_text = pp.person_name OR er.target_text = pp.person_name)) AS relation_count
                       FROM project_people pp
                       LEFT JOIN project_accounts pa
                         ON pa.project_id = pp.project_id
                        AND pa.owner_entity_type = 'person' AND pa.owner_entity_id = pp.id
                       WHERE pp.project_id = ?
                       GROUP BY pp.id
                       ORDER BY pp.created_at DESC""",
                    (project_id,),
                ).fetchall()
            else:
                rows = conn.execute(f"SELECT *, {label} AS display_name FROM {table} WHERE project_id = ? ORDER BY created_at DESC", (project_id,)).fetchall()
        return [dict(row) for row in rows]

    def get_person_profile(self, project_id: str, person_id: str) -> dict:
        with get_sqlite_connection() as conn:
            person = conn.execute(
                "SELECT * FROM project_people WHERE project_id = ? AND id = ?",
                (project_id, person_id),
            ).fetchone()
            if not person:
                raise ValueError("人员不存在")
            accounts = conn.execute(
                """SELECT id, account_name, account_number, card_number, bank_name, account_type,
                          verification_status, created_at
                   FROM project_accounts
                   WHERE project_id = ? AND owner_entity_type = 'person' AND owner_entity_id = ?
                   ORDER BY verification_status, bank_name, account_number""",
                (project_id, person_id),
            ).fetchall()
            relations = conn.execute(
                """SELECT * FROM entity_relations
                   WHERE project_id = ?
                     AND (subject_id = ? OR target_id = ? OR subject_text = ? OR target_text = ?)
                   ORDER BY created_at DESC""",
                (project_id, person_id, person_id, person["person_name"], person["person_name"]),
            ).fetchall()
        profile = dict(person)
        try:
            profile["aliases"] = json.loads(profile.get("aliases") or "[]")
        except json.JSONDecodeError:
            profile["aliases"] = [item.strip() for item in str(profile.get("aliases") or "").split(",") if item.strip()]
        account_items = [dict(row) for row in accounts]
        if account_items:
            with get_sqlite_connection() as conn:
                evidence_rows = conn.execute(
                    f"""SELECT * FROM account_ownership_evidence
                        WHERE project_id = ? AND account_id IN ({','.join('?' for _ in account_items)})
                          AND verification_status NOT IN ('rejected', 'excluded', 'unresolved')
                        ORDER BY CASE WHEN link_type = 'manual_verification' THEN 0 ELSE 1 END, created_at DESC""",
                    (project_id, *(item["id"] for item in account_items)),
                ).fetchall()
            evidence_by_account: dict[str, list[dict]] = {item["id"]: [] for item in account_items}
            for row in evidence_rows:
                evidence = dict(row)
                try:
                    detail = json.loads(evidence.get("evidence_json") or "{}")
                except (TypeError, json.JSONDecodeError):
                    detail = {}
                evidence["source_text"] = detail.get("source_text") or detail.get("basis")
                evidence_by_account[evidence["account_id"]].append(evidence)
            for item in account_items:
                item["ownership_evidence"] = evidence_by_account.get(item["id"], [])
        relation_items = [dict(row) for row in relations]
        company_relations = [
            item for item in relation_items
            if item.get("subject_type") == "company" or item.get("target_type") == "company"
            or str(item.get("subject_text") or "").endswith(self._company_suffixes)
            or str(item.get("target_text") or "").endswith(self._company_suffixes)
        ]
        sources = []
        if profile.get("source_type") or profile.get("source_text"):
            sources.append({"source_type": profile.get("source_type") or "人工录入", "source_text": profile.get("source_text") or "-", "status": profile.get("verification_status")})
        for item in relation_items:
            if item.get("source_text"):
                sources.append({"source_type": "关系依据", "source_text": item["source_text"], "status": item.get("verification_status")})
        return {
            "person": profile,
            "accounts": account_items,
            "relations": relation_items,
            "company_relations": company_relations,
            "information_sources": sources,
            "summary": {
                "account_count": len(accounts),
                "verified_account_count": sum(1 for row in accounts if row["verification_status"] == "verified"),
                "relation_count": len(relation_items),
                "pending_count": sum(1 for row in accounts if row["verification_status"] != "verified")
                    + sum(1 for row in relations if row["verification_status"] != "verified"),
            },
        }

    def update_person_profile(self, project_id: str, person_id: str, values: dict) -> dict:
        allowed = {
            "person_name", "gender", "birth_date", "nationality", "id_card_no", "phone",
            "household_address", "current_address", "work_unit", "department", "job_title",
            "occupation", "annual_income", "role_tag", "case_role", "fund_role",
            "economic_profile", "information_attribute", "verification_status", "source_type", "source_text",
        }
        updates = {key: value for key, value in values.items() if key in allowed}
        if "aliases" in values:
            aliases = values["aliases"]
            if isinstance(aliases, str):
                aliases = [item.strip() for item in re.split(r"[,，、]", aliases) if item.strip()]
            updates["aliases"] = json.dumps(aliases or [], ensure_ascii=False)
        if "is_public_official" in values:
            updates["is_public_official"] = 1 if values["is_public_official"] else 0
        if not updates:
            raise ValueError("没有可保存的人员信息")
        with get_sqlite_connection() as conn:
            before = conn.execute(
                "SELECT * FROM project_people WHERE project_id = ? AND id = ?", (project_id, person_id)
            ).fetchone()
            if not before:
                raise ValueError("人员不存在")
            if not str(updates.get("person_name", before["person_name"]) or "").strip():
                raise ValueError("姓名不能为空")
            assignments = ", ".join(f"{key} = ?" for key in updates)
            conn.execute(
                f"UPDATE project_people SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE project_id = ? AND id = ?",
                (*updates.values(), project_id, person_id),
            )
        write_operation_log(
            project_id=project_id, user_id=None, action_type="update_person_profile",
            target_type="person", target_id=person_id,
            detail={"before": dict(before), "changes": updates},
        )
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"人员信息更新：{person_id}")
        return self.get_person_profile(project_id, person_id)

    def update_relation(self, project_id: str, relation_id: str, values: dict) -> dict:
        allowed = {
            "relation_type", "valid_from", "valid_to", "information_attribute",
            "confidence", "verification_status", "source_text",
        }
        updates = {key: value for key, value in values.items() if key in allowed}
        valid_from = updates.get("valid_from")
        valid_to = updates.get("valid_to")
        try:
            start = date.fromisoformat(valid_from) if valid_from else None
            end = date.fromisoformat(valid_to) if valid_to else None
        except (TypeError, ValueError) as exc:
            raise ValueError("关系有效期格式无效，请使用YYYY-MM-DD") from exc
        if start and end and start > end:
            raise ValueError("关系开始日期不能晚于结束日期")
        if "confidence" in updates and updates["confidence"] is not None:
            try:
                confidence = float(updates["confidence"])
            except (TypeError, ValueError) as exc:
                raise ValueError("关系可信度必须在0到1之间") from exc
            if not 0 <= confidence <= 1:
                raise ValueError("关系可信度必须在0到1之间")
            updates["confidence"] = confidence
        if updates.get("verification_status") not in {None, "pending", "verified", "excluded", "conflict"}:
            raise ValueError("关系核实状态无效")
        if not updates:
            raise ValueError("没有可更新的关系信息")
        with get_sqlite_connection() as conn:
            exists = conn.execute(
                "SELECT id FROM entity_relations WHERE project_id = ? AND id = ?",
                (project_id, relation_id),
            ).fetchone()
            if not exists:
                raise ValueError("关系记录不存在")
            assignments = ", ".join(f"{key} = ?" for key in updates)
            conn.execute(
                f"UPDATE entity_relations SET {assignments} WHERE project_id = ? AND id = ?",
                (*updates.values(), project_id, relation_id),
            )
            row = conn.execute(
                "SELECT * FROM entity_relations WHERE project_id = ? AND id = ?",
                (project_id, relation_id),
            ).fetchone()
        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="ENTITY_RELATION_UPDATED",
            target_type="entity_relation",
            target_id=relation_id,
            detail={"updated_fields": sorted(updates), "verification_status": updates.get("verification_status")},
        )
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"主体关系更新：{relation_id}")
        return dict(row)

    def reconcile_statement_accounts(self, project_id: str, source_file_id: str) -> list[dict]:
        """以流水本方户名为依据建立账户归属；自动结果均保留待人工确认状态。"""
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                SELECT account_number, MAX(NULLIF(card_number, '')) AS card_number,
                       MAX(NULLIF(account_name, '')) AS account_name, MAX(NULLIF(bank_name, '')) AS bank_name
                FROM transactions
                WHERE project_id = ? AND source_file_id = ?
                  AND NULLIF(TRIM(account_number), '') IS NOT NULL
                GROUP BY account_number
                ORDER BY account_number
                """,
                [project_id, source_file_id],
            ).fetchall()

        linked = []
        with get_sqlite_connection() as conn:
            for account_number, card_number, account_name, bank_name in rows:
                number = str(account_number).strip()
                name = str(account_name or '').strip()
                bank = str(bank_name or '').strip()
                card = str(card_number or '').strip()
                inferred_type = account_identity_service.infer_account_type(card or number, name)
                if card and card != number:
                    inferred_type = {"code": "bank_account", "label": "银行账号（关联卡号）", "confidence": 0.94, "basis": "原始材料同时提供了银行账号和独立银行卡号"}
                match_sql, match_params = account_identity_service.sqlite_match_condition((number, card))
                account = conn.execute(
                    f"SELECT * FROM project_accounts WHERE project_id = ? AND {match_sql} LIMIT 1",
                    (project_id, *match_params),
                ).fetchone()
                if account:
                    account_id = account["id"]
                    conn.execute(
                        """UPDATE project_accounts
                           SET account_name = COALESCE(NULLIF(account_name, ''), ?),
                               bank_name = COALESCE(NULLIF(bank_name, ''), ?),
                               card_number = COALESCE(NULLIF(card_number, ''), ?),
                               account_type = COALESCE(NULLIF(account_type, ''), ?),
                               account_type_confidence = COALESCE(account_type_confidence, ?),
                               account_type_basis = COALESCE(NULLIF(account_type_basis, ''), ?)
                           WHERE id = ?""",
                        (name, bank, card or None, inferred_type["code"], inferred_type["confidence"], inferred_type["basis"], account_id),
                    )
                    owner_type, owner_id = account["owner_entity_type"], account["owner_entity_id"]
                    if account["verification_status"] != "verified" and name.endswith(self._company_suffixes):
                        candidate_type, candidate_id = self._resolve_statement_owner(conn, project_id, name)
                        if candidate_type == "company" and candidate_id and (owner_type, owner_id) != (candidate_type, candidate_id):
                            owner_type, owner_id = candidate_type, candidate_id
                            conn.execute(
                                "UPDATE project_accounts SET owner_entity_type = ?, owner_entity_id = ?, verification_status = 'pending' WHERE id = ?",
                                (owner_type, owner_id, account_id),
                            )
                else:
                    account_id = str(uuid4())
                    owner_type, owner_id = self._resolve_statement_owner(conn, project_id, name)
                    conn.execute(
                        """INSERT INTO project_accounts
                           (id, project_id, account_name, account_number, card_number, bank_name, account_type, account_type_confidence, account_type_basis, owner_entity_type, owner_entity_id, verification_status)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')""",
                        (account_id, project_id, name or None, number, card or None, bank or None, inferred_type["code"], inferred_type["confidence"], inferred_type["basis"], owner_type, owner_id),
                    )

                if not owner_id and name:
                    candidate_type, candidate_id = self._resolve_statement_owner(conn, project_id, name)
                    excluded = candidate_id and conn.execute(
                        """SELECT 1 FROM account_ownership_exclusions
                           WHERE project_id = ? AND account_id = ? AND owner_entity_type = ? AND owner_entity_id = ?""",
                        (project_id, account_id, candidate_type, candidate_id),
                    ).fetchone()
                    if not excluded:
                        owner_type, owner_id = candidate_type, candidate_id
                        conn.execute(
                            "UPDATE project_accounts SET owner_entity_type = ?, owner_entity_id = ?, verification_status = 'pending' WHERE id = ?",
                            (owner_type, owner_id, account_id),
                        )
                if not owner_id:
                    continue

                evidence = conn.execute(
                    """SELECT id FROM account_ownership_evidence
                       WHERE project_id = ? AND account_id = ? AND source_file_id = ? AND owner_entity_id = ?""",
                    (project_id, account_id, source_file_id, owner_id),
                ).fetchone()
                if not evidence:
                    conn.execute(
                        """INSERT INTO account_ownership_evidence
                           (id, project_id, account_id, owner_entity_type, owner_entity_id, source_file_id, confidence, verification_status, evidence_json)
                           VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
                        (str(uuid4()), project_id, account_id, owner_type, owner_id, source_file_id, 0.92,
                         json.dumps({"account_name": name, "account_number": number, "bank_name": bank, "basis": "流水本方户名与账号"}, ensure_ascii=False)),
                    )
                linked.append({"account_id": account_id, "account_number": number, "card_number": card, "account_name": name, "bank_name": bank, "account_type": inferred_type, "owner_entity_type": owner_type, "owner_entity_id": owner_id, "verification_status": "pending"})

            if linked:
                conn.execute(
                    "UPDATE source_files SET detected_account_name = ?, detected_account_number = ? WHERE id = ? AND project_id = ?",
                    (linked[0]["account_name"], linked[0]["account_number"], source_file_id, project_id),
                )
        return linked

    def _resolve_statement_owner(self, conn, project_id: str, account_name: str) -> tuple[str | None, str | None]:
        if not account_name:
            return None, None
        company = conn.execute(
            "SELECT id FROM project_companies WHERE project_id = ? AND (company_name = ? OR short_name = ?) LIMIT 1",
            (project_id, account_name, account_name),
        ).fetchone()
        if company:
            return "company", company["id"]
        if account_name.endswith(self._company_suffixes):
            entity_id = str(uuid4())
            organization_type = self._infer_organization_type(account_name)
            conn.execute(
                """INSERT INTO project_companies
                   (id, project_id, company_name, organization_type, verification_status, source_type)
                   VALUES (?, ?, ?, ?, 'pending', 'statement')""",
                (entity_id, project_id, account_name, organization_type),
            )
            return "company", entity_id
        person = conn.execute(
            "SELECT id FROM project_people WHERE project_id = ? AND person_name = ? LIMIT 1",
            (project_id, account_name),
        ).fetchone()
        if person:
            return "person", person["id"]
        for row in conn.execute("SELECT id, aliases FROM project_people WHERE project_id = ?", (project_id,)).fetchall():
            try:
                if account_name in json.loads(row["aliases"] or "[]"):
                    return "person", row["id"]
            except json.JSONDecodeError:
                continue
        entity_id = str(uuid4())
        conn.execute(
            """INSERT INTO project_people (id, project_id, person_name, verification_status, source_type)
               VALUES (?, ?, ?, 'pending', 'statement')""",
            (entity_id, project_id, account_name),
        )
        return "person", entity_id

    @staticmethod
    def _infer_organization_type(name: str) -> str:
        if any(word in name for word in ("人民政府", "财政局", "财政所", "管理局", "行政局", "国库")):
            return "government"
        if any(word in name for word in ("村民委员会", "居民委员会", "村集体", "社区", "合作社")):
            return "collective"
        if any(word in name for word in ("学校", "医院", "事业单位", "研究院")):
            return "institution"
        if any(word in name for word in ("协会", "学会", "基金会", "社会团体")):
            return "social_organization"
        return "company"

    def list_file_ownerships(self, project_id: str, source_file_id: str) -> list[dict]:
        with get_duckdb_connection() as conn:
            transaction_accounts = conn.execute(
                """SELECT DISTINCT account_number, card_number FROM transactions
                   WHERE project_id = ? AND source_file_id = ? AND NULLIF(TRIM(account_number), '') IS NOT NULL""",
                [project_id, source_file_id],
            ).fetchall()
            source_accounts = sorted({
                number
                for row in transaction_accounts
                for value in row
                if (number := account_identity_service.normalize_number(value))
            })
        if not source_accounts:
            return []
        account_match, account_params = account_identity_service.sqlite_match_condition(source_accounts, table_alias="pa")
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                f"""SELECT pa.id AS account_id, pa.account_name, pa.account_number, pa.card_number, pa.bank_name,
                          pa.owner_entity_type, pa.owner_entity_id, pa.verification_status,
                          pp.person_name, pc.company_name, COALESCE(aoe.confidence, 0) AS confidence,
                          COALESCE(aoe.link_type, 'unresolved') AS link_type, aoe.source_file_id,
                          aoe.valid_from, aoe.valid_to, aoe.evidence_json
                   FROM project_accounts pa
                   LEFT JOIN project_people pp ON pp.id = pa.owner_entity_id AND pa.owner_entity_type = 'person'
                   LEFT JOIN project_companies pc ON pc.id = pa.owner_entity_id AND pa.owner_entity_type = 'company'
                   LEFT JOIN account_ownership_evidence aoe ON aoe.account_id = pa.id AND aoe.source_file_id = ?
                   WHERE pa.project_id = ? AND {account_match}
                   ORDER BY pa.account_number""",
                (source_file_id, project_id, *account_params),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row) | {"owner_name": row["person_name"] or row["company_name"] or "待识别"}
            try:
                detail = json.loads(item.get("evidence_json") or "{}")
            except (TypeError, json.JSONDecodeError):
                detail = {}
            item["source_text"] = detail.get("source_text") or detail.get("basis")
            result.append(item)
        return result

    def update_account_ownership(
        self, project_id: str, account_id: str, decision: str = "confirm",
        owner_entity_type: str | None = None, owner_entity_id: str | None = None,
        owner_name: str | None = None, excluded_owner_entity_type: str | None = None,
        excluded_owner_entity_id: str | None = None, reason: str | None = None,
        verification_status: str = "verified", valid_from: str | None = None,
        valid_to: str | None = None, confidence: float = 1.0,
        source_text: str | None = None,
    ) -> dict:
        if decision not in {"confirm", "reassign", "exclude", "unknown"}:
            raise ValueError("不支持的账户归属核实结论")
        try:
            start = date.fromisoformat(valid_from) if valid_from else None
            end = date.fromisoformat(valid_to) if valid_to else None
        except (TypeError, ValueError) as exc:
            raise ValueError("账户归属有效期格式无效，请使用YYYY-MM-DD") from exc
        if start and end and start > end:
            raise ValueError("账户归属开始日期不能晚于结束日期")
        try:
            confidence = float(confidence)
        except (TypeError, ValueError) as exc:
            raise ValueError("账户归属可信度必须在0到1之间") from exc
        if not 0 <= confidence <= 1:
            raise ValueError("账户归属可信度必须在0到1之间")
        with get_sqlite_connection() as conn:
            account = conn.execute("SELECT * FROM project_accounts WHERE id = ? AND project_id = ?", (account_id, project_id)).fetchone()
            if not account:
                raise ValueError("账户不存在")
            before = dict(account)
            rejected_type = excluded_owner_entity_type or account["owner_entity_type"]
            rejected_id = excluded_owner_entity_id or account["owner_entity_id"]

            if decision in {"exclude", "unknown"}:
                if decision == "exclude" and rejected_type and rejected_id:
                    conn.execute(
                        """INSERT INTO account_ownership_exclusions
                           (id, project_id, account_id, owner_entity_type, owner_entity_id, reason)
                           VALUES (?, ?, ?, ?, ?, ?)
                           ON CONFLICT(project_id, account_id, owner_entity_type, owner_entity_id)
                           DO UPDATE SET reason = excluded.reason, created_at = CURRENT_TIMESTAMP""",
                        (str(uuid4()), project_id, account_id, rejected_type, rejected_id, reason),
                    )
                result_status = "rejected" if decision == "exclude" else "unresolved"
                conn.execute(
                    "UPDATE project_accounts SET owner_entity_type = NULL, owner_entity_id = NULL, verification_status = ? WHERE id = ?",
                    (result_status, account_id),
                )
                conn.execute(
                    "UPDATE account_ownership_evidence SET verification_status = ? WHERE project_id = ? AND account_id = ?",
                    (result_status, project_id, account_id),
                )
                result = {"account_id": account_id, "owner_entity_type": None, "owner_entity_id": None, "verification_status": result_status, "decision": decision}
            else:
                if owner_entity_type not in {"person", "company"}:
                    raise ValueError("请选择账户的正确所有人")
                table = "project_people" if owner_entity_type == "person" else "project_companies"
                label = "person_name" if owner_entity_type == "person" else "company_name"
                if not owner_entity_id and owner_name:
                    owner = conn.execute(f"SELECT id FROM {table} WHERE project_id = ? AND {label} = ?", (project_id, owner_name.strip())).fetchone()
                    if owner:
                        owner_entity_id = owner["id"]
                    else:
                        owner_entity_id = str(uuid4())
                        conn.execute(
                            f"INSERT INTO {table} (id, project_id, {label}, verification_status, source_type) VALUES (?, ?, ?, 'verified', 'manual')",
                            (owner_entity_id, project_id, owner_name.strip()),
                        )
                if not owner_entity_id:
                    raise ValueError("请选择或填写账户归属主体")
                owner = conn.execute(f"SELECT id FROM {table} WHERE id = ? AND project_id = ?", (owner_entity_id, project_id)).fetchone()
                if not owner:
                    raise ValueError("归属主体不存在")
                if decision == "reassign" and rejected_type and rejected_id and rejected_id != owner_entity_id:
                    conn.execute(
                        """INSERT INTO account_ownership_exclusions
                           (id, project_id, account_id, owner_entity_type, owner_entity_id, reason)
                           VALUES (?, ?, ?, ?, ?, ?)
                           ON CONFLICT(project_id, account_id, owner_entity_type, owner_entity_id)
                           DO UPDATE SET reason = excluded.reason, created_at = CURRENT_TIMESTAMP""",
                        (str(uuid4()), project_id, account_id, rejected_type, rejected_id, reason),
                    )
                conn.execute(
                    "UPDATE project_accounts SET owner_entity_type = ?, owner_entity_id = ?, verification_status = ? WHERE id = ?",
                    (owner_entity_type, owner_entity_id, verification_status, account_id),
                )
                conn.execute(
                    """UPDATE account_ownership_evidence
                       SET verification_status = 'rejected'
                       WHERE project_id = ? AND account_id = ?
                         AND (owner_entity_type != ? OR owner_entity_id != ?)
                         AND verification_status != 'rejected'""",
                    (project_id, account_id, owner_entity_type, owner_entity_id),
                )
                manual_evidence = conn.execute(
                    """SELECT id FROM account_ownership_evidence
                       WHERE project_id = ? AND account_id = ? AND owner_entity_type = ?
                         AND owner_entity_id = ? AND link_type = 'manual_verification'
                       ORDER BY created_at DESC LIMIT 1""",
                    (project_id, account_id, owner_entity_type, owner_entity_id),
                ).fetchone()
                evidence_payload = json.dumps({
                    "basis": "办案人员人工核对账户归属",
                    "source_text": source_text or reason,
                }, ensure_ascii=False)
                evidence_id = manual_evidence["id"] if manual_evidence else str(uuid4())
                if manual_evidence:
                    conn.execute(
                        """UPDATE account_ownership_evidence
                           SET confidence = ?, verification_status = ?, evidence_json = ?,
                               valid_from = ?, valid_to = ?
                           WHERE id = ?""",
                        (confidence, verification_status, evidence_payload, valid_from, valid_to, evidence_id),
                    )
                else:
                    conn.execute(
                        """INSERT INTO account_ownership_evidence (
                               id, project_id, account_id, owner_entity_type, owner_entity_id,
                               link_type, confidence, verification_status, evidence_json,
                               valid_from, valid_to
                           ) VALUES (?, ?, ?, ?, ?, 'manual_verification', ?, ?, ?, ?, ?)""",
                        (evidence_id, project_id, account_id, owner_entity_type, owner_entity_id,
                         confidence, verification_status, evidence_payload, valid_from, valid_to),
                    )
                result = {
                    "account_id": account_id, "owner_entity_type": owner_entity_type,
                    "owner_entity_id": owner_entity_id, "verification_status": verification_status,
                    "decision": decision, "ownership_evidence_id": evidence_id,
                    "valid_from": valid_from, "valid_to": valid_to, "confidence": confidence,
                }
        write_operation_log(
            project_id=project_id, user_id=None, action_type="verify_account_ownership",
            target_type="project_account", target_id=account_id,
            detail={"decision": decision, "reason": reason or source_text, "before": before, "after": result},
        )
        if result.get("ownership_evidence_id"):
            write_operation_log(
                project_id=project_id, user_id=None,
                action_type="ACCOUNT_OWNERSHIP_EVIDENCE_UPDATED",
                target_type="account_ownership_evidence",
                target_id=result["ownership_evidence_id"],
                detail={
                    "account_id": account_id,
                    "owner_entity_type": result.get("owner_entity_type"),
                    "owner_entity_id": result.get("owner_entity_id"),
                    "valid_from": valid_from,
                    "valid_to": valid_to,
                    "confidence": confidence,
                },
            )
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"账户归属核实：{account_id}")
        return result

    @staticmethod
    def rebuild_after_ownership_change(project_id: str) -> dict:
        """归属变更会同时改变内部划转、交易对手和风险口径，统一在后台重建。"""
        from app.services.algorithm_service import algorithm_service
        from app.services.analysis_refresh_service import analysis_refresh_service
        from app.services.extended_field_service import extended_field_service
        from app.services.fund_source_service import fund_source_service

        fund_source_service.classify_project(project_id)
        extended_field_service.enrich_project(project_id, force=True)
        algorithm_service.build_profiles(project_id)
        return analysis_refresh_service.refresh(project_id)

    def list_merge_history(self, project_id: str) -> list[dict]:
        with get_sqlite_connection() as conn:
            rows = conn.execute("SELECT * FROM entity_merge_history WHERE project_id = ? ORDER BY created_at DESC", (project_id,)).fetchall()
        return [dict(row) for row in rows]

    def merge_preview(self, project_id: str, entity_type: str, source_id: str, target_id: str) -> dict:
        mapping = {"person": ("project_people", "person_name"), "company": ("project_companies", "company_name"), "account": ("project_accounts", "account_number")}
        if entity_type not in mapping: raise ValueError("不支持的实体类型")
        table, identity = mapping[entity_type]
        with get_sqlite_connection() as conn:
            source = conn.execute(f"SELECT * FROM {table} WHERE id=? AND project_id=?", (source_id,project_id)).fetchone()
            target = conn.execute(f"SELECT * FROM {table} WHERE id=? AND project_id=?", (target_id,project_id)).fetchone()
            if not source or not target: raise ValueError("待合并实体不存在")
            source_text = str(source[identity] or "")
            relations = conn.execute("SELECT COUNT(*) FROM entity_relations WHERE project_id=? AND (subject_text=? OR target_text=?)", (project_id,source_text,source_text)).fetchone()[0]
            tags = conn.execute("SELECT COUNT(*) FROM manual_tags WHERE project_id=? AND target_key LIKE ?", (project_id,f"%{source_text}%")).fetchone()[0]
        return {"source": dict(source), "target": dict(target), "affected": {"relations": relations, "manual_tags": tags, "account_ownership": 0 if entity_type == "account" else 0}, "warning": "合并会迁移引用至目标实体；原实体可通过合并历史撤销恢复。"}
    def parse_text(self, project_id: str, text: str) -> dict:
        people = []
        companies = []
        accounts = []
        relations = []
        clues = []
        counterparty_match = re.search(r"(?:交易对手|开户名称|户名)[：:\s]*([^，。；\n]{1,80})", text)
        counterparty_name = counterparty_match.group(1).strip() if counterparty_match else ""
        bank_match = re.search(r"(?:开户行|开户银行)[：:\s]*([^，。；\n]{2,80})", text)
        bank_name = bank_match.group(1).strip() if bank_match else None
        organization_suffix_pattern = "|".join(
            sorted((re.escape(item) for item in self._company_suffixes), key=len, reverse=True)
        )
        organization_names = list(dict.fromkeys(
            match.strip()
            for match in re.findall(
                rf"([一-龥A-Za-z0-9（）()·\-]{{2,60}}(?:{organization_suffix_pattern}))",
                text,
            )
            if match.strip() != bank_name or match.strip() == counterparty_name
        ))
        for name in organization_names:
            companies.append({
                "name": name,
                "organization_type": self._infer_organization_type(name),
                "attribute": "fact",
                "confidence": 0.94,
                "verification_status": "pending",
                "source_text": name,
            })
        for name in dict.fromkeys(re.findall(r"(?<!公司)([赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜][某一-龥]{0,2})", text)):
            if any(name in organization_name for organization_name in organization_names):
                continue
            people.append({"name": name, "attribute": "fact", "confidence": 0.72, "verification_status": "pending", "source_text": name})
        counterparty_is_organization = bool(counterparty_name and counterparty_name.endswith(self._company_suffixes))
        if counterparty_name and not counterparty_is_organization and not any(item.get("name") == counterparty_name for item in people):
            people.append({"name": counterparty_name, "attribute": "fact", "confidence": 0.9, "verification_status": "pending", "source_text": counterparty_match.group(0)})
        for account in dict.fromkeys(re.findall(r"(?:账号|账户|卡号|尾号)[：:\s]*([0-9]{4,30})", text)):
            accounts.append({
                "account_number": account,
                "account_tail": account[-4:],
                "account_name": counterparty_name or None,
                "bank_name": bank_name,
                "account_type": "对公账户" if counterparty_is_organization else "个人账户",
                "owner_name": counterparty_name or None,
                "owner_entity_type": "company" if counterparty_is_organization else "person",
                "attribute": "fact",
                "confidence": 0.95,
                "verification_status": "pending",
                "source_text": account,
            })
        for subject, target, relation in re.findall(r"([一-龥某]{1,4})系([^，。；\n]{1,30}?)(配偶|妻子|丈夫|法定代表人|实际控制人|股东|亲属)", text):
            relations.append({"subject": subject, "relation_type": relation, "target": target, "attribute": "fact", "confidence": 0.68, "verification_status": "pending", "source_text": f"{subject}系{target}{relation}"})
        for subject, target in re.findall(r"([一-龥某]{1,4})(?:可能|疑似)?替([一-龥某]{1,4})(?:代持|代收|代付)", text):
            relations.append({"subject": subject, "relation_type": "疑似代持/代收/代付", "target": target, "attribute": "inference", "confidence": 0.45, "verification_status": "pending", "source_text": f"{subject}可能替{target}代持"})
        for match in re.finditer(r"(可能|疑似|大概|据说|初步判断)[^。；\n]{0,80}", text):
            clues.append({"description": match.group(0), "attribute": "inference", "confidence": 0.45, "verification_status": "pending", "source_text": match.group(0)})
        batch_id = str(uuid4())
        result = {"people": people, "companies": companies, "accounts": accounts, "relations": relations, "clues": clues, "engine": "rules"}
        ollama_result = self._parse_with_ollama(text)
        if ollama_result:
            result = self._merge_ollama_result(result, ollama_result)
            result["engine"] = "ollama+rules"
        result["candidates"] = self._candidate_matches(project_id, result)
        with get_sqlite_connection() as conn:
            conn.execute("INSERT INTO nlp_import_batches (id, project_id, original_text, parsed_result_json, status) VALUES (?, ?, ?, ?, 'pending')", (batch_id, project_id, text, json.dumps(result, ensure_ascii=False)))
        return {"batch_id": batch_id, "original_text": text, "result": result, "status": "pending"}

    def _parse_with_ollama(self, text: str) -> dict | None:
        """Optional local-only enhancement. Failure silently retains deterministic extraction."""
        from app.services.settings_service import settings_service
        config = settings_service.get()
        if not config.get("ollama_enabled", True):
            return None
        prompt = """从以下中文材料中提取人员、单位组织、账户、关系和疑似线索。单位组织包括企业、政府机关、财政部门、村居委员会、合作社、事业单位等。只返回JSON对象，字段为people, companies, accounts, relations, clues。companies项目应包含name和organization_type(company/government/collective/other)；accounts项目应尽量包含account_number、account_name、bank_name、owner_name、owner_entity_type(person/company)。关系如有明确时间，应包含valid_from和valid_to，格式为YYYY-MM-DD。每项包含原文依据source_text、attribute(fact/judgment/inference)、confidence(0-1)。含可能、疑似、据说等措辞必须attribute=inference。材料：\n""" + text
        payload = json.dumps({"model": config.get("ollama_model") or "qwen2.5:7b", "prompt": prompt, "stream": False, "format": "json"}).encode("utf-8")
        request = urllib.request.Request(str(config.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/") + "/api/generate", data=payload, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                data = json.loads(response.read().decode("utf-8"))
            return json.loads(data.get("response", "{}"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            return None

    def _merge_ollama_result(self, rules: dict, model: dict) -> dict:
        for key in ("people", "companies", "accounts", "relations", "clues"):
            existing = rules.get(key, [])
            seen = {json.dumps(item, ensure_ascii=False, sort_keys=True) for item in existing}
            for item in model.get(key, []) if isinstance(model.get(key), list) else []:
                if not isinstance(item, dict):
                    continue
                item.setdefault("attribute", "inference")
                item.setdefault("confidence", 0.6)
                item.setdefault("verification_status", "pending")
                item.setdefault("source_text", "本地模型提取")
                fingerprint = json.dumps(item, ensure_ascii=False, sort_keys=True)
                if fingerprint not in seen:
                    existing.append(item)
                    seen.add(fingerprint)
            rules[key] = existing
        return rules

    def _candidate_matches(self, project_id: str, result: dict) -> list[dict]:
        candidates = []
        with get_sqlite_connection() as conn:
            for item in result.get("people", []):
                name = item.get("name")
                if not name:
                    continue
                matches = conn.execute("SELECT id, person_name, phone, id_card_no FROM project_people WHERE project_id = ? AND person_name = ?", (project_id, name)).fetchall()
                candidates.extend({"entity_type": "person", "source_name": name, "candidate": dict(row), "score": 0.85, "reason": "同名人员"} for row in matches)
            for item in result.get("companies", []):
                name = item.get("name")
                if not name:
                    continue
                matches = conn.execute("SELECT id, company_name, credit_code FROM project_companies WHERE project_id = ? AND company_name = ?", (project_id, name)).fetchall()
                candidates.extend({"entity_type": "company", "source_name": name, "candidate": dict(row), "score": 0.9, "reason": "公司全称相同"} for row in matches)
            for item in result.get("accounts", []):
                number = item.get("account_number")
                if not number:
                    continue
                match_sql, match_params = account_identity_service.sqlite_match_condition((number,))
                matches = conn.execute(
                    f"SELECT id, account_number, card_number, account_name FROM project_accounts WHERE project_id = ? AND {match_sql}",
                    (project_id, *match_params),
                ).fetchall()
                candidates.extend({"entity_type": "account", "source_name": number, "candidate": dict(row), "score": 0.99, "reason": "账号相同"} for row in matches)
        return candidates

    def confirm(self, project_id: str, payload: dict) -> dict:
        result = payload.get("result", {})
        inserted = {"people": 0, "companies": 0, "accounts": 0, "relations": 0}
        with get_sqlite_connection() as conn:
            for item in result.get("people", []):
                if not item.get("name") or item.get("verification_status") == "rejected": continue
                exists = conn.execute("SELECT id FROM project_people WHERE project_id = ? AND person_name = ?", (project_id, item["name"])).fetchone()
                if not exists:
                    conn.execute(
                        """INSERT INTO project_people
                           (id, project_id, person_name, aliases, gender, birth_date, id_card_no, phone,
                            work_unit, job_title, role_tag, case_role, fund_role, information_attribute,
                            source_text, verification_status, source_type)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (str(uuid4()), project_id, item["name"], json.dumps(item.get("aliases", []), ensure_ascii=False),
                         item.get("gender"), item.get("birth_date"), item.get("id_card_no"), item.get("phone"),
                         item.get("work_unit"), item.get("job_title"), item.get("role_tag"), item.get("case_role"),
                         item.get("fund_role"), item.get("attribute", "fact"), item.get("source_text"),
                         item.get("verification_status", "verified"), "nlp")); inserted["people"] += 1
            for item in result.get("companies", []):
                if not item.get("name") or item.get("verification_status") == "rejected": continue
                exists = conn.execute("SELECT id FROM project_companies WHERE project_id = ? AND company_name = ?", (project_id, item["name"])).fetchone()
                if not exists:
                    conn.execute(
                        """INSERT INTO project_companies
                           (id, project_id, company_name, short_name, organization_type,
                            supervising_department, case_role, information_attribute,
                            source_text, verification_status, source_type)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (str(uuid4()), project_id, item["name"], item.get("short_name"),
                         item.get("organization_type") or self._infer_organization_type(item["name"]),
                         item.get("supervising_department"), item.get("case_role"),
                         item.get("attribute", "fact"), item.get("source_text"),
                         item.get("verification_status", "pending"), "nlp"),
                    ); inserted["companies"] += 1
            for item in result.get("accounts", []):
                if not item.get("account_number") or item.get("verification_status") == "rejected": continue
                match_sql, match_params = account_identity_service.sqlite_match_condition(
                    (item["account_number"], item.get("card_number"))
                )
                exists = conn.execute(
                    f"SELECT id FROM project_accounts WHERE project_id = ? AND {match_sql} LIMIT 1",
                    (project_id, *match_params),
                ).fetchone()
                owner_name = str(item.get("owner_name") or item.get("account_name") or "").strip()
                owner_entity_type = item.get("owner_entity_type") if item.get("owner_entity_type") in {"person", "company"} else None
                owner_entity_id = None
                if owner_name and owner_entity_type == "company":
                    owner = conn.execute("SELECT id FROM project_companies WHERE project_id = ? AND company_name = ?", (project_id, owner_name)).fetchone()
                    owner_entity_id = owner["id"] if owner else None
                elif owner_name and owner_entity_type == "person":
                    owner = conn.execute("SELECT id FROM project_people WHERE project_id = ? AND person_name = ?", (project_id, owner_name)).fetchone()
                    owner_entity_id = owner["id"] if owner else None
                if not exists:
                    account_id = str(uuid4())
                    conn.execute(
                        """INSERT INTO project_accounts
                           (id, project_id, account_name, account_number, bank_name, account_type,
                            owner_entity_type, owner_entity_id, verification_status)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (account_id, project_id, item.get("account_name") or owner_name, item["account_number"],
                         item.get("bank_name"), item.get("account_type"), owner_entity_type,
                         owner_entity_id, item.get("verification_status", "pending")),
                    ); inserted["accounts"] += 1
                    if owner_entity_id and owner_entity_type:
                        conn.execute(
                            """INSERT INTO account_ownership_evidence
                               (id, project_id, account_id, owner_entity_type, owner_entity_id,
                                link_type, confidence, verification_status, evidence_json)
                               VALUES (?, ?, ?, ?, ?, 'counterparty_intake', ?, 'pending', ?)""",
                            (str(uuid4()), project_id, account_id, owner_entity_type, owner_entity_id,
                             float(item.get("confidence", 0.5)),
                             json.dumps({"basis": "由交易对手信息建档提取，归属仍需人工核实", "source_text": item.get("source_text")}, ensure_ascii=False)),
                        )
                else:
                    conn.execute(
                        """UPDATE project_accounts
                           SET account_name = COALESCE(NULLIF(account_name, ''), ?),
                               bank_name = COALESCE(NULLIF(bank_name, ''), ?),
                               account_type = COALESCE(NULLIF(account_type, ''), ?),
                               owner_entity_type = COALESCE(owner_entity_type, ?),
                               owner_entity_id = COALESCE(owner_entity_id, ?)
                           WHERE id = ?""",
                        (item.get("account_name") or owner_name, item.get("bank_name"), item.get("account_type"),
                         owner_entity_type, owner_entity_id, exists["id"]),
                    )
            for item in result.get("relations", []):
                if not item.get("subject") or not item.get("target") or item.get("verification_status") == "rejected":
                    continue
                conn.execute("INSERT INTO entity_relations (id, project_id, subject_text, relation_type, target_text, information_attribute, confidence, verification_status, source_text, valid_from, valid_to) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (str(uuid4()), project_id, item["subject"], item.get("relation_type") or "关联", item["target"], item.get("attribute", "fact"), item.get("confidence", 0.5), item.get("verification_status", "pending"), item.get("source_text"), item.get("valid_from"), item.get("valid_to"))); inserted["relations"] += 1
            conn.execute("UPDATE nlp_import_batches SET parsed_result_json = ?, status = 'confirmed' WHERE id = ? AND project_id = ?", (json.dumps(result, ensure_ascii=False), payload.get("batch_id"), project_id))
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"自然语言主体建档确认：{payload.get('batch_id') or 'manual'}")
        return {"status": "confirmed", "inserted": inserted}

    def merge_entities(self, project_id: str, entity_type: str, source_id: str, target_id: str) -> dict:
        tables = {"person": ("project_people", "person_name"), "company": ("project_companies", "company_name"), "account": ("project_accounts", "account_number")}
        if entity_type not in tables:
            raise ValueError("不支持的实体类型")
        table, _ = tables[entity_type]
        with get_sqlite_connection() as conn:
            source = conn.execute(f"SELECT * FROM {table} WHERE id = ? AND project_id = ?", (source_id, project_id)).fetchone()
            target = conn.execute(f"SELECT * FROM {table} WHERE id = ? AND project_id = ?", (target_id, project_id)).fetchone()
            if not source or not target:
                raise ValueError("待合并实体不存在")
            identity = tables[entity_type][1]
            source_text, target_text = str(source[identity] or ""), str(target[identity] or "")
            changes = {"relations_subject": 0, "relations_target": 0, "account_ownership": 0, "candidate_links": 0, "manual_tags": 0, "source_text": source_text, "target_text": target_text}
            changes["relations_subject"] = conn.execute("UPDATE entity_relations SET subject_text = ?, subject_id = ? WHERE project_id = ? AND subject_text = ?", (target_text, target_id, project_id, source_text)).rowcount
            changes["relations_target"] = conn.execute("UPDATE entity_relations SET target_text = ?, target_id = ? WHERE project_id = ? AND target_text = ?", (target_text, target_id, project_id, source_text)).rowcount
            if entity_type in {"person", "company"}:
                changes["account_ownership"] = conn.execute("UPDATE project_accounts SET owner_entity_id = ? WHERE project_id = ? AND owner_entity_id = ?", (target_id, project_id, source_id)).rowcount
            changes["candidate_links"] = 0
            if entity_type == "account":
                changes["manual_tags"] = conn.execute("UPDATE manual_tags SET target_key = REPLACE(target_key, ?, ?) WHERE project_id = ? AND target_type = 'counterparty'", (source_text, target_text, project_id)).rowcount
            history_id = str(uuid4())
            conn.execute("INSERT INTO entity_merge_history (id, project_id, entity_type, source_entity_id, target_entity_id, source_snapshot_json) VALUES (?, ?, ?, ?, ?, ?)", (history_id, project_id, entity_type, source_id, target_id, json.dumps({"entity": dict(source), "changes": changes}, ensure_ascii=False)))
            conn.execute(f"DELETE FROM {table} WHERE id = ?", (source_id,))
        with get_duckdb_connection() as conn:
            changes["candidate_links"] = conn.execute("UPDATE entity_resolution_candidates SET matched_entity_id = ? WHERE project_id = ? AND matched_entity_id = ?", [target_id, project_id, source_id]).rowcount
        with get_sqlite_connection() as conn:
            conn.execute("INSERT INTO entity_merge_reference_notes (id, merge_history_id, detail_json) VALUES (?, ?, ?)", (str(uuid4()), history_id, json.dumps(changes, ensure_ascii=False)))
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"主体合并：{history_id}")
        return {"history_id": history_id, "status": "merged"}

    def undo_merge(self, project_id: str, history_id: str) -> dict:
        with get_sqlite_connection() as conn:
            row = conn.execute("SELECT * FROM entity_merge_history WHERE id = ? AND project_id = ? AND status = 'merged'", (history_id, project_id)).fetchone()
            if not row:
                raise ValueError("合并记录不存在或已撤销")
            snapshot_payload = json.loads(row["source_snapshot_json"])
            snapshot = snapshot_payload.get("entity", snapshot_payload)
            changes = snapshot_payload.get("changes", {})
            tables = {"person": "project_people", "company": "project_companies", "account": "project_accounts"}
            table = tables[row["entity_type"]]
            columns = list(snapshot)
            conn.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})", [snapshot[column] for column in columns])
            source_text, target_text = changes.get("source_text", ""), changes.get("target_text", "")
            if source_text and target_text:
                conn.execute("UPDATE entity_relations SET subject_text = ?, subject_id = ? WHERE project_id = ? AND subject_text = ? AND subject_id = ?", (source_text, snapshot["id"], project_id, target_text, row["target_entity_id"]))
                conn.execute("UPDATE entity_relations SET target_text = ?, target_id = ? WHERE project_id = ? AND target_text = ? AND target_id = ?", (source_text, snapshot["id"], project_id, target_text, row["target_entity_id"]))
                if row["entity_type"] == "account":
                    conn.execute("UPDATE manual_tags SET target_key = REPLACE(target_key, ?, ?) WHERE project_id = ? AND target_type = 'counterparty'", (target_text, source_text, project_id))
            conn.execute("UPDATE entity_merge_history SET status = 'undone', undone_at = CURRENT_TIMESTAMP WHERE id = ?", (history_id,))
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"撤销主体合并：{history_id}")
        return {"status": "undone"}


entity_service = EntityService()
