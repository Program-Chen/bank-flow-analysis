from collections import defaultdict
from uuid import NAMESPACE_URL, uuid5

from app.models.special_fund import SpecialFundAnomaly
from app.services.flow_service import flow_service
from app.services.settings_service import settings_service


ALGORITHM_VERSION = "special-fund-detail-v1"
FAST_OUT_RULE_ID = "SF_DETAIL_FAST_OUT_V1"
RETURN_FLOW_RULE_ID = "SF_DETAIL_RETURN_FLOW_V1"
CONCENTRATION_RULE_ID = "SF_DETAIL_CONCENTRATION_V1"


class SpecialFundDetailDetector:
    """从已经严格识别的专项资金入账出发，补充可解释的后续资金事实。"""

    def run(self, project_id: str, snapshot_id: str | None, base_anomalies: list[SpecialFundAnomaly]) -> list[SpecialFundAnomaly]:
        config = settings_service.get()
        if not config.get("enable_special_fund_detail_detectors", False):
            return []
        thresholds = config.get("special_fund_detail_thresholds") or {}
        source_ids = sorted({
            transaction_id
            for anomaly in base_anomalies
            for transaction_id in anomaly.involved_transactions
        })[: int(thresholds.get("max_source_transactions", 1000))]
        anomaly_by_transaction = {
            transaction_id: anomaly
            for anomaly in base_anomalies
            for transaction_id in anomaly.involved_transactions
        }
        results: list[SpecialFundAnomaly] = []
        concentration: dict[str, list[dict]] = defaultdict(list)

        for transaction_id in source_ids:
            base = anomaly_by_transaction[transaction_id]
            try:
                outflow = flow_service.trace_outflow(
                    project_id,
                    transaction_id,
                    window_days=int(thresholds.get("fast_out_window_days", 3)),
                )
            except ValueError:
                outflow = None
            if outflow:
                fast = self._fast_out(project_id, snapshot_id, transaction_id, base, outflow, thresholds)
                if fast:
                    results.append(fast)
                source_account = str((outflow.get("source_transaction") or {}).get("account_number") or "")
                for item in outflow.get("outflows", []):
                    target = str(item.get("counterparty_account") or "").strip()
                    if target and source_account:
                        concentration[target].append({
                            "source_transaction_id": transaction_id,
                            "source_account": source_account,
                            "outflow": item,
                            "base": base,
                        })

            try:
                multi_level = flow_service.trace_multi_level(
                    project_id,
                    transaction_id,
                    window_days=int(thresholds.get("return_window_days", 7)),
                    max_depth=int(thresholds.get("return_max_depth", 3)),
                    direction="destination",
                )
            except ValueError:
                multi_level = None
            returned = self._return_flow(project_id, snapshot_id, transaction_id, base, multi_level, thresholds)
            if returned:
                results.append(returned)

        results.extend(self._concentration(project_id, snapshot_id, concentration, thresholds))
        return results

    def _fast_out(self, project_id: str, snapshot_id: str | None, source_id: str, base: SpecialFundAnomaly, trace: dict, thresholds: dict) -> SpecialFundAnomaly | None:
        ratio = float(trace.get("covered_ratio") or 0)
        amount = float(trace.get("attributed_amount") or 0)
        if ratio < float(thresholds.get("fast_out_ratio", 0.8)) or amount < float(thresholds.get("minimum_amount", 10000)):
            return None
        outflows = trace.get("outflows", [])
        transaction_ids = [source_id, *[item["transaction_id"] for item in outflows]]
        return self._build(
            project_id=project_id,
            snapshot_id=snapshot_id,
            base=base,
            detector_id=FAST_OUT_RULE_ID,
            anomaly_type="SPECIAL_FUND_FAST_OUT",
            title="专项资金入账后短期内大部分转出",
            description=(
                f"该笔专项/集体资金入账后{trace.get('window_days')}天内，按转出时间先后估算有{ratio:.1%}转出，"
                f"涉及{len(outflows)}笔支出、合计{amount:.2f}元。该结果用于提示核对实际用途，不代表资金已被违规使用。"
            ),
            amount=amount,
            transaction_ids=transaction_ids,
            counterparties=sorted({str(item.get("counterparty_name") or "未识别对象") for item in outflows}),
            confidence=min(float(base.confidence), 0.60 + ratio * 0.35),
            risk_level="high" if ratio >= 0.95 else "medium",
            thresholds={
                "window_days": trace.get("window_days"),
                "minimum_ratio": float(thresholds.get("fast_out_ratio", 0.8)),
                "minimum_amount": float(thresholds.get("minimum_amount", 10000)),
            },
            detail={"source_transaction_id": source_id, "ratio": ratio, "trace": trace},
        )

    def _return_flow(self, project_id: str, snapshot_id: str | None, source_id: str, base: SpecialFundAnomaly, trace: dict | None, thresholds: dict) -> SpecialFundAnomaly | None:
        cycles = (trace or {}).get("cycles", [])
        if not cycles:
            return None
        source_amount = float(((trace or {}).get("source_transaction") or {}).get("income_amount") or base.total_amount or 0)
        returned_amount = sum(float(item.get("amount") or 0) for item in cycles)
        ratio = returned_amount / source_amount if source_amount else 0
        if returned_amount < float(thresholds.get("minimum_amount", 10000)) or ratio < float(thresholds.get("return_ratio", 0.3)):
            return None
        transaction_ids = sorted({source_id, *[tx for cycle in cycles for tx in cycle.get("transaction_ids", [])]})
        return self._build(
            project_id=project_id,
            snapshot_id=snapshot_id,
            base=base,
            detector_id=RETURN_FLOW_RULE_ID,
            anomaly_type="SPECIAL_FUND_RETURN_FLOW",
            title="专项资金转出后部分回到前序账户",
            description=(
                f"系统在已导入流水中发现该笔专项/集体资金转出后形成回到前序账户的路径，"
                f"估算涉及{returned_amount:.2f}元、约占原入账{ratio:.1%}。需要结合退款、项目结算等正常原因核对。"
            ),
            amount=returned_amount,
            transaction_ids=transaction_ids,
            counterparties=[],
            confidence=min(float(base.confidence), 0.65 + min(ratio, 1) * 0.30),
            risk_level="high" if ratio >= 0.7 else "medium",
            thresholds={
                "window_days": int(thresholds.get("return_window_days", 7)),
                "max_depth": int(thresholds.get("return_max_depth", 3)),
                "minimum_ratio": float(thresholds.get("return_ratio", 0.3)),
            },
            detail={"source_transaction_id": source_id, "ratio": ratio, "cycles": cycles},
        )

    def _concentration(self, project_id: str, snapshot_id: str | None, groups: dict[str, list[dict]], thresholds: dict) -> list[SpecialFundAnomaly]:
        minimum_sources = int(thresholds.get("concentration_min_source_accounts", 3))
        minimum_amount = float(thresholds.get("concentration_min_amount", 30000))
        results = []
        for target_account, entries in groups.items():
            source_accounts = sorted({item["source_account"] for item in entries})
            total_amount = sum(float(item["outflow"].get("attributed_amount") or 0) for item in entries)
            if len(source_accounts) < minimum_sources or total_amount < minimum_amount:
                continue
            bases = [item["base"] for item in entries]
            transaction_ids = sorted({
                tx_id
                for item in entries
                for tx_id in (item["source_transaction_id"], item["outflow"]["transaction_id"])
            })
            target_names = sorted({str(item["outflow"].get("counterparty_name") or "未识别对象") for item in entries})
            results.append(self._build(
                project_id=project_id,
                snapshot_id=snapshot_id,
                base=bases[0],
                detector_id=CONCENTRATION_RULE_ID,
                anomaly_type="SPECIAL_FUND_CONCENTRATION",
                title="多个领取账户的资金随后汇集到同一账户",
                description=(
                    f"系统发现{len(source_accounts)}个领取账户收到专项/集体资金后，后续有资金转向同一账户，"
                    f"估算合计{total_amount:.2f}元。需要核对是否属于统一代办、家庭共管、项目结算或其他合理安排。"
                ),
                amount=total_amount,
                transaction_ids=transaction_ids,
                counterparties=target_names,
                confidence=min(min(float(item.confidence) for item in bases), 0.88),
                risk_level="high" if len(source_accounts) >= 5 else "medium",
                thresholds={"minimum_source_accounts": minimum_sources, "minimum_amount": minimum_amount},
                involved_accounts=[*source_accounts, target_account],
                detail={
                    "target_account": target_account,
                    "source_accounts": source_accounts,
                    "source_transaction_ids": sorted({item["source_transaction_id"] for item in entries}),
                    "legacy_result_ids": sorted({item.legacy_result_id for item in bases}),
                },
            ))
        return results

    @staticmethod
    def _build(
        *, project_id: str, snapshot_id: str | None, base: SpecialFundAnomaly,
        detector_id: str, anomaly_type: str, title: str, description: str,
        amount: float, transaction_ids: list[str], counterparties: list[str],
        confidence: float, risk_level: str, thresholds: dict, detail: dict,
        involved_accounts: list[str] | None = None,
    ) -> SpecialFundAnomaly:
        result_id = str(uuid5(
            NAMESPACE_URL,
            f"special-fund-detail:{project_id}:{snapshot_id}:{detector_id}:{'|'.join(transaction_ids)}",
        ))
        return SpecialFundAnomaly(
            id=result_id,
            project_id=project_id,
            analysis_config_snapshot_id=snapshot_id,
            # 历史表以“快照 + legacy_result_id”作为唯一键；同一旧结果可派生多个
            # 详细事实，因此派生记录使用自身稳定 ID，并在 raw_legacy_result 中保留来源。
            legacy_result_id=result_id,
            legacy_rule_id=detector_id,
            legacy_rule_name=title,
            legacy_algorithm_version=ALGORITHM_VERSION,
            scenario_id=detector_id,
            anomaly_type=anomaly_type,
            title=title,
            description=description,
            risk_level=risk_level,
            confidence=round(confidence, 4),
            total_amount=round(amount, 2),
            transaction_count=len(transaction_ids),
            involved_accounts=list(dict.fromkeys(involved_accounts or base.involved_accounts)),
            involved_counterparties=counterparties,
            involved_transactions=transaction_ids,
            linked_default_rule_ids=list(base.linked_default_rule_ids),
            legacy_thresholds=thresholds,
            supporting_facts=[{
                "fact_type": anomaly_type,
                "description": description,
                "transaction_ids": transaction_ids,
            }],
            raw_legacy_result={"base_legacy_result_id": base.legacy_result_id, **detail},
            context_status=base.context_status,
            result_origin="DETAIL_DETECTOR",
            source_engine="SPECIAL_FUND_DETAIL_ENGINE",
        )


special_fund_detail_detector = SpecialFundDetailDetector()
