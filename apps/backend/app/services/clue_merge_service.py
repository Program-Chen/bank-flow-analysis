import json
from dataclasses import replace

from app.db.duckdb import get_duckdb_connection
from app.models.enhanced_analysis import EnhancedClue
from app.services.log_service import write_operation_log
from app.services.manual_counterevidence_service import manual_counterevidence_service


JSON_FIELDS = (
    "source_engines", "source_rule_ids", "legacy_result_ids", "enhancement_reasons",
    "authority_context", "fund_nature_context", "duty_event_context", "transactions",
    "fund_paths", "related_entities", "related_events", "supporting_facts", "counterevidence",
    "missing_elements", "normal_explanations",
)


class ClueMergeService:
    def save(self, clues: list[EnhancedClue], project_id: str, snapshot_id: str, main_subject_id: str) -> list[EnhancedClue]:
        unique: dict[str, EnhancedClue] = {}
        for clue in clues:
            existing = unique.get(clue.clue_fingerprint)
            unique[clue.clue_fingerprint] = self._merge(existing, clue) if existing else clue
        with get_duckdb_connection() as conn:
            review_states = self._load_review_states(conn, project_id, main_subject_id)
            conn.execute(
                """
                DELETE FROM unified_clue_results
                WHERE project_id = ? AND analysis_config_snapshot_id = ? AND main_subject_id = ?
                  AND result_origin = 'PROFILE_ENHANCED'
                """,
                [project_id, snapshot_id, main_subject_id],
            )
            for clue in unique.values():
                previous = review_states.get(clue.clue_fingerprint)
                scores = clue.scores
                values = [
                    clue.id, clue.clue_fingerprint, clue.project_id, clue.analysis_config_snapshot_id,
                    "SUBJECT_PROFILE_ENHANCED", clue.main_subject_id, clue.subject_profile_id,
                    clue.subject_profile_version, clue.scenario_id, "1.0.0",
                    self._json(clue.source_engines), self._json(clue.source_rule_ids),
                    self._json(clue.legacy_result_ids), clue.title, clue.output_label,
                    clue.priority_score, clue.existing_base_score, clue.enhanced_score, True,
                    self._json(clue.enhancement_reasons), self._json(clue.authority_context),
                    self._json(clue.fund_nature_context), self._json(clue.duty_event_context),
                    scores.get("flow_anomaly_score", 0), scores.get("authority_relevance_score", 0),
                    scores.get("event_correlation_score", 0), scores.get("relationship_score", 0),
                    scores.get("concealment_score", 0), scores.get("network_score", 0),
                    scores.get("legal_applicability_confidence", 0), scores.get("fund_nature_confidence", 0),
                    scores.get("evidence_completeness_score", 0), scores.get("data_quality_score", 0),
                    scores.get("counterevidence_penalty", 0), self._json(clue.transactions),
                    self._json(clue.fund_paths), self._json(clue.related_entities),
                    self._json(clue.related_events), self._json(clue.supporting_facts),
                    self._json(clue.counterevidence), self._json(clue.missing_elements),
                    self._json(clue.normal_explanations),
                    previous["review_status"] if previous else "pending",
                    previous["review_conclusion"] if previous else None,
                    "PROFILE_ENHANCED",
                ]
                columns = (
                    "id", "clue_fingerprint", "project_id", "analysis_config_snapshot_id", "analysis_mode",
                    "main_subject_id", "subject_profile_id", "subject_profile_version", "scenario_id", "scenario_version",
                    "source_engines_json", "source_rule_ids_json", "legacy_result_ids_json", "title", "output_label",
                    "priority_score", "existing_base_score", "enhanced_score", "enhancement_applied",
                    "enhancement_reasons_json", "authority_context_json", "fund_nature_context_json", "duty_event_context_json",
                    "flow_anomaly_score", "authority_relevance_score", "event_correlation_score", "relationship_score",
                    "concealment_score", "network_score", "legal_applicability_confidence", "fund_nature_confidence",
                    "evidence_completeness_score", "data_quality_score", "counterevidence_penalty", "transactions_json",
                    "fund_paths_json", "related_entities_json", "related_events_json", "supporting_facts_json",
                    "counterevidence_json", "missing_elements_json", "normal_explanations_json", "review_status", "review_conclusion", "result_origin",
                )
                conn.execute(
                    f"INSERT INTO unified_clue_results ({', '.join(columns)}) VALUES ({', '.join('?' for _ in values)})",
                    values,
                )
        if len(unique) < len(clues):
            write_operation_log(
                project_id=project_id, user_id=None, action_type="CLUE_MERGED",
                target_type="analysis_config_snapshot", target_id=snapshot_id,
                detail={"input_count": len(clues), "output_count": len(unique), "main_subject_id": main_subject_id},
            )
        return list(unique.values())

    @staticmethod
    def _load_review_states(conn, project_id: str, main_subject_id: str) -> dict[str, dict]:
        rows = conn.execute(
            """SELECT clue_fingerprint, review_status, review_conclusion
               FROM unified_clue_results
               WHERE project_id = ? AND main_subject_id = ? AND review_status <> 'pending'
               ORDER BY created_at DESC, updated_at DESC""",
            [project_id, main_subject_id],
        ).fetchall()
        states: dict[str, dict] = {}
        for fingerprint, status, conclusion in rows:
            states.setdefault(fingerprint, {
                "review_status": status,
                "review_conclusion": conclusion,
            })
        return states

    def review(self, project_id: str, clue_id: str, status: str, conclusion: str | None = None) -> dict:
        if status not in {"pending", "confirmed", "excluded", "explained"}:
            raise ValueError("复核状态无效")
        with get_duckdb_connection() as conn:
            existing = conn.execute(
                "SELECT analysis_config_snapshot_id FROM unified_clue_results WHERE project_id = ? AND id = ?",
                [project_id, clue_id],
            ).fetchone()
            if not existing:
                raise ValueError("增强线索不存在")
            conn.execute(
                "UPDATE unified_clue_results SET review_status = ?, review_conclusion = ?, updated_at = CURRENT_TIMESTAMP WHERE project_id = ? AND id = ?",
                [status, conclusion, project_id, clue_id],
            )
            row = conn.execute(
                "SELECT * FROM unified_clue_results WHERE project_id = ? AND id = ?",
                [project_id, clue_id],
            ).fetchone()
            columns = [item[0] for item in conn.description]
        write_operation_log(
            project_id=project_id, user_id=None, action_type="CLUE_REVIEWED",
            target_type="unified_clue", target_id=clue_id,
            detail={"status": status, "has_conclusion": bool(conclusion)},
        )
        if status == "explained" and str(conclusion or "").strip():
            write_operation_log(
                project_id=project_id, user_id=None, action_type="COUNTEREVIDENCE_ADDED",
                target_type="unified_clue", target_id=clue_id,
                detail={"source": "manual_review", "penalty": manual_counterevidence_service.configured_penalty()},
            )
        return self._deserialize(dict(zip(columns, row)))

    def list(
        self,
        project_id: str,
        snapshot_id: str | None = None,
        summary: bool = False,
    ) -> list[dict]:
        if snapshot_id:
            condition = " AND analysis_config_snapshot_id = ?"
            params = [project_id, snapshot_id]
        else:
            from app.services.analysis_config_service import analysis_config_service
            latest_snapshot_id = analysis_config_service.latest_completed_snapshot_id(project_id)
            if latest_snapshot_id:
                condition = " AND analysis_config_snapshot_id = ?"
                params = [project_id, latest_snapshot_id]
            else:
                condition = """
                    AND analysis_config_snapshot_id = (
                        SELECT analysis_config_snapshot_id
                        FROM unified_clue_results
                        WHERE project_id = ?
                        ORDER BY created_at DESC, id DESC
                        LIMIT 1
                    )
                """
                params = [project_id, project_id]
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM unified_clue_results WHERE project_id = ?{condition} ORDER BY priority_score DESC, created_at DESC",
                params,
            ).fetchall()
            columns = [item[0] for item in conn.description]
        penalty = manual_counterevidence_service.configured_penalty()
        items = [self._deserialize(dict(zip(columns, row)), penalty) for row in rows]
        result = sorted(items, key=lambda item: -self._as_float(item.get("adjusted_priority_score")))
        return [self._clue_summary(item) for item in result] if summary else result

    def get(self, project_id: str, clue_id: str) -> dict | None:
        return next(
            (item for item in self.list(project_id) if str(item.get("id")) == str(clue_id)),
            None,
        )

    @classmethod
    def _clue_summary(cls, item: dict) -> dict:
        transactions = cls._as_list(item.get("transactions"))
        paths = cls._as_list(item.get("fund_paths"))
        return {
            "id": item.get("id"),
            "project_id": item.get("project_id"),
            "analysis_config_snapshot_id": item.get("analysis_config_snapshot_id"),
            "main_subject_id": item.get("main_subject_id"),
            "subject_profile_id": item.get("subject_profile_id"),
            "subject_profile_version": item.get("subject_profile_version"),
            "scenario_id": item.get("scenario_id"),
            "scenario_version": item.get("scenario_version"),
            "title": item.get("title"),
            "output_label": item.get("output_label"),
            "priority_score": item.get("priority_score"),
            "original_priority_score": item.get("original_priority_score"),
            "adjusted_priority_score": item.get("adjusted_priority_score"),
            "manual_counterevidence_penalty": item.get("manual_counterevidence_penalty"),
            "existing_base_score": item.get("existing_base_score"),
            "enhanced_score": item.get("enhanced_score"),
            "enhancement_applied": item.get("enhancement_applied"),
            "enhancement_reasons": cls._as_list(item.get("enhancement_reasons"))[:3],
            "transactions": [],
            "transaction_count": len(transactions),
            "fund_paths": [],
            "fund_path_count": len(paths),
            "source_engines": cls._as_list(item.get("source_engines")),
            "source_rule_ids": cls._as_list(item.get("source_rule_ids")),
            "legacy_result_ids": cls._as_list(item.get("legacy_result_ids")),
            "review_status": item.get("review_status"),
            "review_conclusion": item.get("review_conclusion"),
            "created_at": item.get("created_at"),
            "result_origin": item.get("result_origin"),
        }

    @staticmethod
    def _deserialize(item: dict, manual_penalty: float | None = None) -> dict:
        for field in JSON_FIELDS:
            source = f"{field}_json"
            if source not in item:
                continue
            raw_value = item.pop(source)
            try:
                value = json.loads(raw_value) if isinstance(raw_value, str) and raw_value else raw_value
            except (json.JSONDecodeError, TypeError):
                value = None
            item[field] = (
                ClueMergeService._as_dict(value)
                if field == "fund_nature_context"
                else ClueMergeService._as_list(value)
            )
        manual_counterevidence_service.enrich(item, item.get("priority_score"), penalty=manual_penalty)
        item["counterevidence"] = ClueMergeService._merge_values(
            item.get("counterevidence"), item.get("manual_counterevidence")
        )
        return item

    @staticmethod
    def _as_list(value) -> list:
        if value is None or value == "":
            return []
        return value if isinstance(value, list) else [value]

    @staticmethod
    def _as_dict(value) -> dict:
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _as_float(value) -> float:
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _json(value) -> str:
        return json.dumps(value, ensure_ascii=False, default=str)

    @classmethod
    def _merge(cls, left: EnhancedClue, right: EnhancedClue) -> EnhancedClue:
        # 同一事实被多个引擎或规则命中时，核查分只取最高值，避免重复加分；
        # 来源、路径和正反向证据全部保留，避免“去重”变成证据丢失。
        left_priority = cls._as_float(left.priority_score)
        right_priority = cls._as_float(right.priority_score)
        strongest = right if right_priority > left_priority else left
        left_scores = cls._as_dict(left.scores)
        right_scores = cls._as_dict(right.scores)
        score_keys = set(left_scores) | set(right_scores)
        merged_scores = {
            key: max(cls._as_float(left_scores.get(key)), cls._as_float(right_scores.get(key)))
            for key in score_keys
        }
        return replace(
            strongest,
            priority_score=max(left_priority, right_priority),
            existing_base_score=max(cls._as_float(left.existing_base_score), cls._as_float(right.existing_base_score)),
            enhanced_score=max(cls._as_float(left.enhanced_score), cls._as_float(right.enhanced_score)),
            source_engines=cls._merge_values(left.source_engines, right.source_engines),
            source_rule_ids=cls._merge_values(left.source_rule_ids, right.source_rule_ids),
            legacy_result_ids=cls._merge_values(left.legacy_result_ids, right.legacy_result_ids),
            enhancement_reasons=cls._merge_values(left.enhancement_reasons, right.enhancement_reasons),
            authority_context=cls._merge_values(left.authority_context, right.authority_context),
            duty_event_context=cls._merge_values(left.duty_event_context, right.duty_event_context),
            scores=merged_scores,
            transactions=cls._merge_values(left.transactions, right.transactions),
            fund_paths=cls._merge_values(left.fund_paths, right.fund_paths),
            related_entities=cls._merge_values(left.related_entities, right.related_entities),
            related_events=cls._merge_values(left.related_events, right.related_events),
            supporting_facts=cls._merge_values(left.supporting_facts, right.supporting_facts),
            counterevidence=cls._merge_values(left.counterevidence, right.counterevidence),
            missing_elements=cls._merge_values(left.missing_elements, right.missing_elements),
            normal_explanations=cls._merge_values(left.normal_explanations, right.normal_explanations),
        )

    @staticmethod
    def _merge_values(left: list, right: list) -> list:
        merged = []
        seen = set()
        for value in [*ClueMergeService._as_list(left), *ClueMergeService._as_list(right)]:
            key = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
            if key in seen:
                continue
            seen.add(key)
            merged.append(value)
        return merged


clue_merge_service = ClueMergeService()
