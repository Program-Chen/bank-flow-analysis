from app.services.special_fund_context_service import special_fund_context_service


class SpecialFundEvidenceService:
    def context_map(self, project_id: str) -> dict[str, dict]:
        return {str(item["id"]): item for item in special_fund_context_service.list(project_id)}

    def enrich(self, anomaly: dict, context: dict | None = None) -> dict:
        missing: list[str] = []
        if not context:
            missing.append("缺少可核对的专项资金项目、拨付批次和用途资料")
        else:
            if not context.get("source_document_ids"):
                missing.append("缺少拨付文件、审批表或政策依据的原始材料")
            if not context.get("fund_policy_id"):
                missing.append("缺少适用政策、文件文号或政策版本")
            if not (context.get("beneficiary_person_id") or context.get("beneficiary_company_id")):
                missing.append("缺少受益人或收款主体及其资格资料")
            elif not context.get("beneficiary_qualification"):
                missing.append("缺少受益资格条件和资格核验材料")
            if not (context.get("paid_amount") or context.get("allocation_amount")):
                missing.append("缺少审批金额、拨付金额或批次金额")
            if not (context.get("payment_date") or context.get("allocation_date")):
                missing.append("缺少审批、拨付或支付日期")
            if not (context.get("reviewer_ids") or context.get("approver_ids") or context.get("handler_ids")):
                missing.append("缺少审核、审批或经办人员信息")
            if not (context.get("fund_purpose") or context.get("restricted_use")):
                missing.append("缺少资金用途和限制使用条件")
            if not (context.get("contract_id") or context.get("invoice_ids") or context.get("acceptance_event_id")):
                missing.append("缺少合同、发票或验收材料")

        anomaly_type = str(anomaly.get("anomaly_type") or "")
        if any(token in anomaly_type for token in ("RETURN", "FAST_OUT", "CONCENTRATION")):
            missing.append("缺少后续收款账户实际控制关系和最终资金用途材料")

        candidates = [
            "受益人具备合法资格，申请、审核和发放手续完整",
            "资金对应真实项目，合同、发票、验收和付款相互一致",
            "资金属于政策允许的退款、结余退回或用途调整",
        ]
        if any(token in anomaly_type for token in ("RETURN", "FAST_OUT")):
            candidates.append("后续转账属于真实采购、工程分包、劳务支付或正常还款")

        completeness_value = (context or {}).get("calculated_data_completeness")
        if completeness_value is None:
            completeness_value = (context or {}).get("data_completeness")
        completeness = self._as_float(completeness_value) * 100
        anomaly["counterevidence"] = list(anomaly.get("manual_counterevidence") or [])
        anomaly["normal_explanation_candidates"] = candidates
        anomaly["missing_elements"] = list(dict.fromkeys(missing))
        anomaly["evidence_completeness_score"] = round(max(0.0, min(100.0, completeness)), 2)
        return anomaly

    @staticmethod
    def _as_float(value) -> float:
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0


special_fund_evidence_service = SpecialFundEvidenceService()
