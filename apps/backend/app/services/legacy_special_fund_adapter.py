import json
import hashlib
from collections import defaultdict
from dataclasses import replace
from uuid import NAMESPACE_URL, uuid5

from app.db.duckdb import get_duckdb_connection
from app.models.analysis import AnalysisContext
from app.models.special_fund import LegacySpecialFundInput, LegacySpecialFundResult, SpecialFundAnomaly
from app.services.public_fund_service import public_fund_service
from app.services.log_service import write_operation_log
from app.services.manual_counterevidence_service import manual_counterevidence_service
from app.services.special_fund_evidence_service import special_fund_evidence_service


LEGACY_RULE_ID = "PUBLIC_COLLECTIVE_FUND_ATTENTION"
LEGACY_ALGORITHM_VERSION = "embedded-public-fund-v1"
SCENARIO_ID = "SPECIAL_FUND_CONTEXT_ATTENTION"
LINKABLE_DEFAULT_RULES = {
    "QUICK_IN_OUT",
    "SCATTER_IN_CONCENTRATED_OUT",
    "RETURN_FLOW",
    "RAPID_ZERO_BALANCE",
    "SAME_DAY_CASH_IN_OUT",
    "BATCH_DISBURSEMENT",
    "FAN_IN_OUT",
}


class LegacySpecialFundAdapter:
    """把现有专项/集体资金关注规则转换成统一异常事实，不重复执行旧规则。"""

    @staticmethod
    def _as_list(value) -> list:
        if value is None or value == "":
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, (tuple, set)):
            return list(value)
        return [value]

    @classmethod
    def _identifier_list(cls, value) -> list[str]:
        result = []
        for item in cls._as_list(value):
            if item is None or item == "":
                continue
            if isinstance(item, (dict, list, tuple, set)):
                result.append(json.dumps(item, ensure_ascii=False, sort_keys=True, default=str))
            else:
                result.append(str(item))
        return result

    @staticmethod
    def _as_dict(value) -> dict:
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _as_float(value, default: float = 0.0) -> float:
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _as_int(value, default: int = 0) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def build_legacy_input(
        self,
        analysis_context: AnalysisContext,
        analysis_config_snapshot_id: str | None = None,
    ) -> LegacySpecialFundInput:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                SELECT id, rule_code, rule_name, risk_level, confidence,
                       involved_accounts_json, involved_counterparties_json,
                       involved_transactions_json, rule_params_json,
                       calculation_detail_json
                FROM risk_clues
                WHERE project_id = ?
                  AND review_status != 'excluded'
                  AND (rule_code = ? OR rule_code IN (
                      'QUICK_IN_OUT', 'SCATTER_IN_CONCENTRATED_OUT', 'RETURN_FLOW',
                      'RAPID_ZERO_BALANCE', 'SAME_DAY_CASH_IN_OUT',
                      'BATCH_DISBURSEMENT', 'FAN_IN_OUT'
                  ))
                ORDER BY created_at, id
                """,
                [analysis_context.project_id, LEGACY_RULE_ID],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        parsed = [self._deserialize_row(dict(zip(columns, row))) for row in rows]
        linked_by_account: dict[str, set[str]] = defaultdict(set)
        for row in parsed:
            if row["rule_code"] not in LINKABLE_DEFAULT_RULES:
                continue
            for account in row["involved_accounts"]:
                linked_by_account[account].add(row["rule_code"])
        context_options = dict(analysis_context.enhancement_options)
        if analysis_config_snapshot_id:
            context_options["analysis_config_snapshot_id"] = analysis_config_snapshot_id
        context = AnalysisContext(
            project_id=analysis_context.project_id,
            analysis_mode=analysis_context.analysis_mode,
            main_subject_id=analysis_context.main_subject_id,
            scenario_scope=analysis_context.scenario_scope,
            enable_special_fund_context=analysis_context.enable_special_fund_context,
            enhancement_options=context_options,
            compatibility_source=analysis_context.compatibility_source,
        )
        return LegacySpecialFundInput(
            analysis_context=context,
            legacy_rows=[row for row in parsed if row["rule_code"] == LEGACY_RULE_ID],
            linked_rules_by_account={key: sorted(value) for key, value in linked_by_account.items()},
        )

    def run_legacy_analysis(
        self,
        legacy_input: LegacySpecialFundInput,
    ) -> list[LegacySpecialFundResult]:
        thresholds = {
            "explicit_phrase_min_amount": public_fund_service.MIN_EXPLICIT_AMOUNT,
            "government_entity_min_amount": public_fund_service.MIN_ENTITY_AMOUNT,
            "explicit_phrases": list(public_fund_service.EXPLICIT_PHRASES),
            "government_entities": list(public_fund_service.GOVERNMENT_ENTITIES),
        }
        results = []
        snapshot_id = legacy_input.analysis_context.enhancement_options.get("analysis_config_snapshot_id")
        for row in legacy_input.legacy_rows:
            linked = {
                rule_id
                for account in row["involved_accounts"]
                for rule_id in legacy_input.linked_rules_by_account.get(account, [])
            }
            results.append(
                LegacySpecialFundResult(
                    project_id=legacy_input.analysis_context.project_id,
                    analysis_config_snapshot_id=snapshot_id,
                    legacy_result_id=row["id"],
                    legacy_rule_id=row["rule_code"],
                    legacy_rule_name=row["rule_name"],
                    risk_level=row["risk_level"],
                    confidence=self._as_float(row["confidence"]),
                    involved_accounts=self._identifier_list(row["involved_accounts"]),
                    involved_counterparties=self._identifier_list(row["involved_counterparties"]),
                    involved_transactions=self._identifier_list(row["involved_transactions"]),
                    legacy_thresholds={**thresholds, "legacy_rule_params": self._as_dict(row["rule_params"])},
                    calculation_detail=self._as_dict(row["calculation_detail"]),
                    linked_default_rule_ids=sorted(linked),
                )
            )
        return results

    def convert_result(
        self,
        legacy_result: LegacySpecialFundResult,
    ) -> SpecialFundAnomaly:
        detail = self._as_dict(legacy_result.calculation_detail)
        involved_accounts = self._identifier_list(legacy_result.involved_accounts)
        involved_counterparties = self._identifier_list(legacy_result.involved_counterparties)
        involved_transactions = self._identifier_list(legacy_result.involved_transactions)
        total_amount = self._as_float(detail.get("total_amount"))
        transaction_count = self._as_int(
            detail.get("transaction_count"), len(involved_transactions)
        )
        if transaction_count <= 0:
            transaction_count = len(involved_transactions)
        matched = self._identifier_list(detail.get("matched_keywords"))
        linked_rule_ids = self._identifier_list(legacy_result.linked_default_rule_ids)
        linked_text = "、".join(linked_rule_ids)
        description = (
            f"识别到{transaction_count}笔带有明确专项或集体资金信息的入账，合计{total_amount:.2f}元。"
            "该结果只说明资金性质和需要核对的范围，不代表交易违法或异常。"
        )
        if linked_text:
            description += f"同一账户还命中默认分析规则：{linked_text}，需结合原始流水判断是否与该笔资金有关。"
        supporting_facts = [
            {
                "fact_type": "SPECIAL_FUND_TEXT_MATCH",
                "description": f"交易文本命中：{'、'.join(matched) if matched else '专项或集体资金信息'}",
                "transaction_ids": involved_transactions,
            },
            {
                "fact_type": "LEGACY_RULE_RESULT",
                "description": detail.get("trigger") or legacy_result.legacy_rule_name,
                "legacy_result_id": legacy_result.legacy_result_id,
            },
        ]
        if linked_rule_ids:
            supporting_facts.append({
                "fact_type": "LINKED_DEFAULT_RULES",
                "description": "同账户存在其他资金行为提示，但尚未确认与专项资金属于同一条资金链",
                "rule_ids": linked_rule_ids,
            })
        anomaly_id = str(uuid5(
            NAMESPACE_URL,
            f"special-fund:{legacy_result.project_id}:{legacy_result.analysis_config_snapshot_id}:{legacy_result.legacy_result_id}",
        ))
        return SpecialFundAnomaly(
            id=anomaly_id,
            project_id=legacy_result.project_id,
            analysis_config_snapshot_id=legacy_result.analysis_config_snapshot_id,
            legacy_result_id=legacy_result.legacy_result_id,
            legacy_rule_id=legacy_result.legacy_rule_id,
            legacy_rule_name=legacy_result.legacy_rule_name,
            legacy_algorithm_version=LEGACY_ALGORITHM_VERSION,
            scenario_id=SCENARIO_ID,
            anomaly_type="SPECIAL_FUND_CONTEXT_IDENTIFIED",
            title="专项/集体资金信息待核对",
            description=description,
            risk_level=legacy_result.risk_level,
            confidence=legacy_result.confidence,
            total_amount=total_amount,
            transaction_count=transaction_count,
            involved_accounts=involved_accounts,
            involved_counterparties=involved_counterparties,
            involved_transactions=involved_transactions,
            linked_default_rule_ids=linked_rule_ids,
            legacy_thresholds=self._as_dict(legacy_result.legacy_thresholds),
            supporting_facts=supporting_facts,
            raw_legacy_result={
                "legacy_result_id": legacy_result.legacy_result_id,
                "legacy_rule_id": legacy_result.legacy_rule_id,
                "calculation_detail": legacy_result.calculation_detail,
            },
        )

    def run(
        self,
        analysis_context: AnalysisContext,
        analysis_config_snapshot_id: str | None = None,
    ) -> list[SpecialFundAnomaly]:
        legacy_input = self.build_legacy_input(analysis_context, analysis_config_snapshot_id)
        legacy_results = self.run_legacy_analysis(legacy_input)
        base_anomalies = [self.convert_result(item) for item in legacy_results]
        from app.services.special_fund_context_matcher import special_fund_context_matcher
        base_anomalies = [
            special_fund_context_matcher.apply(analysis_context.project_id, item)
            for item in base_anomalies
        ]
        anomalies = list(base_anomalies)
        from app.services.special_fund_detail_detector import special_fund_detail_detector
        detail_anomalies = special_fund_detail_detector.run(
            analysis_context.project_id,
            analysis_config_snapshot_id,
            base_anomalies,
        )
        matched_bases = {
            str(item.legacy_result_id): item
            for item in base_anomalies
            if item.special_fund_program_id
        }
        anomalies.extend([
            self._match_detail_context(
                analysis_context.project_id,
                item,
                matched_bases,
                special_fund_context_matcher,
            )
            for item in detail_anomalies
        ])
        from app.services.special_fund_context_service import special_fund_context_service
        contexts = {
            str(item["id"]): item for item in special_fund_context_service.list(analysis_context.project_id)
        }
        anomalies = [
            replace(
                item,
                context_status=special_fund_context_service.item_status(
                    contexts.get(str(item.special_fund_program_id or ""))
                ),
            )
            for item in anomalies
        ]
        self._save(anomalies, analysis_context.project_id, analysis_config_snapshot_id)
        return anomalies

    @classmethod
    def _match_detail_context(cls, project_id, anomaly, matched_bases, matcher):
        detail = cls._as_dict(anomaly.raw_legacy_result)
        source_ids = cls._identifier_list(detail.get("base_legacy_result_id"))
        source_ids.extend(cls._identifier_list(detail.get("legacy_result_ids")))
        inherited = [matched_bases[item] for item in dict.fromkeys(source_ids) if item in matched_bases]
        program_ids = {item.special_fund_program_id for item in inherited if item.special_fund_program_id}
        if inherited and len(program_ids) == 1:
            source = inherited[0]
            return replace(
                anomaly,
                special_fund_program_id=source.special_fund_program_id,
                special_fund_program_name=source.special_fund_program_name,
                fund_context_confidence=source.fund_context_confidence,
                fund_context_reasons=[
                    "该后续资金事实由已匹配专项项目的起始入账继续追踪得出",
                    *source.fund_context_reasons,
                ],
            )
        # 没有明确起始项目或者多个起始项目相互冲突时，才按当前事实谨慎匹配。
        return matcher.apply(project_id, anomaly)

    def list_anomalies(
        self,
        project_id: str,
        analysis_config_snapshot_id: str | None = None,
        summary: bool = False,
    ) -> list[dict]:
        if analysis_config_snapshot_id:
            where_snapshot = " AND analysis_config_snapshot_id = ?"
            params = [project_id, analysis_config_snapshot_id]
        else:
            from app.services.analysis_config_service import analysis_config_service
            latest_snapshot_id = analysis_config_service.latest_completed_snapshot_id(project_id)
            if latest_snapshot_id:
                # 以最近完成的分析快照为准。该快照为零条时必须返回空，不能回退显示旧线索。
                where_snapshot = " AND analysis_config_snapshot_id = ?"
                params = [project_id, latest_snapshot_id]
            else:
                # 迁移前历史项目可能没有分析快照表记录，继续按旧结果表的最近批次兼容读取。
                where_snapshot = """
                    AND analysis_config_snapshot_id IS NOT DISTINCT FROM (
                        SELECT analysis_config_snapshot_id
                        FROM special_fund_anomalies
                        WHERE project_id = ?
                        ORDER BY created_at DESC, id DESC
                        LIMIT 1
                    )
                """
                params = [project_id, project_id]
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM special_fund_anomalies
                WHERE project_id = ?{where_snapshot}
                ORDER BY created_at DESC, id
                """,
                params,
            ).fetchall()
            columns = [item[0] for item in conn.description]
        penalty = manual_counterevidence_service.configured_penalty()
        contexts = special_fund_evidence_service.context_map(project_id)
        items = []
        for row in rows:
            item = self._deserialize_anomaly(dict(zip(columns, row)), penalty)
            context_id = item.get("special_fund_program_id")
            items.append(special_fund_evidence_service.enrich(
                item, contexts.get(str(context_id)) if context_id else None
            ))
        result = sorted(items, key=lambda item: -self._as_float(item.get("adjusted_priority_score")))
        return [self._anomaly_summary(item) for item in result] if summary else result

    def get_anomaly(self, project_id: str, anomaly_id: str) -> dict | None:
        return next(
            (
                item for item in self.list_anomalies(project_id)
                if str(item.get("id")) == str(anomaly_id)
            ),
            None,
        )

    @classmethod
    def _anomaly_summary(cls, item: dict) -> dict:
        transactions = cls._identifier_list(item.get("involved_transactions"))
        return {
            "id": item.get("id"),
            "project_id": item.get("project_id"),
            "analysis_config_snapshot_id": item.get("analysis_config_snapshot_id"),
            "legacy_result_id": item.get("legacy_result_id"),
            "legacy_rule_id": item.get("legacy_rule_id"),
            "legacy_rule_name": item.get("legacy_rule_name"),
            "legacy_algorithm_version": item.get("legacy_algorithm_version"),
            "scenario_id": item.get("scenario_id"),
            "anomaly_type": item.get("anomaly_type"),
            "title": item.get("title"),
            "description": item.get("description"),
            "risk_level": item.get("risk_level"),
            "confidence": item.get("confidence"),
            "total_amount": item.get("total_amount"),
            "transaction_count": item.get("transaction_count") or len(transactions),
            "involved_accounts": cls._identifier_list(item.get("involved_accounts")),
            "involved_counterparties": cls._identifier_list(item.get("involved_counterparties")),
            "involved_transactions": [],
            "involved_transaction_count": len(transactions),
            "source_engine": item.get("source_engine"),
            "review_status": item.get("review_status"),
            "review_conclusion": item.get("review_conclusion"),
            "original_priority_score": item.get("original_priority_score"),
            "review_priority_score": item.get("review_priority_score"),
            "adjusted_priority_score": item.get("adjusted_priority_score"),
            "manual_counterevidence_penalty": item.get("manual_counterevidence_penalty"),
            "special_fund_program_id": item.get("special_fund_program_id"),
            "special_fund_program_name": item.get("special_fund_program_name"),
            "fund_context_confidence": item.get("fund_context_confidence"),
            "created_at": item.get("created_at"),
        }

    @classmethod
    def _save(
        cls,
        anomalies: list[SpecialFundAnomaly],
        project_id: str,
        analysis_config_snapshot_id: str | None,
    ) -> None:
        with get_duckdb_connection() as conn:
            review_states = cls._load_review_states(conn, project_id)
            if analysis_config_snapshot_id:
                conn.execute(
                    "DELETE FROM special_fund_anomalies WHERE project_id = ? AND analysis_config_snapshot_id = ?",
                    [project_id, analysis_config_snapshot_id],
                )
            for item in anomalies:
                previous = review_states.get(cls._review_fingerprint(item))
                review_status = previous["review_status"] if previous else item.review_status
                review_conclusion = previous["review_conclusion"] if previous else item.review_conclusion
                conn.execute(
                    """
                    INSERT INTO special_fund_anomalies (
                        id, project_id, analysis_config_snapshot_id, legacy_result_id,
                        legacy_rule_id, legacy_rule_name, legacy_algorithm_version,
                        scenario_id, anomaly_type, title, description, risk_level,
                        confidence, total_amount, transaction_count, involved_accounts_json,
                        involved_counterparties_json, involved_transactions_json,
                        linked_default_rule_ids_json, legacy_thresholds_json,
                        supporting_facts_json, raw_legacy_result_json, context_status,
                        result_origin, source_engine, review_status, review_conclusion,
                        special_fund_program_id, special_fund_program_name,
                        fund_context_confidence, fund_context_reasons_json,
                        created_at, updated_at
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                    )
                    """,
                    [
                        item.id, item.project_id, item.analysis_config_snapshot_id,
                        item.legacy_result_id, item.legacy_rule_id, item.legacy_rule_name,
                        item.legacy_algorithm_version, item.scenario_id, item.anomaly_type,
                        item.title, item.description, item.risk_level, item.confidence,
                        item.total_amount, item.transaction_count,
                        json.dumps(item.involved_accounts, ensure_ascii=False, default=str),
                        json.dumps(item.involved_counterparties, ensure_ascii=False, default=str),
                        json.dumps(item.involved_transactions, ensure_ascii=False, default=str),
                        json.dumps(item.linked_default_rule_ids, ensure_ascii=False, default=str),
                        json.dumps(item.legacy_thresholds, ensure_ascii=False, default=str),
                        json.dumps(item.supporting_facts, ensure_ascii=False, default=str),
                        json.dumps(item.raw_legacy_result, ensure_ascii=False, default=str),
                        item.context_status, item.result_origin, item.source_engine,
                        review_status, review_conclusion,
                        item.special_fund_program_id, item.special_fund_program_name,
                        item.fund_context_confidence,
                        json.dumps(item.fund_context_reasons, ensure_ascii=False, default=str),
                    ],
                )

    @classmethod
    def _load_review_states(cls, conn, project_id: str) -> dict[str, dict]:
        rows = conn.execute(
            """SELECT legacy_rule_id, anomaly_type, involved_accounts_json,
                      involved_transactions_json, special_fund_program_id,
                      review_status, review_conclusion
               FROM special_fund_anomalies
               WHERE project_id = ? AND review_status <> 'pending'
               ORDER BY created_at DESC, updated_at DESC""",
            [project_id],
        ).fetchall()
        states: dict[str, dict] = {}
        for row in rows:
            fingerprint = cls._review_fingerprint({
                "legacy_rule_id": row[0],
                "anomaly_type": row[1],
                "involved_accounts": json.loads(row[2] or "[]"),
                "involved_transactions": json.loads(row[3] or "[]"),
                "special_fund_program_id": row[4],
            })
            states.setdefault(fingerprint, {
                "review_status": row[5],
                "review_conclusion": row[6],
            })
        return states

    @staticmethod
    def _review_fingerprint(item: SpecialFundAnomaly | dict) -> str:
        def value(name: str, default=None):
            return item.get(name, default) if isinstance(item, dict) else getattr(item, name, default)

        payload = {
            "legacy_rule_id": value("legacy_rule_id"),
            "anomaly_type": value("anomaly_type"),
            "accounts": sorted(LegacySpecialFundAdapter._identifier_list(value("involved_accounts", []))),
            "transactions": sorted(LegacySpecialFundAdapter._identifier_list(value("involved_transactions", []))),
            "special_fund_program_id": value("special_fund_program_id"),
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def review(self, project_id: str, anomaly_id: str, status: str, conclusion: str | None = None) -> dict:
        if status not in {"pending", "confirmed", "excluded", "explained"}:
            raise ValueError("不支持的专项资金核查状态")
        with get_duckdb_connection() as conn:
            exists = conn.execute(
                "SELECT 1 FROM special_fund_anomalies WHERE project_id = ? AND id = ?",
                [project_id, anomaly_id],
            ).fetchone()
            if not exists:
                raise ValueError("专项资金事实不存在")
            conn.execute(
                """UPDATE special_fund_anomalies
                   SET review_status = ?, review_conclusion = ?, updated_at = CURRENT_TIMESTAMP
                   WHERE project_id = ? AND id = ?""",
                [status, conclusion, project_id, anomaly_id],
            )
            row = conn.execute(
                "SELECT * FROM special_fund_anomalies WHERE project_id = ? AND id = ?",
                [project_id, anomaly_id],
            ).fetchone()
            columns = [item[0] for item in conn.description]
        result = self._deserialize_anomaly(dict(zip(columns, row)))
        contexts = special_fund_evidence_service.context_map(project_id)
        result = special_fund_evidence_service.enrich(
            result, contexts.get(str(result.get("special_fund_program_id")))
        )
        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="SPECIAL_FUND_ANOMALY_REVIEWED",
            target_type="special_fund_anomaly",
            target_id=anomaly_id,
            detail={"status": status, "has_conclusion": bool(conclusion)},
        )
        if status == "explained" and str(conclusion or "").strip():
            write_operation_log(
                project_id=project_id, user_id=None, action_type="COUNTEREVIDENCE_ADDED",
                target_type="special_fund_anomaly", target_id=anomaly_id,
                detail={"source": "manual_review", "penalty": manual_counterevidence_service.configured_penalty()},
            )
        return result

    @classmethod
    def _deserialize_row(cls, item: dict) -> dict:
        for source, target, default in (
            ("involved_accounts_json", "involved_accounts", []),
            ("involved_counterparties_json", "involved_counterparties", []),
            ("involved_transactions_json", "involved_transactions", []),
            ("rule_params_json", "rule_params", {}),
            ("calculation_detail_json", "calculation_detail", {}),
        ):
            try:
                parsed = json.loads(item.pop(source) or json.dumps(default))
                item[target] = cls._as_list(parsed) if isinstance(default, list) else cls._as_dict(parsed)
            except (json.JSONDecodeError, TypeError):
                item[target] = default
        return item

    @classmethod
    def _deserialize_anomaly(cls, item: dict, manual_penalty: float | None = None) -> dict:
        for source, target, default in (
            ("involved_accounts_json", "involved_accounts", []),
            ("involved_counterparties_json", "involved_counterparties", []),
            ("involved_transactions_json", "involved_transactions", []),
            ("linked_default_rule_ids_json", "linked_default_rule_ids", []),
            ("legacy_thresholds_json", "legacy_thresholds", {}),
            ("supporting_facts_json", "supporting_facts", []),
            ("raw_legacy_result_json", "raw_legacy_result", {}),
            ("fund_context_reasons_json", "fund_context_reasons", []),
        ):
            try:
                parsed = json.loads(item.pop(source) or json.dumps(default))
                item[target] = cls._as_list(parsed) if isinstance(default, list) else cls._as_dict(parsed)
            except (json.JSONDecodeError, TypeError):
                item[target] = default
        manual_counterevidence_service.enrich(
            item,
            cls._as_float(item.get("confidence")) * 100,
            penalty=manual_penalty,
        )
        item["review_priority_score"] = item["adjusted_priority_score"]
        return item


legacy_special_fund_adapter = LegacySpecialFundAdapter()
