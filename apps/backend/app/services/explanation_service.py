class ExplanationService:
    def build(
        self,
        *,
        profile: dict,
        anomaly: dict,
        path: dict,
        duty_events: list[dict],
        matched_relationship: dict | None,
        matched_account: dict | None = None,
        scenario=None,
        fund_context: dict | None = None,
        authority_context: list[dict] | None = None,
        resource_context: list[dict] | None = None,
    ) -> dict:
        authority_description = (
            scenario.authority_description if scenario
            else "主要对象在调查期间具有与工程或专项资金相关的职权"
        )
        path_description = (
            scenario.path_description if scenario
            else "专项/集体资金入账后，系统在已导入流水中发现资金流向主要对象或关系人账户"
        )
        authority_items = authority_context or []
        authority_verified = bool(authority_items) and all(
            item.get("verification_status") == "verified" for item in authority_items
        )
        authority_fact_description = (
            f"已核实资料显示，主要对象在调查期间具有以下相关职权：{authority_description}"
            if authority_verified
            else f"现有资料将以下职权列为待核对依据：{authority_description}"
        )
        supporting = [
            {
                "fact_type": anomaly.get("supporting_fact_type") or "SPECIAL_FUND_ANOMALY",
                "description": anomaly.get("description") or anomaly.get("title"),
                "legacy_result_id": anomaly.get("legacy_result_id"),
                "transaction_ids": anomaly.get("involved_transactions", []),
            },
            {
                "fact_type": "SUBJECT_AUTHORITY",
                "description": authority_fact_description,
                "authority_tags": [item.get("authority_tag") for item in authority_items],
                "resource_tags": [item.get("resource_tag") for item in (resource_context or [])],
                "authority_evidence": authority_items,
                "resource_evidence": resource_context or [],
            },
            {
                "fact_type": "FUND_PATH_TO_RELATED_ACCOUNT",
                "description": path_description,
                "transaction_ids": path.get("transaction_ids", []),
                "account_chain": path.get("account_chain", []),
                "amount": path.get("amount"),
            },
        ]
        if matched_account:
            ownership_evidence = matched_account.get("ownership_evidence") or []
            account_name = matched_account.get("account_name") or "该收款账户"
            ownership_verified = any(item.get("verification_status") == "verified" for item in ownership_evidence)
            supporting.append({
                "fact_type": "ACCOUNT_OWNERSHIP",
                "description": (
                    f"已核实{account_name}的账户归属依据"
                    if ownership_verified
                    else f"现有资料提示{account_name}的账户归属，仍需人工核对"
                    if ownership_evidence
                    else f"{account_name}的归属来自历史账户登记，仍需补充原始材料或人工核对依据"
                ),
                "account_id": matched_account.get("id"),
                "owner_entity_type": matched_account.get("owner_entity_type"),
                "owner_entity_id": matched_account.get("owner_entity_id"),
                "verification_status": matched_account.get("verification_status"),
                "ownership_time_status": matched_account.get("ownership_time_status"),
                "ownership_evidence": ownership_evidence,
            })
        if matched_relationship:
            relationship_verified = matched_relationship.get("verification_status") == "verified"
            supporting.append({
                "fact_type": "SUBJECT_RELATIONSHIP",
                "description": (
                    "已核实" if relationship_verified else "现有资料提示"
                ) + f"收款主体与主要对象的关系为：{matched_relationship.get('relation_type') or '待核实关系'}",
                "related_person_id": matched_relationship.get("related_person_id"),
                "verification_status": matched_relationship.get("verification_status"),
                "confidence": matched_relationship.get("confidence"),
                "valid_from": matched_relationship.get("valid_from"),
                "valid_to": matched_relationship.get("valid_to"),
                "time_status": matched_relationship.get("time_status"),
                "source_text": matched_relationship.get("source_text"),
            })
        if duty_events:
            supporting.append({
                "fact_type": "DUTY_EVENT",
                "description": "发现通过关联流水、事项类型、日期、项目或合同核对后与本线索相关的履职事项",
                "event_ids": [item["id"] for item in duty_events],
                "event_evidence": duty_events,
                "correlations": [
                    {
                        "event_id": item["id"],
                        "score": item.get("correlation_score"),
                        "reasons": item.get("correlation_reasons", []),
                    }
                    for item in duty_events
                ],
            })
        if fund_context:
            supporting.append({
                "fact_type": "SPECIAL_FUND_CONTEXT",
                "description": (
                    f"已关联并核对专项资金项目：{fund_context.get('fund_program_name') or '未命名项目'}"
                    if anomaly.get("context_status") == "APPLICABLE"
                    else f"暂时关联专项资金项目：{fund_context.get('fund_program_name') or '未命名项目'}，背景资料仍不完整"
                ),
                "special_fund_program_id": fund_context.get("id"),
                "fund_type": fund_context.get("fund_type"),
                "fund_policy_id": fund_context.get("fund_policy_id"),
                "contract_id": fund_context.get("contract_id"),
            })

        counterevidence = []
        normal_explanations = []
        for event in duty_events:
            for explanation in event.get("normal_explanations", []):
                normal_explanations.append(str(explanation))
        normal_explanations.extend(
            str(item) for item in anomaly.get("normal_explanation_candidates", []) if item
        )

        missing = []
        if not duty_events:
            missing.append("缺少与资金时间相匹配的审批、拨付或验收事项")
        if not any(item.get("contract_id") for item in duty_events):
            missing.append("缺少合同及合同相对方核对")
        if not any(item.get("acceptance_reference") for item in duty_events):
            missing.append("缺少项目验收资料核对")
        if not any(item.get("source_document_ids") or item.get("source_text") for item in duty_events):
            missing.append("缺少审批、拨付或验收原始材料")
        if matched_relationship and matched_relationship.get("verification_status") != "verified":
            missing.append("关系人身份尚未核实")
        if matched_relationship and matched_relationship.get("time_status") == "unknown":
            missing.append("主要对象与收款主体的关系有效时间尚未核对")
        if matched_account and not matched_account.get("ownership_evidence") and matched_account.get("id") not in profile.get("controlled_account_ids", []):
            missing.append("缺少收款账户归属的原始材料或人工核对依据")
        if matched_account and matched_account.get("ownership_time_status") == "unknown" and matched_account.get("id") not in profile.get("controlled_account_ids", []):
            missing.append("收款账户归属的有效时间尚未核对")
        if authority_items and any(not (item.get("source_text") or item.get("source_id")) for item in authority_items):
            missing.append("缺少相关职权的原始材料或来源说明")
        if resource_context and any(not (item.get("source_text") or item.get("source_id")) for item in resource_context):
            missing.append("缺少管理资金或资源范围的原始材料或来源说明")
        if anomaly.get("context_status") != "APPLICABLE":
            missing.append("专项资金项目、批次、用途或受益资格资料不完整")
        missing.extend(str(item) for item in anomaly.get("missing_elements", []) if item)
        if profile.get("subject_type") in {"STATE_OWNED_ENTERPRISE_MANAGER", "STATE_OWNED_ENTERPRISE_STAFF"} and profile.get("public_duty_status") != "confirmed":
            missing.append("国企人员在相关事项中是否履行公共管理职责尚未核实")
        if profile.get("subject_type") == "PUBLIC_INSTITUTION_MANAGER" and profile.get("public_duty_status") != "confirmed":
            missing.append("事业单位管理人员在相关事项中的管理职责和权限范围尚未核实")
        if profile.get("subject_type") == "NON_STATE_ENTERPRISE_MANAGER" and not profile.get("organization_id"):
            missing.append("尚未核实主要对象任职企业，不能确认企业资金与其管理职责的关系")
        if profile.get("subject_type") in {"VILLAGE_SECRETARY", "VILLAGE_DIRECTOR", "GRASSROOTS_ORGANIZATION_MANAGER"} and not set(profile.get("legal_status_tags") or []) & {"ASSIST_GOV_ADMINISTRATION", "MANAGE_VILLAGE_COLLECTIVE_AFFAIRS"}:
            missing.append("需要区分该事项属于协助政府管理还是村集体事务")
        if path.get("stop_reason"):
            missing.append(path["stop_reason"])
        return {
            "supporting_facts": supporting,
            "counterevidence": counterevidence,
            "normal_explanations": sorted(set(normal_explanations)),
            "missing_elements": list(dict.fromkeys(missing)),
        }


explanation_service = ExplanationService()
