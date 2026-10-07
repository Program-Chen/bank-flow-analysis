from app.services.settings_service import settings_service


class ManualCounterevidenceService:
    FACT_TYPE = "MANUAL_NORMAL_EXPLANATION"

    @staticmethod
    def _as_float(value, default: float = 0.0) -> float:
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return default

    def configured_penalty(self) -> float:
        weights = settings_service.get().get("enhanced_score_weights") or {}
        return max(0.0, min(40.0, self._as_float(weights.get("manual_counterevidence_penalty"), 15.0)))

    def enrich(self, item: dict, base_priority, *, penalty: float | None = None) -> dict:
        original_priority = max(0.0, min(100.0, self._as_float(base_priority)))
        conclusion = str(item.get("review_conclusion") or "").strip()
        manual_evidence = []
        applied_penalty = 0.0
        if item.get("review_status") == "explained" and conclusion:
            manual_evidence = [{
                "fact_type": self.FACT_TYPE,
                "description": conclusion,
                "information_nature": "MANUAL_REVIEW",
                "verification_status": "recorded",
            }]
            applied_penalty = self.configured_penalty() if penalty is None else penalty
        item["original_priority_score"] = round(original_priority, 2)
        item["manual_counterevidence"] = manual_evidence
        item["manual_counterevidence_penalty"] = round(applied_penalty, 2)
        item["adjusted_priority_score"] = round(max(0.0, original_priority - applied_penalty), 2)
        return item


manual_counterevidence_service = ManualCounterevidenceService()
