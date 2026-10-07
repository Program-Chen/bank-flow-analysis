import hashlib
import json
from datetime import date
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.models.analysis import AnalysisContext
from app.models.enhanced_analysis import EnhancedClue
from app.services.account_identity_service import account_identity_service
from app.services.clue_merge_service import clue_merge_service
from app.services.explanation_service import explanation_service
from app.services.flow_service import flow_service
from app.services.profile_funding_fact_service import profile_funding_fact_service
from app.services.settings_service import settings_service
from app.services.special_fund_context_service import special_fund_context_service
from app.services.subject_profile_service import subject_profile_service
from app.services.profile_scenario_registry import (
    GOVERNMENT_SCENARIO,
    ProfileScenario,
    profile_scenario_registry,
)


SCENARIO_ID = GOVERNMENT_SCENARIO.scenario_id
SUPPORTED_SUBJECT_TYPES = profile_scenario_registry.supported_subject_types


class ProfileEnhancementService:
    def run(self, context: AnalysisContext, snapshot_id: str) -> dict:
        if not context.main_subject_id:
            raise ValueError("主体增强分析必须选择主要对象")
        profile = subject_profile_service.resolve(context.project_id, context.main_subject_id)
        if not profile:
            raise ValueError("主要对象尚未建立主体身份与职权画像")
        scenario = profile_scenario_registry.resolve(profile["subject_type"], profile.get("legal_status_tags"))
        if not scenario:
            raise ValueError("当前主体类型尚未配置身份与职权增强场景")
        if not profile["complete"]:
            raise ValueError("主体画像不完整：" + "；".join(profile["missing_fields"]))
        relevant_authorities = [
            item for item in profile["authorities"]
            if item.get("authority_tag") in scenario.authority_tags and item.get("verification_status") != "excluded"
        ]
        if not relevant_authorities:
            raise ValueError("调查期间没有与当前主体身份相匹配的有效职权")
        relevant_resources = [
            item for item in profile["resources"]
            if item.get("resource_tag") in scenario.resource_tags and item.get("verification_status") != "excluded"
        ]
        # 派生异常已由上游检测器完成资金路径分析。主体增强只消费统一资金事实，
        # 避免直接绑定某个检测引擎，也避免同一笔资金被重复放大。
        anomalies = profile_funding_fact_service.list_facts(
            context, snapshot_id, profile=profile, scenario=scenario,
        )
        if not anomalies:
            return self._empty(profile, "当前配置快照没有可供增强研判的专项、集体或已核实单位资金事实")
        fact_source_counts = profile_funding_fact_service.source_counts(anomalies)
        fund_contexts = {
            str(item["id"]): item for item in special_fund_context_service.list(context.project_id)
        }

        depth = min(max(int(context.enhancement_options.get("graph_depth") or 4), 1), 5)
        window_days = min(max(int(context.enhancement_options.get("trace_window_days") or 30), 1), 90)
        target_accounts, account_owners = self._target_accounts(
            profile,
            include_related_persons=bool(context.enhancement_options.get("include_related_persons", True)),
        )
        clues: list[EnhancedClue] = []
        skipped_fund_type_count = 0
        trace_cache: dict[str, dict | None] = {}
        graph_trace_duration = 0.0
        for anomaly in anomalies:
            applicable_scenarios = set(anomaly.get("applicable_scenario_ids") or [])
            if applicable_scenarios and scenario.scenario_id not in applicable_scenarios:
                continue
            fund_context = fund_contexts.get(str(anomaly.get("special_fund_program_id") or ""))
            if not profile_scenario_registry.supports_fund_context(scenario, fund_context):
                skipped_fund_type_count += 1
                continue
            trace_paths: list[tuple[dict, dict]] = []
            direct_paths = anomaly.get("direct_paths") or []
            if direct_paths:
                trace_paths.extend(({
                    "source_transaction": path.get("outflow") or {},
                    "paths": [path],
                }, path) for path in direct_paths)
            if not direct_paths or anomaly.get("continue_trace"):
                for transaction_id in anomaly.get("involved_transactions", []):
                    if transaction_id not in trace_cache:
                        trace_started = perf_counter()
                        trace_cache[transaction_id] = flow_service.trace_multi_level(
                            context.project_id, transaction_id, window_days=window_days,
                            max_depth=depth, direction="destination",
                        )
                        graph_trace_duration += perf_counter() - trace_started
                    trace = trace_cache[transaction_id]
                    if trace:
                        trace_paths.extend((trace, path) for path in trace.get("paths", []))
            for trace, path in trace_paths:
                outflow = path.get("outflow") or {}
                matched_accounts = {
                    target_accounts[number].get("id"): target_accounts[number]
                    for number in self._transaction_counterparty_numbers(outflow)
                    if number in target_accounts
                }
                # 两个字段指向不同主体时保留原始流水待核，不自动选边生成增强线索。
                if len(matched_accounts) != 1:
                    continue
                matched_account = next(iter(matched_accounts.values()))
                owner_id = matched_account.get("owner_entity_id")
                relationship = next(
                    (
                        item for item in profile.get("relationships", [])
                        if item.get("related_entity_id") == owner_id
                        and item.get("related_entity_type") == matched_account.get("owner_entity_type")
                    ),
                    None,
                )
                events = self._matching_events(
                    profile.get("duty_events", []), trace, path,
                    scenario=scenario, anomaly=anomaly, fund_context=fund_context,
                )
                explanation = explanation_service.build(
                    profile=profile, anomaly=anomaly, path=path,
                    duty_events=events, matched_relationship=relationship, scenario=scenario,
                    matched_account=matched_account,
                    fund_context=fund_context, authority_context=relevant_authorities,
                    resource_context=relevant_resources,
                )
                clues.append(self._build_clue(
                    context=context, snapshot_id=snapshot_id, profile=profile,
                    anomaly=anomaly, path=path, matched_account=matched_account,
                    owner=account_owners.get(owner_id), relationship=relationship,
                    authorities=relevant_authorities, resources=relevant_resources,
                    events=events, explanation=explanation, scenario=scenario,
                    fund_context=fund_context,
                ))
        merge_started = perf_counter()
        saved = clue_merge_service.save(clues, context.project_id, snapshot_id, context.main_subject_id)
        result_merge_duration = perf_counter() - merge_started
        return {
            "profile": profile,
            "scenario_ids": [scenario.scenario_id] if saved else [],
            "clues": saved,
            "clue_count": len(saved),
            "graph_depth": depth,
            "trace_window_days": window_days,
            "status": "COMPLETED",
            "reason": "" if saved else (
                "已关联的专项资金类型不适用于当前主体增强场景"
                if skipped_fund_type_count and skipped_fund_type_count == len(anomalies)
                else "未发现相关资金流向主要对象、关系人或明确控制账户的可解释路径"
            ),
            "skipped_fund_type_count": skipped_fund_type_count,
            "durations": {
                "graph_trace_duration": round(graph_trace_duration, 6),
                "result_merge_duration": round(result_merge_duration, 6),
            },
            "trace_cache_entries": len(trace_cache),
            "fact_source_counts": fact_source_counts,
        }

    @staticmethod
    def _transaction_counterparty_numbers(transaction: dict) -> set[str]:
        return {
            normalized
            for value in (
                transaction.get("counterparty_account"),
                transaction.get("counterparty_card_number"),
            )
            if (normalized := account_identity_service.normalize_number(value))
        }

    @staticmethod
    def _target_accounts(profile: dict, include_related_persons: bool = True) -> tuple[dict[str, dict], dict[str, dict]]:
        accounts: dict[str, dict] = {}
        allowed_person_owner_ids = {profile["person_id"]}
        allowed_company_owner_ids = set(profile.get("resolved_controlled_company_ids", profile.get("controlled_company_ids", [])))
        if include_related_persons:
            allowed_person_owner_ids.update(profile.get("related_person_ids", []))
        selected_accounts = [
            item for item in profile.get("controlled_accounts", [])
            if item.get("id") in profile.get("controlled_account_ids", [])
            or (
                item.get("ownership_time_status") != "expired"
                and
                item.get("owner_entity_type") == "person"
                and item.get("owner_entity_id") in allowed_person_owner_ids
            )
            or (
                item.get("ownership_time_status") != "expired"
                and
                item.get("owner_entity_type") == "company"
                and item.get("owner_entity_id") in allowed_company_owner_ids
            )
        ]
        person_owner_ids = {
            item.get("owner_entity_id") for item in selected_accounts
            if item.get("owner_entity_type") != "company" and item.get("owner_entity_id")
        }
        company_owner_ids = {
            item.get("owner_entity_id") for item in selected_accounts
            if item.get("owner_entity_type") == "company" and item.get("owner_entity_id")
        }
        owners: dict[str, dict] = {}
        if person_owner_ids:
            with get_sqlite_connection() as conn:
                rows = conn.execute(
                    f"SELECT id, person_name, verification_status FROM project_people WHERE id IN ({','.join('?' for _ in person_owner_ids)})",
                    tuple(person_owner_ids),
                ).fetchall()
            owners = {row["id"]: dict(row) for row in rows}
        if company_owner_ids:
            with get_sqlite_connection() as conn:
                rows = conn.execute(
                    f"SELECT id, company_name, verification_status FROM project_companies WHERE id IN ({','.join('?' for _ in company_owner_ids)})",
                    tuple(company_owner_ids),
                ).fetchall()
            owners.update({row["id"]: dict(row) | {"person_name": row["company_name"]} for row in rows})
        for item in selected_accounts:
            for value in (item.get("account_number"), item.get("card_number")):
                normalized = account_identity_service.normalize_number(value)
                if normalized:
                    accounts[normalized] = item
        return accounts, owners

    @classmethod
    def _matching_events(
        cls,
        events: list[dict],
        trace: dict,
        path: dict,
        *,
        scenario: ProfileScenario,
        anomaly: dict | None = None,
        fund_context: dict | None = None,
    ) -> list[dict]:
        dates = [
            parsed for parsed in (
                cls._date((trace.get("source_transaction") or {}).get("transaction_date")),
                cls._date((path.get("outflow") or {}).get("transaction_date")),
            ) if parsed
        ]
        transaction_ids = {
            str(item) for item in (
                list(path.get("transaction_ids") or [])
                + list((anomaly or {}).get("involved_transactions") or [])
            ) if item
        }
        context_project = cls._text((fund_context or {}).get("project_name"))
        context_contract = cls._text((fund_context or {}).get("contract_id"))
        context_organization_id = cls._text(
            (anomaly or {}).get("organization_id")
            or (fund_context or {}).get("organization_id")
        )
        context_counterparty_ids = {
            cls._text(item) for item in (
                (anomaly or {}).get("target_owner_entity_id"),
                (fund_context or {}).get("beneficiary_person_id"),
                (fund_context or {}).get("beneficiary_company_id"),
            ) if cls._text(item)
        }
        result = []
        for event in events:
            if event.get("verification_status") == "excluded":
                continue
            score = 0.0
            reasons: list[str] = []
            related_ids = {str(item) for item in event.get("related_transaction_ids", []) if item}
            explicit_transaction_match = bool(transaction_ids & related_ids)
            if explicit_transaction_match:
                score += 60.0
                reasons.append("履职事项明确关联了本线索中的流水")

            event_type_match = event.get("event_type") in scenario.authority_tags
            if event_type_match:
                score += 25.0
                reasons.append("履职事项类型与主要对象的相关职权一致")

            distance, occurs_in_period = cls._event_distance(event, dates)
            if occurs_in_period:
                score += 30.0
                reasons.append("资金发生在履职事项登记期间内")
            elif distance is not None and distance <= 7:
                score += 30.0
                reasons.append(f"履职事项与资金发生时间相差{distance}天")
            elif distance is not None and distance <= 30:
                score += 20.0
                reasons.append(f"履职事项与资金发生时间相差{distance}天")
            elif distance is not None and distance <= 90:
                score += 10.0
                reasons.append(f"履职事项与资金发生时间相差{distance}天")

            event_organization_id = cls._text(event.get("organization_id"))
            organization_match = bool(
                context_organization_id and event_organization_id
                and context_organization_id == event_organization_id
            )
            if organization_match:
                score += 35.0
                reasons.append("履职事项登记单位与本笔付款单位一致")

            event_counterparty_ids = {
                cls._text(item) for item in event.get("counterparty_ids", []) if cls._text(item)
            }
            counterparty_match = bool(context_counterparty_ids & event_counterparty_ids)
            if counterparty_match:
                score += 35.0
                reasons.append("履职事项登记对象包含本笔收款主体")

            event_project = cls._text(event.get("project_name"))
            if context_project and event_project and (
                context_project in event_project or event_project in context_project
            ):
                score += 25.0
                reasons.append("履职事项与专项资金登记的项目名称一致")

            event_contract = cls._text(event.get("contract_id"))
            if context_contract and event_contract and context_contract == event_contract:
                score += 35.0
                reasons.append("履职事项与专项资金登记的合同编号一致")

            has_context_link = (
                (distance is not None and distance <= 90)
                or bool(context_project and event_project)
                or bool(context_contract and event_contract)
            )
            if not explicit_transaction_match and not (event_type_match and has_context_link):
                continue
            if event.get("verification_status") == "pending":
                score *= 0.8
                reasons.append("该履职事项尚待人工核实，关联分已下调")
            if score >= 30.0:
                result.append({
                    **event,
                    "correlation_score": round(min(score, 100.0), 2),
                    "correlation_reasons": reasons,
                    "event_period_relation": (
                        "within_period" if occurs_in_period
                        else "near_period" if distance is not None and distance <= 90
                        else "outside_period" if distance is not None
                        else "unknown"
                    ),
                    "matched_scope": [
                        label for matched, label in (
                            (organization_match, "付款单位"),
                            (counterparty_match, "收款主体"),
                            (explicit_transaction_match, "明确关联流水"),
                        ) if matched
                    ],
                })
        return sorted(result, key=lambda item: (-item["correlation_score"], str(item.get("event_date") or "")))

    @classmethod
    def _event_distance(cls, event: dict, dates: list[date]) -> tuple[int | None, bool]:
        if not dates:
            return None, False
        start = cls._date(event.get("event_date"))
        end = cls._date(event.get("event_end_date")) or start
        if not start and not end:
            return None, False
        start = start or end
        end = end or start
        if start > end:
            start, end = end, start
        distances = []
        occurs_in_period = False
        for transaction_date in dates:
            if start <= transaction_date <= end:
                occurs_in_period = True
                distances.append(0)
            elif transaction_date < start:
                distances.append((start - transaction_date).days)
            else:
                distances.append((transaction_date - end).days)
        return min(distances, default=None), occurs_in_period

    def _build_clue(
        self, *, context: AnalysisContext, snapshot_id: str, profile: dict, anomaly: dict,
        path: dict, matched_account: dict, owner: dict | None, relationship: dict | None,
        authorities: list[dict], resources: list[dict], events: list[dict], explanation: dict,
        scenario: ProfileScenario, fund_context: dict | None,
    ) -> EnhancedClue:
        weights = settings_service.get().get("enhanced_score_weights", {})
        base = {"high": 70.0, "medium": 55.0, "low": 40.0}.get(anomaly.get("risk_level"), 40.0)
        authority_score = self._strongest_evidence_score(authorities)
        owner_id = matched_account.get("owner_entity_id")
        is_direct_control = (
            matched_account.get("id") in profile.get("controlled_account_ids", [])
            or owner_id == profile["person_id"]
            or owner_id in profile.get("controlled_company_ids", [])
        )
        if matched_account.get("id") in profile.get("controlled_account_ids", []):
            account_score = self._status_factor(matched_account.get("verification_status")) * 100.0
        elif matched_account.get("ownership_evidence"):
            account_score = self._strongest_evidence_score(matched_account["ownership_evidence"])
        else:
            account_score = self._evidence_item_score({
                "verification_status": matched_account.get("verification_status"),
                "time_status": "unknown",
            })
        if is_direct_control:
            relationship_score = account_score
        elif relationship:
            relationship_score = min(account_score, self._evidence_item_score(relationship))
        else:
            relationship_score = min(account_score, 40.0)
        event_score = max((float(item.get("correlation_score") or 0) for item in events), default=20.0)
        if authority_score < 70.0:
            explanation["missing_elements"].append("相关职权依据可信度不足或尚待人工核实")
        if relationship_score < 70.0:
            explanation["missing_elements"].append("收款账户归属或其与主要对象的关系依据仍需核实")
        explanation["missing_elements"] = list(dict.fromkeys(explanation["missing_elements"]))
        fund_completeness_value = anomaly.get("evidence_completeness_score")
        if fund_completeness_value is None:
            fund_completeness_value = (fund_context or {}).get("calculated_data_completeness")
        if fund_completeness_value is None:
            fund_completeness_value = (fund_context or {}).get("data_completeness")
        fund_completeness = self._normalized_percent(fund_completeness_value)
        source_coverage = self._source_coverage_score(
            authorities=authorities, resources=resources, relationship=relationship,
            matched_account=matched_account, events=events,
        )
        evidence_score = self._evidence_completeness_score(
            authority_score=authority_score,
            relationship_score=relationship_score,
            event_score=event_score,
            fund_completeness=fund_completeness,
            source_coverage=source_coverage,
            missing_count=len(explanation["missing_elements"]),
        )
        counter_penalty = min(len(explanation["counterevidence"]) * 8.0, 25.0)
        increment = min(
            float(weights.get("max_profile_increment", 30.0)),
            authority_score * float(weights.get("authority", 0.10))
            + relationship_score * float(weights.get("relationship", 0.08))
            + event_score * float(weights.get("event", 0.07)),
        )
        priority = max(0.0, min(100.0, base + increment - counter_penalty))
        transaction_ids = sorted(set((path.get("transaction_ids") or []) + (anomaly.get("involved_transactions") or [])))
        data_quality_score = self._transaction_data_quality(context.project_id, transaction_ids)
        quality_limitations = self._quality_limitations(
            evidence_score=evidence_score,
            data_quality_score=data_quality_score,
            evidence_threshold=weights.get("evidence_warning_threshold", 60.0),
            data_quality_threshold=weights.get("transaction_quality_warning_threshold", 70.0),
        )
        explanation["missing_elements"] = list(dict.fromkeys([
            *explanation["missing_elements"], *quality_limitations,
        ]))
        fingerprint_payload = {
            "project_id": context.project_id,
            "main_subject_id": context.main_subject_id,
            "scenario_id": scenario.scenario_id,
            "transactions": transaction_ids,
            "event_ids": sorted(item["id"] for item in events),
            "account_chain": path.get("account_chain", []),
        }
        fingerprint = hashlib.sha256(json.dumps(fingerprint_payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        clue_id = str(uuid5(NAMESPACE_URL, f"enhanced-clue:{snapshot_id}:{fingerprint}"))
        reasons = [scenario.authority_description, scenario.enhancement_reason]
        if resources:
            reasons.append("已确认其管理的资金或资源范围与本场景相符")
        if events:
            reasons.append("已通过关联流水、事项类型、日期、项目或合同核对到相关履职事项")
        related_entity = {
            "person_id": matched_account.get("owner_entity_id"),
            "person_name": (owner or {}).get("person_name") or matched_account.get("account_name"),
            "relationship": (relationship or {}).get("relation_type") or "本人或控制账户",
            "account_id": matched_account.get("id"),
            "verification_status": (relationship or {}).get("verification_status") or matched_account.get("verification_status"),
        }
        scores = {
            "flow_anomaly_score": round(float(
                anomaly.get("flow_anomaly_score")
                if anomaly.get("flow_anomaly_score") is not None
                else float(anomaly.get("confidence") or 0) * 100
            ), 2),
            "authority_relevance_score": authority_score,
            "event_correlation_score": event_score,
            "relationship_score": relationship_score,
            "concealment_score": 20.0 if path.get("level", 1) == 1 else min(100.0, path.get("level", 1) * 25.0),
            "network_score": min(100.0, path.get("level", 1) * 20.0),
            "legal_applicability_confidence": self._legal_applicability_score(profile, scenario),
            "fund_nature_confidence": round(float(
                anomaly.get("fund_nature_confidence")
                if anomaly.get("fund_nature_confidence") is not None
                else float(anomaly.get("confidence") or 0) * 100
            ), 2),
            "evidence_completeness_score": evidence_score,
            "data_quality_score": data_quality_score,
            "counterevidence_penalty": counter_penalty,
        }
        source_engine = anomaly.get("source_engine") or "LEGACY_SPECIAL_FUND_ENGINE"
        source_engines = [source_engine, "PROFILE_ENHANCED_ENGINE"]
        if not anomaly.get("direct_paths") or int(path.get("level") or 1) > 1:
            source_engines.append("GRAPH_ENGINE")
        source_rule_ids = anomaly.get("source_rule_ids") or [
            anomaly.get("legacy_rule_id"), *anomaly.get("linked_default_rule_ids", []),
        ]
        legacy_result_ids = [anomaly.get("legacy_result_id")] if anomaly.get("legacy_result_id") else []
        return EnhancedClue(
            id=clue_id, clue_fingerprint=fingerprint, project_id=context.project_id,
            analysis_config_snapshot_id=snapshot_id, main_subject_id=context.main_subject_id or "",
            subject_profile_id=profile["id"], subject_profile_version=profile["profile_version"],
            scenario_id=scenario.scenario_id, title=scenario.title,
            output_label=scenario.output_label, priority_score=round(priority, 2),
            existing_base_score=base, enhanced_score=round(increment, 2),
            source_engines=source_engines,
            source_rule_ids=sorted({str(item) for item in source_rule_ids if item}),
            legacy_result_ids=legacy_result_ids, enhancement_reasons=reasons,
            authority_context=[*authorities, *({**item, "context_type": "RESOURCE"} for item in resources)], fund_nature_context={
                "anomaly_id": anomaly["id"], "title": anomaly["title"],
                "context_status": anomaly["context_status"], "total_amount": str(anomaly.get("total_amount") or 0),
                "scenario_family": scenario.family,
                "fact_source_kind": anomaly.get("fact_source_kind"),
                "organization_id": anomaly.get("organization_id"),
                "organization_name": anomaly.get("organization_name"),
                "detector_thresholds": anomaly.get("detector_thresholds") or {},
                **({
                    "special_fund_program_id": fund_context.get("id"),
                    "special_fund_program_name": fund_context.get("fund_program_name"),
                    "fund_type": fund_context.get("fund_type"),
                    "fund_policy_id": fund_context.get("fund_policy_id"),
                    "beneficiary_qualification": fund_context.get("beneficiary_qualification"),
                    "contract_id": fund_context.get("contract_id"),
                } if fund_context else {}),
            }, duty_event_context=events, scores=scores, transactions=transaction_ids,
            fund_paths=[path], related_entities=[related_entity], related_events=[item["id"] for item in events],
            supporting_facts=explanation["supporting_facts"], counterevidence=explanation["counterevidence"],
            missing_elements=explanation["missing_elements"], normal_explanations=explanation["normal_explanations"],
        )

    @staticmethod
    def _date(value) -> date | None:
        if isinstance(value, date):
            return value
        try:
            return date.fromisoformat(str(value or "")[:10])
        except ValueError:
            return None

    @staticmethod
    def _text(value) -> str:
        return "".join(str(value or "").split()).casefold()

    @classmethod
    def _strongest_evidence_score(cls, items: list[dict]) -> float:
        return round(max((cls._evidence_item_score(item) for item in items), default=0.0), 2)

    @staticmethod
    def _normalized_percent(value) -> float:
        try:
            number = float(value or 0)
        except (TypeError, ValueError):
            return 0.0
        if 0 <= number <= 1:
            number *= 100
        return round(max(0.0, min(100.0, number)), 2)

    @classmethod
    def _evidence_completeness_score(
        cls, *, authority_score: float, relationship_score: float, event_score: float,
        fund_completeness: float, source_coverage: float, missing_count: int,
    ) -> float:
        weighted = (
            cls._normalized_percent(authority_score) * 0.20
            + cls._normalized_percent(relationship_score) * 0.20
            + cls._normalized_percent(event_score) * 0.20
            + cls._normalized_percent(fund_completeness) * 0.25
            + cls._normalized_percent(source_coverage) * 0.15
        )
        return round(max(0.0, min(100.0, weighted - min(max(int(missing_count), 0) * 3.0, 18.0))), 2)

    @staticmethod
    def _source_coverage_score(
        *, authorities: list[dict], resources: list[dict], relationship: dict | None,
        matched_account: dict, events: list[dict],
    ) -> float:
        checks: list[bool] = []
        checks.extend(bool(item.get("source_text") or item.get("source_id")) for item in authorities)
        checks.extend(bool(item.get("source_text") or item.get("source_id")) for item in resources)
        if relationship:
            checks.append(bool(relationship.get("source_text") or relationship.get("source_id")))
        ownership = matched_account.get("ownership_evidence") or []
        if ownership:
            checks.extend(bool(item.get("source_text") or item.get("source_id")) for item in ownership)
        else:
            checks.append(False)
        checks.extend(bool(item.get("source_document_ids") or item.get("source_text")) for item in events)
        return round(sum(1 for value in checks if value) / max(len(checks), 1) * 100.0, 2)

    @classmethod
    def _transaction_data_quality(cls, project_id: str, transaction_ids: list[str]) -> float:
        if not transaction_ids:
            return 0.0
        placeholders = ",".join("?" for _ in transaction_ids)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""SELECT transaction_id, extraction_confidence, verification_status,
                           account_number, transaction_date, income_amount, expense_amount,
                           counterparty_name, counterparty_account, source_file_id, source_row
                    FROM transactions
                    WHERE project_id = ? AND transaction_id IN ({placeholders})""",
                [project_id, *transaction_ids],
            ).fetchall()
        if not rows:
            return 0.0
        scores = []
        for row in rows:
            confidence = cls._normalized_percent(row[1])
            completeness_checks = (
                bool(row[3]), bool(row[4]), float(row[5] or 0) > 0 or float(row[6] or 0) > 0,
                bool(row[7] or row[8]), bool(row[9]), row[10] is not None,
            )
            completeness = sum(1 for value in completeness_checks if value) / len(completeness_checks) * 100.0
            status_score = {"auto_pass": 100.0, "reviewed": 100.0, "needs_review": 70.0}.get(str(row[2] or ""), 50.0)
            scores.append(confidence * 0.55 + completeness * 0.35 + status_score * 0.10)
        coverage = len(rows) / max(len(set(transaction_ids)), 1)
        return round(max(0.0, min(100.0, sum(scores) / len(scores) * coverage)), 2)

    @classmethod
    def _quality_limitations(
        cls, *, evidence_score: float, data_quality_score: float,
        evidence_threshold=60.0, data_quality_threshold=70.0,
    ) -> list[str]:
        evidence_limit = cls._normalized_percent(evidence_threshold)
        data_limit = cls._normalized_percent(data_quality_threshold)
        limitations = []
        if cls._normalized_percent(data_quality_score) < data_limit:
            limitations.append(
                f"原始流水质量不足（{cls._normalized_percent(data_quality_score):g}分），"
                "当前结果只能作为待核线索，需先核对原始文件和关键字段"
            )
        if cls._normalized_percent(evidence_score) < evidence_limit:
            limitations.append(
                f"材料覆盖不足（{cls._normalized_percent(evidence_score):g}分），"
                "当前结果不能作为确定性结论，需先补齐关键依据"
            )
        return limitations

    @classmethod
    def _evidence_item_score(cls, item: dict) -> float:
        status = str(item.get("verification_status") or "pending")
        confidence = item.get("confidence")
        if confidence is None:
            confidence = 1.0 if status == "verified" else 0.5
        try:
            normalized = max(0.0, min(float(confidence), 1.0))
        except (TypeError, ValueError):
            normalized = 0.0
        time_factor = 0.70 if item.get("time_status") == "unknown" else 1.0
        return round(normalized * cls._status_factor(status) * time_factor * 100.0, 2)

    @staticmethod
    def _status_factor(status) -> float:
        return {
            "verified": 1.0,
            "pending": 0.65,
            "system_inference": 0.50,
            "excluded": 0.0,
        }.get(str(status or "pending"), 0.50)

    @classmethod
    def _legal_applicability_score(cls, profile: dict, scenario: ProfileScenario) -> float:
        status = str(profile.get("public_duty_status") or "pending")
        base = (
            scenario.legal_applicability_score
            if status == "confirmed"
            else max(40.0, scenario.legal_applicability_score - 20.0)
        )
        confidence = profile.get("public_duty_confidence")
        if confidence is None:
            confidence = 1.0 if status == "confirmed" else 0.5
        try:
            normalized = max(0.0, min(float(confidence), 1.0))
        except (TypeError, ValueError):
            normalized = 0.0
        return round(base * normalized, 2)

    @staticmethod
    def _empty(profile: dict, reason: str) -> dict:
        return {
            "profile": profile, "scenario_ids": [], "clues": [], "clue_count": 0,
            "status": "INSUFFICIENT_DATA", "reason": reason,
            "durations": {"graph_trace_duration": 0.0, "result_merge_duration": 0.0},
            "trace_cache_entries": 0,
            "fact_source_counts": {},
        }


profile_enhancement_service = ProfileEnhancementService()
