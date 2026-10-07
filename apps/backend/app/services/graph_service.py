from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.services.analysis_scope_service import ANALYSIS_STATUSES, analysis_scope_service
from app.services.analysis_service import analysis_service
from app.services.public_fund_service import public_fund_service


class GraphService:
    def list_edge_transactions(self, project_id: str, transaction_ids: list[str], edge_type: str) -> list[dict]:
        """返回关系边对应的明细，并保留原始材料定位信息。"""
        if not transaction_ids or edge_type not in {"income", "expense", "both"}:
            return []

        placeholders = ", ".join("?" for _ in transaction_ids)
        amount_filter = {
            "income": "COALESCE(income_amount, 0) > 0",
            "expense": "COALESCE(expense_amount, 0) > 0",
            "both": "(COALESCE(income_amount, 0) > 0 OR COALESCE(expense_amount, 0) > 0)",
        }[edge_type]
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT transaction_id, source_file_id, source_page, source_row,
                       account_name, account_number, bank_name, transaction_date,
                       transaction_time, income_amount, expense_amount, balance,
                       counterparty_name,
                       COALESCE(NULLIF(counterparty_account, ''), counterparty_card_number) AS counterparty_account,
                       counterparty_bank,
                       transaction_summary, extraction_confidence, verification_status
                FROM transactions
                WHERE project_id = ?
                  AND transaction_id IN ({placeholders})
                  AND verification_status IN (?, ?)
                  AND {amount_filter}
                ORDER BY transaction_date ASC NULLS LAST, source_row ASC NULLS LAST
                """,
                [project_id, *transaction_ids, *ANALYSIS_STATUSES],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    def list_relation_transactions(
        self,
        project_id: str,
        relation_node_id: str,
        source_accounts: list[str],
        edge_type: str,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int | None = 500,
    ) -> dict:
        """按关系重新检索明细，避免图谱边只携带前500个流水ID造成详情缺失。"""
        accounts = sorted({analysis_service._clean_account(item) for item in source_accounts if analysis_service._clean_account(item)})
        if not accounts or not relation_node_id or edge_type not in {"income", "expense", "both"}:
            return {"items": [], "total": 0}
        account_where, account_params = analysis_scope_service.account_condition(accounts)
        conditions = ["project_id = ?", "verification_status IN (?, ?)", account_where]
        params: list = [project_id, *ANALYSIS_STATUSES, *account_params]
        if edge_type == "income":
            conditions.append("COALESCE(income_amount, 0) > 0")
        elif edge_type == "expense":
            conditions.append("COALESCE(expense_amount, 0) > 0")
        else:
            conditions.append("(COALESCE(income_amount, 0) > 0 OR COALESCE(expense_amount, 0) > 0)")
        if start_date:
            conditions.append("transaction_date >= ?")
            params.append(start_date)
        if end_date:
            conditions.append("transaction_date <= ?")
            params.append(end_date)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""SELECT transaction_id, source_file_id, source_page, source_row,
                            account_name, account_number, bank_name, transaction_date,
                            transaction_time, income_amount, expense_amount, balance,
                            counterparty_name,
                            COALESCE(NULLIF(counterparty_account, ''), counterparty_card_number) AS counterparty_account,
                            counterparty_bank,
                            transaction_summary, extraction_confidence, verification_status
                     FROM transactions WHERE {' AND '.join(conditions)}
                     ORDER BY transaction_date ASC NULLS LAST, transaction_time ASC NULLS LAST,
                              source_file_id ASC, source_row ASC NULLS LAST""",
                params,
            ).fetchall()
            columns = [item[0] for item in conn.description]
        registry = analysis_service._counterparty_registry(project_id)
        account_meta = self._account_metadata(project_id)
        result = []
        for row in rows:
            item = dict(zip(columns, row))
            if self._relation_node_id(item, registry, account_meta) == relation_node_id:
                result.append(item)
        total = len(result)
        return {"items": result if limit is None else result[:limit], "total": total}

    def build_project_graph(
        self,
        project_id: str,
        min_amount: float = 10000,
        min_count: int = 3,
        start_date: str | None = None,
        end_date: str | None = None,
        scope_type: str = "project",
        scope_id: str | None = None,
        include_unknown: bool = False,
        include_platform: bool = False,
        include_internal: bool = False,
        max_edges: int = 120,
        direction: str = "all",
        public_fund_only: bool = False,
    ) -> dict:
        """构建经过降噪的关系图，只让有效资金关系进入首屏。"""
        scope_accounts, internal_accounts, scope_label = self._scope_accounts(project_id, scope_type, scope_id)
        if not scope_accounts:
            return self._empty_graph(scope_label)
        account_where, account_params = analysis_scope_service.account_condition(scope_accounts)
        date_filter = ""
        params: list = [project_id, *ANALYSIS_STATUSES, *account_params]
        if start_date:
            date_filter += " AND transaction_date >= ?"; params.append(start_date)
        if end_date:
            date_filter += " AND transaction_date <= ?"; params.append(end_date)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""SELECT transaction_id, account_number, account_name, bank_name,
                           transaction_date, transaction_time,
                           COALESCE(income_amount, 0) AS income_amount,
                           COALESCE(expense_amount, 0) AS expense_amount,
                           counterparty_name,
                           COALESCE(NULLIF(counterparty_account, ''), counterparty_card_number) AS counterparty_account,
                           counterparty_bank,
                           transaction_summary
                    FROM transactions
                    WHERE project_id = ? AND verification_status IN (?, ?)
                      AND {account_where}
                      AND (COALESCE(income_amount, 0) > 0 OR COALESCE(expense_amount, 0) > 0)
                      {date_filter}
                    ORDER BY transaction_date, transaction_time, source_row""",
                params,
            ).fetchall()
            columns = [item[0] for item in conn.description]
        transactions = [dict(zip(columns, row)) for row in rows]
        registry = analysis_service._counterparty_registry(project_id)
        account_meta = self._account_metadata(project_id)
        owner_keys = {
            entity["key"] for account in internal_accounts
            if (entity := registry.get("accounts", {}).get(account))
        }
        groups: dict[tuple[str, str, str], dict] = {}
        noise = {"unknown": 0, "platform": 0, "internal": 0, "below_threshold": 0}
        person_node = self._person_node(project_id, scope_id, scope_label) if scope_type == "person" and scope_id else None

        for tx in transactions:
            source_account = analysis_service._clean_account(tx.get("account_number"))
            cp_account = analysis_service._clean_account(tx.get("counterparty_account"))
            display_name, object_type, identity_source = analysis_service._counterparty_identity(tx.get("counterparty_name"), tx.get("transaction_summary"))
            identity = analysis_service._counterparty_group_identity(display_name, cp_account, registry)
            source_meta = account_meta.get(source_account, {})
            cp_meta = account_meta.get(cp_account, {})
            source_owner_key = f"{source_meta.get('owner_entity_type')}:{source_meta.get('owner_entity_id')}" if source_meta.get("owner_entity_id") else ""
            cp_owner_key = f"{cp_meta.get('owner_entity_type')}:{cp_meta.get('owner_entity_id')}" if cp_meta.get("owner_entity_id") else ""
            is_internal = bool(
                (cp_account and cp_account in internal_accounts)
                or (identity["group_key"].startswith("entity:") and identity["group_key"].removeprefix("entity:") in owner_keys)
                or (source_owner_key and cp_owner_key and source_owner_key == cp_owner_key)
                or (source_owner_key and identity["group_key"] == f"entity:{source_owner_key}")
            )
            if is_internal and not include_internal:
                noise["internal"] += 1; continue
            if object_type in {"platform", "channel"} and not include_platform:
                noise["platform"] += 1; continue
            if object_type == "unknown" and not include_unknown:
                noise["unknown"] += 1; continue
            if identity_source == "summary" and not include_unknown:
                # 仅凭摘要猜出的人名不能直接并入确定对象关系，默认作为待核实杂音隐藏。
                noise["unknown"] += 1; continue

            source_key = f"person:{scope_id}" if scope_type == "person" and scope_id else f"account:{source_account}"
            source_node = person_node if person_node is not None else self._account_node(source_account, account_meta, tx)
            if identity_source == "summary":
                normalized_name = analysis_service._normalize_entity_name(display_name)
                target_key = f"counterparty:summary:{normalized_name}"
                target_type = "unknown"
                target_label = f"{display_name}（摘要识别，待核实）"
            elif identity["group_key"].startswith("entity:"):
                target_key = identity["group_key"].removeprefix("entity:")
                target_type = "person" if target_key.startswith("person:") else "organization"
                target_label = identity["display_name"]
            elif identity["group_key"].startswith("name:"):
                # 同名对象的多个账号必须汇聚到同一节点，避免图谱按银行卡拆散关系。
                target_key = f"counterparty:{identity['group_key']}"
                target_type = "organization" if object_type in {"organization", "merchant"} else object_type
                target_label = identity["display_name"]
            elif cp_account in account_meta:
                target_key = f"account:{cp_account}"
                target_type = "account"
                target_label = account_meta[cp_account]["label"]
            else:
                target_key = f"counterparty:{identity['group_key']}"
                target_type = "organization" if object_type in {"organization", "merchant"} else object_type
                target_label = identity["display_name"]
            public_tags = public_fund_service.classify(tx)
            for edge_type, amount in (("income", float(tx["income_amount"] or 0)), ("expense", float(tx["expense_amount"] or 0))):
                if amount <= 0:
                    continue
                if direction in {"income", "expense"} and edge_type != direction:
                    continue
                source, target = (target_key, source_key) if edge_type == "income" else (source_key, target_key)
                key = (source, target, edge_type)
                group = groups.setdefault(key, {
                    "source": source, "target": target, "edge_type": edge_type, "amount": 0.0, "transaction_count": 0,
                    "first_date": tx.get("transaction_date"), "last_date": tx.get("transaction_date"), "transaction_ids": [],
                    "public_fund_tags": set(), "counterparty_accounts": set(),
                    "source_accounts": set(), "source_node": source_node,
                    "relation_node_id": target_key,
                    "target_node": self._account_node(cp_account, account_meta, tx, counterparty=True) if target_type == "account" else self._counterparty_node(target_key, target_label, target_type, cp_account, tx.get("counterparty_bank"), identity),
                })
                group["amount"] += amount
                group["transaction_count"] += 1
                group["transaction_ids"].append(tx["transaction_id"])
                group["public_fund_tags"].update(public_tags)
                if cp_account:
                    group["counterparty_accounts"].add(cp_account)
                if source_account:
                    group["source_accounts"].add(source_account)
                date = tx.get("transaction_date")
                if date:
                    group["first_date"] = min(group["first_date"], date) if group["first_date"] else date
                    group["last_date"] = max(group["last_date"], date) if group["last_date"] else date

        if scope_type in {"person", "account"} and direction == "all":
            focus_key = f"person:{scope_id}" if scope_type == "person" else f"account:{analysis_service._clean_account(scope_id)}"
            groups = self._merge_scope_relationships(groups, focus_key)

        candidates = []
        for group in groups.values():
            important = bool(group["public_fund_tags"])
            if public_fund_only and not important:
                continue
            if not important and group["amount"] < min_amount and group["transaction_count"] < min_count:
                noise["below_threshold"] += group["transaction_count"]
                continue
            group["importance"] = self._importance(group["amount"], group["transaction_count"], important)
            candidates.append(group)
        candidates.sort(key=lambda item: (bool(item["public_fund_tags"]), item["importance"], item["amount"]), reverse=True)
        edge_limit = max(20, min(int(max_edges), 300))
        selected = candidates[:edge_limit]
        nodes: dict[str, dict] = {}
        edges: list[dict] = []
        for group in selected:
            nodes[group["source_node"]["id"]] = group["source_node"]
            nodes[group["target_node"]["id"]] = group["target_node"]
            edges.append(self._edge(
                source=group["source"], target=group["target"], edge_type=group["edge_type"], amount=group["amount"],
                transaction_count=group["transaction_count"], first_date=group["first_date"], last_date=group["last_date"],
                transaction_ids=group["transaction_ids"], importance=group["importance"],
                public_fund_tags=sorted(group["public_fund_tags"]), counterparty_accounts=sorted(group["counterparty_accounts"]),
                source_accounts=sorted(group["source_accounts"]),
                relation_node_id=group.get("relation_node_id", ""),
                income_amount=group.get("income_amount", group["amount"] if group["edge_type"] == "income" else 0),
                expense_amount=group.get("expense_amount", group["amount"] if group["edge_type"] == "expense" else 0),
                income_count=group.get("income_count", group["transaction_count"] if group["edge_type"] == "income" else 0),
                expense_count=group.get("expense_count", group["transaction_count"] if group["edge_type"] == "expense" else 0),
            ))
        return {
            "nodes": list(nodes.values()),
            "edges": edges,
            "summary": {
                "scope_label": scope_label, "source_transaction_count": len(transactions),
                "candidate_relation_count": len(candidates), "visible_relation_count": len(selected),
                "hidden_relation_count": max(0, len(candidates) - len(selected)), "noise": noise,
            },
            "blind_spot_notice": "图谱只覆盖当前项目已导入并通过校验的流水。默认隐藏本人内部划转、支付/现金渠道、未识别对象和弱关系；隐藏内容可由办案人员主动打开，不作为自动删除。",
        }

    def _scope_accounts(self, project_id: str, scope_type: str, scope_id: str | None) -> tuple[set[str], set[str], str]:
        scope = analysis_scope_service.resolve(project_id, scope_type, scope_id)
        return set(scope.accounts), set(scope.internal_accounts), scope.label

    def _account_metadata(self, project_id: str) -> dict[str, dict]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                """SELECT pa.account_number, pa.card_number, pa.account_name, pa.bank_name, pa.owner_entity_type, pa.owner_entity_id,
                          COALESCE(pp.person_name, pc.company_name, pa.account_name, '') AS owner_name
                   FROM project_accounts pa
                   LEFT JOIN project_people pp ON pp.id = pa.owner_entity_id AND pa.owner_entity_type = 'person'
                   LEFT JOIN project_companies pc ON pc.id = pa.owner_entity_id AND pa.owner_entity_type = 'company'
                   WHERE pa.project_id = ?""", (project_id,),
            ).fetchall()
        metadata: dict[str, dict] = {}
        for row in rows:
            item = {
                **dict(row),
                "label": f"{row['owner_name'] or row['account_name'] or '未识别户名'}\n{self._mask_account(row['card_number'] or row['account_number'])}",
            }
            for raw_account in (row["account_number"], row["card_number"]):
                account = analysis_service._clean_account(raw_account)
                if account:
                    metadata[account] = item
        return metadata

    @staticmethod
    def _merge_scope_relationships(groups: dict[tuple[str, str, str], dict], focus_key: str) -> dict[tuple[str, str, str], dict]:
        """人员/账户视角下，将同一对象的双向往来合并，并按流水ID去重计数。"""
        merged: dict[tuple[str, str, str], dict] = {}
        for group in groups.values():
            other_key = group["target"] if group["source"] == focus_key else group["source"]
            key = (focus_key, other_key, "relationship")
            item = merged.setdefault(key, {
                "source": focus_key,
                "target": other_key,
                "edge_type": group["edge_type"],
                "amount": 0.0,
                "income_amount": 0.0,
                "expense_amount": 0.0,
                "income_count": 0,
                "expense_count": 0,
                "transaction_count": 0,
                "first_date": group["first_date"],
                "last_date": group["last_date"],
                "transaction_ids": [],
                "public_fund_tags": set(),
                "counterparty_accounts": set(),
                "source_accounts": set(),
                "relation_node_id": other_key,
                "source_node": group["source_node"],
                "target_node": group["target_node"],
            })
            item["amount"] += group["amount"]
            if group["edge_type"] == "income":
                item["income_amount"] += group["amount"]
                item["income_count"] += group["transaction_count"]
            else:
                item["expense_amount"] += group["amount"]
                item["expense_count"] += group["transaction_count"]
            item["transaction_ids"].extend(group["transaction_ids"])
            item["public_fund_tags"].update(group["public_fund_tags"])
            item["counterparty_accounts"].update(group["counterparty_accounts"])
            item["source_accounts"].update(group["source_accounts"])
            if group["first_date"]:
                item["first_date"] = min(item["first_date"], group["first_date"]) if item["first_date"] else group["first_date"]
            if group["last_date"]:
                item["last_date"] = max(item["last_date"], group["last_date"]) if item["last_date"] else group["last_date"]

        for item in merged.values():
            # 原始行可能同时带有收入和支出值，关系笔数必须按原始流水唯一ID计算。
            item["transaction_ids"] = list(dict.fromkeys(tx_id for tx_id in item["transaction_ids"] if tx_id))
            item["transaction_count"] = len(item["transaction_ids"])
            has_income = item["income_amount"] > 0
            has_expense = item["expense_amount"] > 0
            if has_income and has_expense:
                item["edge_type"] = "both"
            elif has_income:
                item["edge_type"] = "income"
                item["source"], item["target"] = item["target"], item["source"]
            else:
                item["edge_type"] = "expense"
        return merged

    def _account_node(self, account: str, metadata: dict, tx: dict, counterparty: bool = False) -> dict:
        meta = metadata.get(account, {})
        name = meta.get("owner_name") or (tx.get("counterparty_name") if counterparty else tx.get("account_name")) or "未识别户名"
        return {"id": f"account:{account}", "label": f"{name}\n{self._mask_account(account)}", "node_type": "account", "display_name": name,
                "properties": {"account_number": account, "bank_name": meta.get("bank_name") or (tx.get("counterparty_bank") if counterparty else tx.get("bank_name")), "owner_name": name}}

    @staticmethod
    def _counterparty_node(node_id: str, label: str, node_type: str, account: str, bank, identity: dict) -> dict:
        return {"id": node_id, "label": label, "node_type": node_type, "display_name": label,
                "properties": {"counterparty_account": account, "counterparty_bank": bank or "", "merge_basis": identity["merge_basis"], "merge_confidence": identity["merge_confidence"]}}

    @staticmethod
    def _relation_node_id(tx: dict, registry: dict, account_meta: dict) -> str:
        cp_account = analysis_service._clean_account(tx.get("counterparty_account"))
        display_name, _, identity_source = analysis_service._counterparty_identity(tx.get("counterparty_name"), tx.get("transaction_summary"))
        identity = analysis_service._counterparty_group_identity(display_name, cp_account, registry)
        if identity_source == "summary":
            return f"counterparty:summary:{analysis_service._normalize_entity_name(display_name)}"
        if identity["group_key"].startswith("entity:"):
            return identity["group_key"].removeprefix("entity:")
        if identity["group_key"].startswith("name:"):
            return f"counterparty:{identity['group_key']}"
        if cp_account in account_meta:
            return f"account:{cp_account}"
        return f"counterparty:{identity['group_key']}"

    @staticmethod
    def _person_node(project_id: str, person_id: str, label: str) -> dict:
        return {"id": f"person:{person_id}", "label": label.replace("的全部账户", ""), "node_type": "person", "display_name": label,
                "properties": {"project_id": project_id, "person_id": person_id}}

    @staticmethod
    def _importance(amount: float, count: int, public_fund: bool) -> float:
        return round(min(100, (35 if public_fund else 0) + min(45, amount / 20000) + min(20, count * 1.5)), 1)

    @staticmethod
    def _mask_account(account) -> str:
        text = str(account or "")
        return f"****{text[-4:]}" if len(text) > 4 else text or "账号未识别"

    def _empty_graph(self, scope_label: str) -> dict:
        return {"nodes": [], "edges": [], "summary": {"scope_label": scope_label, "source_transaction_count": 0, "candidate_relation_count": 0, "visible_relation_count": 0, "hidden_relation_count": 0, "noise": {}},
                "blind_spot_notice": "当前分析范围没有可用于绘制图谱的有效流水。"}

    def _edge(
        self,
        *,
        source: str,
        target: str,
        edge_type: str,
        amount: float,
        transaction_count: int,
        first_date,
        last_date,
        transaction_ids: list[str],
        importance: float = 0,
        public_fund_tags: list[str] | None = None,
        counterparty_accounts: list[str] | None = None,
        source_accounts: list[str] | None = None,
        relation_node_id: str = "",
        income_amount: float = 0,
        expense_amount: float = 0,
        income_count: int = 0,
        expense_count: int = 0,
    ) -> dict:
        return {
            "id": f"{edge_type}:{source}->{target}",
            "source": source,
            "target": target,
            "edge_type": edge_type,
            "amount": f"{amount:.2f}",
            "transaction_count": int(transaction_count),
            "first_date": str(first_date) if first_date else None,
            "last_date": str(last_date) if last_date else None,
            "transaction_ids": [item for item in transaction_ids if item][:500],
            "detail_truncated": len([item for item in transaction_ids if item]) > 500,
            "importance": importance,
            "public_fund_tags": public_fund_tags or [],
            "counterparty_accounts": counterparty_accounts or [],
            "source_accounts": source_accounts or [],
            "relation_node_id": relation_node_id,
            "income_amount": f"{income_amount:.2f}",
            "expense_amount": f"{expense_amount:.2f}",
            "income_count": int(income_count),
            "expense_count": int(expense_count),
        }

    @staticmethod
    def _ownership_edge(person_id: str, account_id: str) -> dict:
        return {"id": f"ownership:{person_id}->{account_id}", "source": person_id, "target": account_id, "edge_type": "ownership",
                "amount": "0.00", "transaction_count": 0, "first_date": None, "last_date": None, "transaction_ids": [],
                "detail_truncated": False, "importance": 100, "public_fund_tags": [], "counterparty_accounts": [], "source_accounts": []}


graph_service = GraphService()
