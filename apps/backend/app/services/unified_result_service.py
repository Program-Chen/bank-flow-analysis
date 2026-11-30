from __future__ import annotations

import hashlib
import json

from app.services.clue_merge_service import clue_merge_service
from app.services.legacy_special_fund_adapter import legacy_special_fund_adapter
from app.services.risk_service import risk_service
from app.services.manual_counterevidence_service import manual_counterevidence_service


class UnifiedResultService:
    """只读合并视图。原始结果、分数和人工核查状态始终保留在各自表中。"""

    def list(self, project_id: str, summary: bool = False) -> list[dict]:
        from app.services.analysis_config_service import analysis_config_service
        snapshot_id = analysis_config_service.latest_completed_snapshot_id(project_id)
        result = self.project(
            risk_service.list_risks(project_id),
            legacy_special_fund_adapter.list_anomalies(project_id, snapshot_id),
            clue_merge_service.list(project_id, snapshot_id),
        )
        return [self._group_summary(item) for item in result] if summary else result

    def get(self, project_id: str, clue_id: str) -> dict | None:
        return next(
            (item for item in self.list(project_id) if str(item.get("id")) == str(clue_id)),
            None,
        )

    @classmethod
    def _group_summary(cls, item: dict) -> dict:
        transactions = cls._identifier_list(item.get("transactions"))
        accounts = cls._identifier_list(item.get("accounts"))
        sources = [
            {
                "source_type": source.get("source_type"),
                "id": source.get("id"),
            }
            for source in cls._as_list(item.get("sources"))
            if isinstance(source, dict)
        ]
        return {
            "id": item.get("id"),
            "title": item.get("title"),
            "primary_source_type": item.get("primary_source_type"),
            "priority_score": item.get("priority_score"),
            "original_priority_score": item.get("original_priority_score"),
            "manual_counterevidence_penalty": item.get("manual_counterevidence_penalty"),
            "risk_level": item.get("risk_level"),
            "confidence": item.get("confidence"),
            "review_status": item.get("review_status"),
            "source_count": item.get("source_count") or len(sources),
            "source_engines": cls._identifier_list(item.get("source_engines")),
            "quality_limited": item.get("quality_limited", False),
            "quality_warnings": cls._as_list(item.get("quality_warnings"))[:3],
            "transactions": [],
            "transaction_count": len(transactions),
            "accounts": [],
            "account_count": len(accounts),
            "counterparties": [],
            "why": cls._as_list(item.get("why"))[:3],
            "analysis_config_snapshot_ids": [],
            "sources": sources,
        }

    def project(self, risks: list[dict], anomalies: list[dict], enhanced: list[dict]) -> list[dict]:
        risks = self._as_list(risks)
        anomalies = self._as_list(anomalies)
        enhanced = self._as_list(enhanced)
        manual_penalty = manual_counterevidence_service.configured_penalty() if any(
            isinstance(item, dict) and item.get("review_status") == "explained" and item.get("review_conclusion")
            for items in (anomalies, enhanced) for item in items
        ) else 0.0
        sources = [
            *[self._risk_source(item) for item in risks if isinstance(item, dict)],
            *[self._special_fund_source(item, manual_penalty) for item in anomalies if isinstance(item, dict)],
            *[self._enhanced_source(item, manual_penalty) for item in enhanced if isinstance(item, dict)],
        ]
        parents = list(range(len(sources)))

        def find(index: int) -> int:
            while parents[index] != index:
                parents[index] = parents[parents[index]]
                index = parents[index]
            return index

        def union(left: int, right: int) -> None:
            left_root, right_root = find(left), find(right)
            if left_root != right_root:
                parents[right_root] = left_root

        for left, right in self._candidate_pairs(sources):
            if self._same_fact(sources[left], sources[right]):
                union(left, right)

        groups: dict[int, list[dict]] = {}
        for index, source in enumerate(sources):
            groups.setdefault(find(index), []).append(source)
        projected = [self._build_group(items) for items in groups.values()]
        return sorted(
            projected,
            key=lambda item: (item["review_status"] != "pending", -item["priority_score"], item["title"]),
        )

    @classmethod
    def _candidate_pairs(cls, sources: list[dict]) -> list[tuple[int, int]]:
        """先按证据和明确关联编号缩小候选范围，避免对无关线索做全量两两比较。"""
        pairs: set[tuple[int, int]] = set()
        transaction_index: dict[str, list[int]] = {}
        default_by_id: dict[str, list[int]] = {}
        special_by_id: dict[str, list[int]] = {}
        special_by_legacy_id: dict[str, list[int]] = {}

        for index, source in enumerate(sources):
            for transaction_id in source["transactions"]:
                transaction_index.setdefault(transaction_id, []).append(index)
            source_id = source["id"]
            if source["source_type"] == "default":
                default_by_id.setdefault(source_id, []).append(index)
            elif source["source_type"] == "special_fund":
                special_by_id.setdefault(source_id, []).append(index)
                legacy_result_id = source["legacy_result_id"]
                if legacy_result_id is not None:
                    special_by_legacy_id.setdefault(str(legacy_result_id), []).append(index)

        for indexes in transaction_index.values():
            for position, left in enumerate(indexes):
                for right in indexes[position + 1:]:
                    if sources[left]["source_type"] != sources[right]["source_type"]:
                        pairs.add((min(left, right), max(left, right)))

        for index, source in enumerate(sources):
            if source["source_type"] == "special_fund" and source["legacy_result_id"] is not None:
                for default_index in default_by_id.get(str(source["legacy_result_id"]), []):
                    pairs.add((min(index, default_index), max(index, default_index)))
            if source["source_type"] != "enhanced":
                continue
            for legacy_result_id in source["legacy_result_ids"]:
                for special_index in (
                    special_by_id.get(legacy_result_id, [])
                    + special_by_legacy_id.get(legacy_result_id, [])
                ):
                    pairs.add((min(index, special_index), max(index, special_index)))

        return sorted(pairs)

    @classmethod
    def _same_fact(cls, left: dict, right: dict) -> bool:
        if left["source_type"] == right["source_type"]:
            return False
        left_transactions, right_transactions = set(left["transactions"]), set(right["transactions"])
        intersection = left_transactions & right_transactions
        overlap = cls._overlap(left_transactions, right_transactions)

        enhanced, other = (left, right) if left["source_type"] == "enhanced" else (right, left)
        if enhanced["source_type"] == "enhanced":
            if other["source_type"] == "default" and other["rule_code"] in enhanced["source_rule_ids"] and intersection:
                return True
            if other["source_type"] == "special_fund" and (
                other["id"] in enhanced["legacy_result_ids"]
                or (
                    other["legacy_result_id"] is not None
                    and other["legacy_result_id"] in enhanced["legacy_result_ids"]
                )
            ):
                return True

        special, other = (left, right) if left["source_type"] == "special_fund" else (right, left)
        if special["source_type"] == "special_fund" and other["source_type"] == "default":
            if special["legacy_result_id"] == other["id"]:
                return True
            if (
                other["id"] in special["linked_default_rule_ids"]
                or other["rule_code"] in special["linked_default_rule_ids"]
            ) and intersection:
                return True

        if not intersection:
            return False
        same_transactions = left_transactions == right_transactions
        enough_shared_evidence = same_transactions or (len(intersection) >= 2 and overlap >= 0.8)
        if not enough_shared_evidence:
            return False
        left_accounts, right_accounts = set(left["accounts"]), set(right["accounts"])
        return not left_accounts or not right_accounts or bool(left_accounts & right_accounts)

    @staticmethod
    def _overlap(left: set[str], right: set[str]) -> float:
        if not left or not right:
            return 0.0
        return len(left & right) / min(len(left), len(right))

    def _build_group(self, sources: list[dict]) -> dict:
        primary = max(sources, key=lambda item: (item["source_rank"], item["priority_score"]))
        transactions = self._merge_values(*(item["transactions"] for item in sources))
        accounts = self._merge_values(*(item["accounts"] for item in sources))
        counterparties = self._merge_values(*(item["counterparties"] for item in sources))
        source_engines = self._merge_values(*(item["source_engines"] for item in sources))
        quality_warnings = self._merge_values(*(item["quality_warnings"] for item in sources))
        data_quality_scores = [
            item["data_quality_score"] for item in sources if item["data_quality_score"] is not None
        ]
        evidence_scores = [
            item["evidence_completeness_score"]
            for item in sources if item["evidence_completeness_score"] is not None
        ]
        statuses = [item["review_status"] for item in sources]
        fingerprint_payload = {
            "sources": sorted(f"{item['source_type']}:{item['id']}" for item in sources),
            "transactions": sorted(transactions),
        }
        fingerprint = hashlib.sha256(
            json.dumps(fingerprint_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return {
            "id": fingerprint,
            "title": primary["title"],
            "primary_source_type": primary["source_type"],
            "priority_score": max(item["priority_score"] for item in sources),
            "original_priority_score": max(item["original_priority_score"] for item in sources),
            "manual_counterevidence_penalty": max(item["manual_counterevidence_penalty"] for item in sources),
            "manual_counterevidence": self._merge_values(*(item["manual_counterevidence"] for item in sources)),
            "risk_level": primary["risk_level"],
            "confidence": max(item["confidence"] for item in sources),
            "review_status": self._aggregate_status(statuses),
            "source_count": len(sources),
            "source_engines": source_engines,
            "quality_limited": bool(quality_warnings),
            "quality_warnings": quality_warnings,
            "data_quality_score": min(data_quality_scores) if data_quality_scores else None,
            "evidence_completeness_score": min(evidence_scores) if evidence_scores else None,
            "transactions": transactions,
            "accounts": accounts,
            "counterparties": counterparties,
            "why": self._merge_values(*(item["why"] for item in sources)),
            "analysis_config_snapshot_ids": self._merge_values(
                *([item["analysis_config_snapshot_id"]] if item["analysis_config_snapshot_id"] else [] for item in sources)
            ),
            "sources": [{key: item[key] for key in (
                "source_type", "id", "title", "priority_score", "original_priority_score",
                "manual_counterevidence_penalty", "manual_counterevidence", "risk_level", "confidence",
                "review_status", "review_conclusion", "analysis_config_snapshot_id",
                "rule_code", "source_engines", "transactions", "accounts", "counterparties", "why",
                "data_quality_score", "evidence_completeness_score", "quality_warnings", "missing_elements",
            )} for item in sources],
        }

    @staticmethod
    def _aggregate_status(statuses: list[str]) -> str:
        normalized = ["confirmed" if value == "reviewed" else value for value in statuses]
        if "pending" in normalized:
            return "pending"
        if normalized and all(value == "excluded" for value in normalized):
            return "excluded"
        if normalized and all(value == "explained" for value in normalized):
            return "explained"
        if "confirmed" in normalized and len(set(normalized)) == 1:
            return "confirmed"
        return "partially_reviewed"

    @staticmethod
    def _merge_values(*collections) -> list:
        merged = []
        seen = set()
        for collection in collections:
            for value in UnifiedResultService._as_list(collection):
                key = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
                if key in seen:
                    continue
                seen.add(key)
                merged.append(value)
        return merged

    @staticmethod
    def _as_list(value) -> list:
        if value is None or value == "":
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, (tuple, set)):
            return list(value)
        return [value]

    @staticmethod
    def _as_float(value, default: float = 0.0) -> float:
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return default

    @classmethod
    def _identifier_list(cls, value) -> list[str]:
        identifiers = []
        for item in cls._as_list(value):
            if item is None or item == "":
                continue
            if isinstance(item, (dict, list, tuple, set)):
                identifiers.append(json.dumps(item, ensure_ascii=False, sort_keys=True, default=str))
            else:
                identifiers.append(str(item))
        return identifiers

    @classmethod
    def _risk_source(cls, item: dict) -> dict:
        confidence = cls._as_float(item.get("confidence"))
        priority_score = confidence * 100
        calculation_detail = item.get("calculation_detail")
        if not isinstance(calculation_detail, dict):
            calculation_detail = {}
        source_id = str(item.get("id") or "unknown-default-result")
        rule_code = item.get("rule_code")
        rule_code = str(rule_code) if rule_code is not None else None
        return {
            "source_type": "default", "source_rank": 1, "id": source_id,
            "title": item.get("rule_name") or "默认规则线索", "priority_score": priority_score,
            "original_priority_score": priority_score, "manual_counterevidence_penalty": 0.0,
            "manual_counterevidence": [],
            "risk_level": item.get("risk_level") or "low", "confidence": confidence,
            "review_status": item.get("review_status") or "pending", "review_conclusion": item.get("review_conclusion"),
            "transactions": cls._identifier_list(item.get("involved_transactions")),
            "accounts": cls._identifier_list(item.get("involved_accounts")),
            "counterparties": cls._identifier_list(item.get("involved_counterparties")),
            "source_engines": [item.get("source_engine") or "EXISTING_DEFAULT_ENGINE"],
            "rule_code": rule_code, "source_rule_ids": [], "legacy_result_ids": [],
            "legacy_result_id": None, "linked_default_rule_ids": [], "analysis_config_snapshot_id": None,
            "why": [str(calculation_detail.get("trigger") or "达到默认规则核查条件")],
            "data_quality_score": None, "evidence_completeness_score": None,
            "quality_warnings": [], "missing_elements": [],
        }

    @classmethod
    def _special_fund_source(cls, item: dict, manual_penalty: float | None = None) -> dict:
        confidence = cls._as_float(item.get("confidence"))
        scored = manual_counterevidence_service.enrich(dict(item), confidence * 100, penalty=manual_penalty)
        source_id = str(item.get("id") or "unknown-special-fund-result")
        legacy_result_id = item.get("legacy_result_id")
        legacy_result_id = str(legacy_result_id) if legacy_result_id is not None else None
        legacy_rule_id = item.get("legacy_rule_id")
        legacy_rule_id = str(legacy_rule_id) if legacy_rule_id is not None else None
        evidence_score = cls._optional_score(item.get("evidence_completeness_score"))
        missing_elements = [str(value) for value in cls._as_list(item.get("missing_elements"))]
        quality_warnings = [value for value in missing_elements if cls._is_quality_warning(value)]
        if evidence_score is not None and evidence_score < 60 and not quality_warnings:
            quality_warnings.append("专项资金背景材料覆盖不足，需先补齐关键依据")
        return {
            "source_type": "special_fund", "source_rank": 2, "id": source_id,
            "title": item.get("title") or "专项资金异常事实", "priority_score": scored["adjusted_priority_score"],
            "original_priority_score": scored["original_priority_score"],
            "manual_counterevidence_penalty": scored["manual_counterevidence_penalty"],
            "manual_counterevidence": scored["manual_counterevidence"],
            "risk_level": item.get("risk_level") or "medium", "confidence": confidence,
            "review_status": item.get("review_status") or "pending", "review_conclusion": item.get("review_conclusion"),
            "transactions": cls._identifier_list(item.get("involved_transactions")),
            "accounts": cls._identifier_list(item.get("involved_accounts")),
            "counterparties": cls._identifier_list(item.get("involved_counterparties")),
            "source_engines": [item.get("source_engine") or "LEGACY_SPECIAL_FUND_ENGINE"],
            "rule_code": legacy_rule_id, "source_rule_ids": [], "legacy_result_ids": [],
            "legacy_result_id": legacy_result_id,
            "linked_default_rule_ids": cls._identifier_list(item.get("linked_default_rule_ids")),
            "analysis_config_snapshot_id": item.get("analysis_config_snapshot_id"),
            "why": [str(item.get("description") or "检测到专项资金流转事实")],
            "data_quality_score": None, "evidence_completeness_score": evidence_score,
            "quality_warnings": quality_warnings, "missing_elements": missing_elements,
        }

    @classmethod
    def _enhanced_source(cls, item: dict, manual_penalty: float | None = None) -> dict:
        raw_confidence = cls._as_float(item.get("legal_applicability_confidence"))
        scored = manual_counterevidence_service.enrich(dict(item), item.get("priority_score"), penalty=manual_penalty)
        priority_score = scored["adjusted_priority_score"]
        source_id = str(item.get("id") or "unknown-enhanced-result")
        data_quality_score = cls._optional_score(item.get("data_quality_score"))
        evidence_score = cls._optional_score(item.get("evidence_completeness_score"))
        missing_elements = [str(value) for value in cls._as_list(item.get("missing_elements"))]
        quality_warnings = [value for value in missing_elements if cls._is_quality_warning(value)]
        if data_quality_score is not None and data_quality_score < 70 and not any("原始流水质量" in value for value in quality_warnings):
            quality_warnings.append("原始流水质量不足，只能作为待核线索")
        if evidence_score is not None and evidence_score < 60 and not any("材料覆盖" in value for value in quality_warnings):
            quality_warnings.append("材料覆盖不足，不能作为确定性结论")
        return {
            "source_type": "enhanced", "source_rank": 3, "id": source_id,
            "title": item.get("output_label") or item.get("title") or "主体增强重点线索",
            "priority_score": priority_score,
            "original_priority_score": scored["original_priority_score"],
            "manual_counterevidence_penalty": scored["manual_counterevidence_penalty"],
            "manual_counterevidence": scored["manual_counterevidence"],
            "risk_level": "high" if scored["original_priority_score"] >= 70 else "medium",
            "confidence": raw_confidence / 100 if raw_confidence > 1 else raw_confidence,
            "review_status": item.get("review_status") or "pending", "review_conclusion": item.get("review_conclusion"),
            "transactions": cls._identifier_list(item.get("transactions")), "accounts": [], "counterparties": [],
            "source_engines": cls._identifier_list(item.get("source_engines")) or ["PROFILE_ENHANCED_ENGINE"],
            "rule_code": None, "source_rule_ids": cls._identifier_list(item.get("source_rule_ids")),
            "legacy_result_ids": cls._identifier_list(item.get("legacy_result_ids")), "legacy_result_id": None,
            "linked_default_rule_ids": [], "analysis_config_snapshot_id": item.get("analysis_config_snapshot_id"),
            "why": cls._as_list(item.get("enhancement_reasons")) or ["主体身份、职权、关系和资金路径共同命中"],
            "data_quality_score": data_quality_score, "evidence_completeness_score": evidence_score,
            "quality_warnings": quality_warnings, "missing_elements": missing_elements,
        }

    @classmethod
    def _optional_score(cls, value) -> float | None:
        if value is None or value == "":
            return None
        return max(0.0, min(100.0, cls._as_float(value)))

    @staticmethod
    def _is_quality_warning(value: str) -> bool:
        return any(marker in value for marker in ("原始流水质量", "材料覆盖不足", "只能作为待核线索", "不能作为确定性结论"))


unified_result_service = UnifiedResultService()
