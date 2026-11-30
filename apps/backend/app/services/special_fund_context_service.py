from __future__ import annotations

import json
from uuid import uuid4

from app.db.sqlite import get_sqlite_connection
from app.services.log_service import write_operation_log


class SpecialFundContextService:
    def save(self, project_id: str, payload: dict) -> dict:
        name = str(payload.get("fund_program_name") or "").strip()
        fund_type = str(payload.get("fund_type") or "").strip()
        if not name or not fund_type:
            raise ValueError("专项资金项目名称和资金类型不能为空")
        context_id = payload.get("id") or str(uuid4())
        calculated, completeness_items = self._calculate_completeness(payload)
        calculate_completeness = bool(payload.get("calculate_completeness"))
        data_completeness = calculated if calculate_completeness else payload.get("data_completeness")
        stored_calculated = calculated if calculate_completeness else None
        with get_sqlite_connection() as conn:
            existing_context = conn.execute(
                "SELECT project_id FROM special_fund_context_extensions WHERE id = ?",
                (context_id,),
            ).fetchone()
            if existing_context and existing_context["project_id"] != project_id:
                raise ValueError("该专项资金背景属于其他项目，不能在当前项目修改")
            self._validate_project_references(conn, project_id, payload)
            conn.execute(
                """
                INSERT INTO special_fund_context_extensions (
                    id, project_id, fund_program_name, fund_type, fund_source, fund_purpose,
                    restricted_use, allocation_batch_id, allocation_amount, allocation_date,
                    disbursement_account_id, receiving_account_id, beneficiary_person_id,
                    beneficiary_company_id, approved_amount, paid_amount, payment_date, project_name,
                    reviewer_ids_json, approver_ids_json, handler_ids_json, source_document_ids_json,
                    data_completeness, verification_status, fund_program_id, fund_policy_id,
                    fund_policy_version, beneficiary_qualification, application_id, fund_project_id,
                    acceptance_event_id, contract_id, invoice_ids_json, calculated_data_completeness,
                    completeness_items_json, updated_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, CURRENT_TIMESTAMP
                )
                ON CONFLICT(id) DO UPDATE SET
                    fund_program_name = excluded.fund_program_name,
                    fund_type = excluded.fund_type,
                    fund_source = excluded.fund_source,
                    fund_purpose = excluded.fund_purpose,
                    restricted_use = excluded.restricted_use,
                    allocation_batch_id = excluded.allocation_batch_id,
                    allocation_amount = excluded.allocation_amount,
                    allocation_date = excluded.allocation_date,
                    disbursement_account_id = excluded.disbursement_account_id,
                    receiving_account_id = excluded.receiving_account_id,
                    beneficiary_person_id = excluded.beneficiary_person_id,
                    beneficiary_company_id = excluded.beneficiary_company_id,
                    approved_amount = excluded.approved_amount,
                    paid_amount = excluded.paid_amount,
                    payment_date = excluded.payment_date,
                    project_name = excluded.project_name,
                    reviewer_ids_json = excluded.reviewer_ids_json,
                    approver_ids_json = excluded.approver_ids_json,
                    handler_ids_json = excluded.handler_ids_json,
                    source_document_ids_json = excluded.source_document_ids_json,
                    data_completeness = excluded.data_completeness,
                    verification_status = excluded.verification_status,
                    fund_program_id = excluded.fund_program_id,
                    fund_policy_id = excluded.fund_policy_id,
                    fund_policy_version = excluded.fund_policy_version,
                    beneficiary_qualification = excluded.beneficiary_qualification,
                    application_id = excluded.application_id,
                    fund_project_id = excluded.fund_project_id,
                    acceptance_event_id = excluded.acceptance_event_id,
                    contract_id = excluded.contract_id,
                    invoice_ids_json = excluded.invoice_ids_json,
                    calculated_data_completeness = excluded.calculated_data_completeness,
                    completeness_items_json = excluded.completeness_items_json,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    context_id, project_id, name, fund_type, payload.get("fund_source"), payload.get("fund_purpose"),
                    payload.get("restricted_use"), payload.get("allocation_batch_id"), payload.get("allocation_amount"),
                    payload.get("allocation_date"), payload.get("disbursement_account_id"), payload.get("receiving_account_id"),
                    payload.get("beneficiary_person_id"), payload.get("beneficiary_company_id"), payload.get("approved_amount"),
                    payload.get("paid_amount"), payload.get("payment_date"), payload.get("project_name"),
                    self._json(payload.get("reviewer_ids")), self._json(payload.get("approver_ids")),
                    self._json(payload.get("handler_ids")), self._json(payload.get("source_document_ids")),
                    data_completeness, payload.get("verification_status", "pending"),
                    payload.get("fund_program_id"), payload.get("fund_policy_id"), payload.get("fund_policy_version"),
                    payload.get("beneficiary_qualification"), payload.get("application_id"), payload.get("fund_project_id"),
                    payload.get("acceptance_event_id"), payload.get("contract_id"), self._json(payload.get("invoice_ids")),
                    stored_calculated, json.dumps(completeness_items, ensure_ascii=False),
                ),
            )
        write_operation_log(
            project_id=project_id, user_id=None, action_type="SPECIAL_FUND_CONTEXT_LINKED",
            target_type="special_fund_context", target_id=context_id,
            detail={"fund_type": fund_type, "verification_status": payload.get("verification_status", "pending")},
        )
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"专项资金背景更新：{context_id}")
        return self.get(project_id, context_id)

    def get(self, project_id: str, context_id: str) -> dict | None:
        with get_sqlite_connection() as conn:
            row = conn.execute(
                "SELECT * FROM special_fund_context_extensions WHERE project_id = ? AND id = ?",
                (project_id, context_id),
            ).fetchone()
        return self._deserialize(dict(row)) if row else None

    def list(self, project_id: str) -> list[dict]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM special_fund_context_extensions WHERE project_id = ? ORDER BY payment_date DESC, created_at DESC",
                (project_id,),
            ).fetchall()
        return [self._deserialize(dict(row)) for row in rows]

    def status(self, project_id: str) -> dict:
        contexts = self.list(project_id)
        if not contexts:
            return {"available": False, "status": "NOT_APPLICABLE", "contexts": []}
        complete = [item for item in contexts if self.item_status(item) == "APPLICABLE"]
        return {
            "available": True,
            "status": "APPLICABLE" if complete else "INSUFFICIENT_DATA",
            "contexts": contexts,
        }

    @classmethod
    def item_status(cls, context: dict | None) -> str:
        if not context or context.get("verification_status") == "excluded":
            return "INSUFFICIENT_DATA"
        completeness = context.get("calculated_data_completeness")
        if completeness is None:
            completeness = context.get("data_completeness")
        return (
            "APPLICABLE"
            if context.get("verification_status") == "verified" and cls._as_float(completeness) >= 0.7
            else "INSUFFICIENT_DATA"
        )

    def delete(self, project_id: str, context_id: str) -> None:
        with get_sqlite_connection() as conn:
            exists = conn.execute(
                "SELECT 1 FROM special_fund_context_extensions WHERE project_id = ? AND id = ?",
                (project_id, context_id),
            ).fetchone()
            if not exists:
                raise ValueError("专项资金项目不存在")
            conn.execute(
                "DELETE FROM special_fund_context_extensions WHERE project_id = ? AND id = ?",
                (project_id, context_id),
            )
        write_operation_log(
            project_id=project_id, user_id=None, action_type="SPECIAL_FUND_CONTEXT_REMOVED",
            target_type="special_fund_context", target_id=context_id, detail={},
        )
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"专项资金背景删除：{context_id}")

    @staticmethod
    def _json(value) -> str:
        return json.dumps(SpecialFundContextService._identifier_list(value), ensure_ascii=False)

    @classmethod
    def _validate_project_references(cls, conn, project_id: str, payload: dict) -> None:
        scalar_references = (
            ("disbursement_account_id", "project_accounts", "拨款账户"),
            ("receiving_account_id", "project_accounts", "收款账户"),
            ("beneficiary_person_id", "project_people", "受益人员"),
            ("beneficiary_company_id", "project_companies", "受益单位"),
            ("acceptance_event_id", "case_duty_events", "验收事项"),
        )
        list_references = (
            ("reviewer_ids", "project_people", "审核人员"),
            ("approver_ids", "project_people", "审批人员"),
            ("handler_ids", "project_people", "经办人员"),
            ("source_document_ids", "source_files", "来源材料"),
        )
        for field, table, label in scalar_references:
            cls._reject_cross_project_reference(conn, project_id, table, payload.get(field), label)
        for field, table, label in list_references:
            for reference_id in cls._identifier_list(payload.get(field)):
                cls._reject_cross_project_reference(conn, project_id, table, reference_id, label)

    @staticmethod
    def _reject_cross_project_reference(conn, project_id: str, table: str, reference_id, label: str) -> None:
        normalized = str(reference_id or "").strip()
        if not normalized:
            return
        row = conn.execute(
            f"SELECT project_id FROM {table} WHERE id = ? LIMIT 1", (normalized,),
        ).fetchone()
        if row and row["project_id"] != project_id:
            raise ValueError(f"{label}不属于当前项目，请重新选择")

    @staticmethod
    def _as_list(value) -> list:
        if value is None or value == "":
            return []
        return value if isinstance(value, list) else [value]

    @staticmethod
    def _identifier_list(value) -> list[str]:
        result = []
        for item in SpecialFundContextService._as_list(value):
            if not isinstance(item, (str, int, float)):
                continue
            normalized = str(item).strip()
            if normalized and normalized not in result:
                result.append(normalized)
        return result

    @staticmethod
    def _as_float(value) -> float:
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _deserialize(item: dict) -> dict:
        for source, target in (
            ("reviewer_ids_json", "reviewer_ids"),
            ("approver_ids_json", "approver_ids"),
            ("handler_ids_json", "handler_ids"),
            ("source_document_ids_json", "source_document_ids"),
            ("invoice_ids_json", "invoice_ids"),
        ):
            raw_value = item.pop(source, None)
            try:
                parsed = json.loads(raw_value) if isinstance(raw_value, str) and raw_value else raw_value
            except (json.JSONDecodeError, TypeError):
                parsed = None
            item[target] = SpecialFundContextService._identifier_list(parsed)
        raw_items = item.pop("completeness_items_json", None)
        try:
            parsed_items = json.loads(raw_items) if isinstance(raw_items, str) and raw_items else raw_items
        except (json.JSONDecodeError, TypeError):
            parsed_items = None
        item["completeness_items"] = [row for row in (parsed_items or []) if isinstance(row, dict)]
        return item

    @classmethod
    def _calculate_completeness(cls, payload: dict) -> tuple[float, list[dict]]:
        checks = (
            ("项目基本信息", 0.10, bool(payload.get("fund_program_name") and payload.get("fund_type"))),
            ("政策或拨付依据", 0.15, bool(payload.get("fund_policy_id") or payload.get("source_document_ids"))),
            ("资金来源、用途和限制", 0.15, bool(payload.get("fund_source") and payload.get("fund_purpose") and payload.get("restricted_use"))),
            ("拨付批次、金额和日期", 0.15, bool(payload.get("allocation_batch_id") and (payload.get("paid_amount") or payload.get("allocation_amount")) and (payload.get("payment_date") or payload.get("allocation_date")))),
            ("拨款和收款账户", 0.15, bool(payload.get("disbursement_account_id") and payload.get("receiving_account_id"))),
            ("受益对象和资格", 0.10, bool((payload.get("beneficiary_person_id") or payload.get("beneficiary_company_id")) and payload.get("beneficiary_qualification"))),
            ("审核、审批或经办人员", 0.10, bool(payload.get("reviewer_ids") or payload.get("approver_ids") or payload.get("handler_ids"))),
            ("合同、发票或验收材料", 0.10, bool(payload.get("contract_id") or payload.get("invoice_ids") or payload.get("acceptance_event_id"))),
        )
        items = [{"label": label, "weight": weight, "complete": complete} for label, weight, complete in checks]
        return round(sum(weight for _, weight, complete in checks if complete), 4), items


special_fund_context_service = SpecialFundContextService()
