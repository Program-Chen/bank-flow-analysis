import json
from collections import defaultdict
from statistics import median

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.services.analysis_scope_service import ANALYSIS_STATUSES


FEATURE_VERSION = "2.0"


class AlgorithmService:
    """统一特征和风险融合层：规则、行为、时序和图指标使用同一统计口径。"""

    def build_profiles(self, project_id: str) -> dict:
        transactions = self._load_transactions(project_id)
        by_account: dict[str, list[dict]] = defaultdict(list)
        for item in transactions:
            if item["account_number"]:
                by_account[item["account_number"]].append(item)
        graph_metrics = self._graph_metrics(transactions)
        risk_metrics = self._risk_metrics(project_id)
        profiles = []
        for account, rows in by_account.items():
            profile = self._account_profile(account, rows, graph_metrics.get(account, {}), risk_metrics.get(account, {}))
            profiles.append(profile)
        self._save_profiles(project_id, profiles)
        return {
            "feature_version": FEATURE_VERSION,
            "account_count": len(profiles),
            "transaction_count": len(transactions),
            "profiles": sorted(profiles, key=lambda item: item["fused_risk_score"], reverse=True),
        }

    def list_profiles(self, project_id: str) -> list[dict]:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """SELECT account_number, transaction_count, active_days, total_income, total_expense,
                          median_amount, mad_amount, inflow_counterparties, outflow_counterparties,
                          rapid_out_ratio, graph_in_degree, graph_out_degree, graph_betweenness,
                          rule_risk_score, behavior_risk_score, graph_risk_score, temporal_risk_score,
                          data_quality_score, fused_risk_score, risk_level, explanation_json, updated_at
                   FROM account_algorithm_profiles WHERE project_id = ?
                   ORDER BY fused_risk_score DESC""",
                [project_id],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        result = [dict(zip(columns, row)) for row in rows]
        for item in result:
            item["explanation"] = json.loads(item.pop("explanation_json") or "[]")
        with get_sqlite_connection() as conn:
            accounts = conn.execute(
                """SELECT pa.id AS account_id, pa.account_number, pa.account_name, pa.owner_entity_type, pa.owner_entity_id, pa.verification_status,
                          pp.person_name, pc.company_name
                   FROM project_accounts pa
                   LEFT JOIN project_people pp ON pa.owner_entity_type = 'person' AND pp.id = pa.owner_entity_id
                   LEFT JOIN project_companies pc ON pa.owner_entity_type = 'company' AND pc.id = pa.owner_entity_id
                   WHERE pa.project_id = ?""", (project_id,)
            ).fetchall()
        identity = {row["account_number"]: dict(row) for row in accounts}
        for item in result:
            account = identity.get(item["account_number"], {})
            item["account_name"] = account.get("account_name") or ""
            item["owner_name"] = account.get("person_name") or account.get("company_name") or ""
            item["account_id"] = account.get("account_id")
            item["owner_entity_type"] = account.get("owner_entity_type")
            item["owner_entity_id"] = account.get("owner_entity_id")
            item["ownership_status"] = account.get("verification_status") or "pending"
        return result

    @staticmethod
    def _load_transactions(project_id: str) -> list[dict]:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """SELECT transaction_id, COALESCE(account_number, ''), transaction_date, transaction_time,
                          CAST(COALESCE(income_amount, 0) AS DOUBLE), CAST(COALESCE(expense_amount, 0) AS DOUBLE),
                          CAST(balance AS DOUBLE), COALESCE(counterparty_account, ''), COALESCE(counterparty_name, ''),
                          COALESCE(extraction_confidence, 0), source_row
                   FROM transactions WHERE project_id = ? AND verification_status IN (?, ?)
                   ORDER BY transaction_date, transaction_time, source_row""",
                [project_id, *ANALYSIS_STATUSES],
            ).fetchall()
        keys = ("transaction_id", "account_number", "date", "time", "income", "expense", "balance", "cp_account", "cp_name", "quality", "source_row")
        return [dict(zip(keys, row)) for row in rows]

    @staticmethod
    def _account_profile(account: str, rows: list[dict], graph: dict, risks: dict) -> dict:
        amounts = [max(item["income"], item["expense"]) for item in rows if max(item["income"], item["expense"]) > 0]
        center = median(amounts) if amounts else 0.0
        mad = median([abs(value - center) for value in amounts]) if amounts else 0.0
        income, expense = sum(item["income"] for item in rows), sum(item["expense"] for item in rows)
        in_cps = {item["cp_account"] or item["cp_name"] for item in rows if item["income"] > 0 and (item["cp_account"] or item["cp_name"])}
        out_cps = {item["cp_account"] or item["cp_name"] for item in rows if item["expense"] > 0 and (item["cp_account"] or item["cp_name"])}
        rapid_amount = 0.0
        for index, item in enumerate(rows):
            if item["income"] <= 0 or not item["date"]:
                continue
            following = rows[index + 1:index + 21]
            rapid_amount += min(item["income"], sum(out["expense"] for out in following if out["date"] and 0 <= (out["date"] - item["date"]).days <= 1))
        rapid_ratio = min(rapid_amount / income, 1.0) if income else 0.0
        robust_outlier_ratio = sum(1 for value in amounts if mad > 0 and abs(value - center) / (1.4826 * mad) >= 3.5) / max(len(amounts), 1)
        behavior = min(100.0, robust_outlier_ratio * 220 + rapid_ratio * 55)
        graph_score = min(100.0, graph.get("betweenness", 0) * 150 + min(graph.get("in_degree", 0) + graph.get("out_degree", 0), 20) * 2.5)
        rule_score = min(100.0, risks.get("weighted", 0.0))
        temporal = min(100.0, rapid_ratio * 100)
        quality = sum(float(item["quality"] or 0) for item in rows) / max(len(rows), 1) * 100
        fused = (0.30 * rule_score + 0.25 * behavior + 0.20 * graph_score + 0.15 * temporal) * (0.7 + 0.3 * quality / 100)
        level = "critical" if fused >= 80 else "high" if fused >= 60 else "medium" if fused >= 35 else "low"
        explanation = [
            {"dimension": "规则", "score": round(rule_score, 2), "reason": f"命中{risks.get('count', 0)}类风险线索"},
            {"dimension": "金额变化", "score": round(behavior, 2), "reason": f"明显偏离日常金额的交易占比{robust_outlier_ratio:.1%}"},
            {"dimension": "转出速度", "score": round(temporal, 2), "reason": f"入账后24小时内可能转出的比例{rapid_ratio:.1%}"},
            {"dimension": "账户联系", "score": round(graph_score, 2), "reason": f"转入方{graph.get('in_degree', 0)}个、转出方{graph.get('out_degree', 0)}个、位于资金通道中的程度{graph.get('betweenness', 0):.4f}"},
        ]
        return {
            "account_number": account, "transaction_count": len(rows), "active_days": len({item["date"] for item in rows if item["date"]}),
            "total_income": income, "total_expense": expense, "median_amount": center, "mad_amount": mad,
            "inflow_counterparties": len(in_cps), "outflow_counterparties": len(out_cps), "internal_transfer_amount": 0,
            "rapid_out_ratio": rapid_ratio, "graph_in_degree": graph.get("in_degree", 0), "graph_out_degree": graph.get("out_degree", 0),
            "graph_betweenness": graph.get("betweenness", 0), "rule_risk_score": rule_score, "behavior_risk_score": behavior,
            "graph_risk_score": graph_score, "temporal_risk_score": temporal, "data_quality_score": quality,
            "fused_risk_score": round(fused, 2), "risk_level": level, "explanation": explanation,
        }

    @staticmethod
    def _graph_metrics(rows: list[dict]) -> dict[str, dict]:
        imported = {item["account_number"] for item in rows if item["account_number"]}
        try:
            import networkx as nx
        except ImportError:
            incoming: dict[str, set[str]] = defaultdict(set)
            outgoing: dict[str, set[str]] = defaultdict(set)
            for item in rows:
                account = item["account_number"]
                cp = item["cp_account"] or (f"name:{item['cp_name']}" if item["cp_name"] else "")
                if not account or not cp:
                    continue
                if item["income"] > 0:
                    incoming[account].add(cp)
                if item["expense"] > 0:
                    outgoing[account].add(cp)
            return {account: {"in_degree": len(incoming[account]), "out_degree": len(outgoing[account]), "betweenness": 0.0} for account in imported}
        graph = nx.DiGraph()
        for item in rows:
            account = item["account_number"]
            cp = item["cp_account"] or (f"name:{item['cp_name']}" if item["cp_name"] else "")
            if not account or not cp:
                continue
            source, target = (cp, account) if item["income"] > 0 else (account, cp)
            weight = max(item["income"], item["expense"])
            graph.add_edge(source, target, weight=graph.get_edge_data(source, target, {}).get("weight", 0) + weight)
        node_count = graph.number_of_nodes()
        if node_count <= 200:
            between = nx.betweenness_centrality(graph, normalized=True)
        elif node_count <= 20000:
            # 大图使用固定种子的抽样近似，保证桌面端耗时可控且结果可复现。
            between = nx.betweenness_centrality(graph, k=min(64, node_count), normalized=True, seed=20260711)
        else:
            between = {}
        return {
            account: {
                "in_degree": graph.in_degree[account] if account in graph else 0,
                "out_degree": graph.out_degree[account] if account in graph else 0,
                "betweenness": between.get(account, 0.0),
            }
            for account in imported
        }

    @staticmethod
    def _risk_metrics(project_id: str) -> dict[str, dict]:
        weights = {"critical": 35, "high": 25, "medium": 15, "low": 8}
        output: dict[str, dict] = defaultdict(lambda: {"count": 0, "weighted": 0.0})
        with get_duckdb_connection() as conn:
            rows = conn.execute("SELECT rule_code, risk_level, involved_accounts_json FROM risk_clues WHERE project_id = ? AND review_status != 'excluded'", [project_id]).fetchall()
        strongest_by_rule: dict[tuple[str, str], int] = {}
        for rule_code, level, accounts_json in rows:
            for account in json.loads(accounts_json or "[]"):
                key = (account, rule_code)
                strongest_by_rule[key] = max(strongest_by_rule.get(key, 0), weights.get(level, 10))
        for (account, _rule_code), weight in strongest_by_rule.items():
            output[account]["count"] += 1
            output[account]["weighted"] += weight
        return output

    @staticmethod
    def _save_profiles(project_id: str, profiles: list[dict]) -> None:
        with get_duckdb_connection() as conn:
            conn.execute("DELETE FROM account_algorithm_profiles WHERE project_id = ?", [project_id])
            for item in profiles:
                conn.execute(
                    """INSERT INTO account_algorithm_profiles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)""",
                    [project_id, item["account_number"], FEATURE_VERSION, item["transaction_count"], item["active_days"], item["total_income"], item["total_expense"], item["median_amount"], item["mad_amount"], item["inflow_counterparties"], item["outflow_counterparties"], item["internal_transfer_amount"], item["rapid_out_ratio"], item["graph_in_degree"], item["graph_out_degree"], item["graph_betweenness"], item["rule_risk_score"], item["behavior_risk_score"], item["graph_risk_score"], item["temporal_risk_score"], item["data_quality_score"], item["fused_risk_score"], item["risk_level"], json.dumps(item["explanation"], ensure_ascii=False)],
                )


algorithm_service = AlgorithmService()
