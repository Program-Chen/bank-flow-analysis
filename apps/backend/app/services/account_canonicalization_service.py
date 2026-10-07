import json
from uuid import uuid4

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.services.account_identity_service import account_identity_service
from app.services.log_service import write_operation_log


class AccountCanonicalizationService:
    """将银行内部账号与材料中明确对应的银行卡号归并为同一账户。"""

    def canonicalize_project(self, project_id: str) -> dict:
        aliases, conflicts = self._explicit_aliases(project_id)
        with get_sqlite_connection() as conn:
            stored = conn.execute(
                "SELECT alias_number, canonical_number, evidence_source_file_id FROM account_number_aliases WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        for row in stored:
            aliases.setdefault(row["alias_number"], (row["canonical_number"], row["evidence_source_file_id"]))
        if not aliases:
            return {"merged_aliases": 0, "updated_transactions": 0, "conflicting_aliases": len(conflicts)}

        with get_duckdb_connection() as conn:
            before = conn.execute(
                "SELECT COUNT(*) FROM transactions WHERE project_id = ? AND account_number IN (SELECT UNNEST(?))",
                [project_id, list(aliases)],
            ).fetchone()[0]
            for alias, (canonical, _) in aliases.items():
                conn.execute(
                    """UPDATE transactions
                       SET account_number = ?, card_number = COALESCE(NULLIF(card_number, ''), ?),
                           updated_at = CURRENT_TIMESTAMP
                       WHERE project_id = ? AND account_number = ?""",
                    [canonical, canonical, project_id, alias],
                )
                conn.execute(
                    """UPDATE transactions SET counterparty_account = ?,
                              counterparty_card_number = COALESCE(NULLIF(counterparty_card_number, ''), ?),
                              updated_at = CURRENT_TIMESTAMP
                       WHERE project_id = ? AND counterparty_account = ?""",
                    [canonical, canonical, project_id, alias],
                )
            self._rewrite_duckdb_account_references(conn, project_id, aliases)

        with get_sqlite_connection() as conn:
            for alias, (canonical, source_file_id) in aliases.items():
                conn.execute(
                    """INSERT INTO account_number_aliases
                       (id, project_id, canonical_number, alias_number, evidence_source_file_id)
                       VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(project_id, alias_number) DO UPDATE SET
                           canonical_number = excluded.canonical_number,
                           evidence_source_file_id = COALESCE(excluded.evidence_source_file_id, evidence_source_file_id)""",
                    (str(uuid4()), project_id, canonical, alias, source_file_id),
                )
                self._merge_project_account(conn, project_id, alias, canonical)
                conn.execute(
                    "UPDATE source_files SET detected_account_number = ? WHERE project_id = ? AND detected_account_number = ?",
                    (canonical, project_id, alias),
                )
            self._rewrite_sqlite_account_references(conn, project_id, aliases)

        # 算法画像是可重建结果，归并后立即重算，避免旧账号继续单独评分。
        from app.services.algorithm_service import algorithm_service
        algorithm_service.build_profiles(project_id)

        write_operation_log(
            project_id=project_id, user_id=None, action_type="canonicalize_accounts",
            target_type="project", target_id=project_id,
            detail={"aliases": {alias: value[0] for alias, value in aliases.items()}, "updated_transactions": before, "conflicting_aliases": conflicts},
        )
        return {"merged_aliases": len(aliases), "updated_transactions": before, "conflicting_aliases": len(conflicts)}

    @staticmethod
    def _rewrite_duckdb_account_references(conn, project_id: str, aliases: dict[str, tuple[str, str]]) -> None:
        for table in ("account_statistics", "counterparty_statistics"):
            conn.execute(f"DELETE FROM {table} WHERE project_id = ?", [project_id])

        rows = conn.execute(
            "SELECT id, involved_accounts_json FROM risk_clues WHERE project_id = ?",
            [project_id],
        ).fetchall()
        canonical_map = {alias: value[0] for alias, value in aliases.items()}
        for risk_id, raw_accounts in rows:
            accounts = json.loads(raw_accounts or "[]")
            rewritten = list(dict.fromkeys(canonical_map.get(account, account) for account in accounts))
            if rewritten != accounts:
                conn.execute(
                    "UPDATE risk_clues SET involved_accounts_json = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    [json.dumps(rewritten, ensure_ascii=False), risk_id],
                )

    @staticmethod
    def _rewrite_sqlite_account_references(conn, project_id: str, aliases: dict[str, tuple[str, str]]) -> None:
        canonical_map = {alias: value[0] for alias, value in aliases.items()}
        rows = conn.execute(
            "SELECT id, rule_code, account_key, counterparty_key FROM risk_suppressions WHERE project_id = ?",
            (project_id,),
        ).fetchall()
        for row in rows:
            accounts = [canonical_map.get(item, item) for item in (row["account_key"] or "").split("|") if item]
            account_key = "|".join(sorted(set(accounts)))
            fingerprint = f'{row["rule_code"]}:{account_key}:{row["counterparty_key"] or ""}'
            conn.execute(
                "UPDATE risk_suppressions SET account_key = ?, fingerprint = ? WHERE id = ?",
                (account_key, fingerprint, row["id"]),
            )

    @staticmethod
    def _explicit_aliases(project_id: str) -> tuple[dict[str, tuple[str, str]], dict[str, list[str]]]:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """SELECT account_number, card_number, source_file_id
                   FROM transactions
                   WHERE project_id = ? AND NULLIF(account_number, '') IS NOT NULL
                     AND NULLIF(card_number, '') IS NOT NULL AND account_number <> card_number
                   GROUP BY account_number, card_number, source_file_id""",
                [project_id],
            ).fetchall()
        candidates: dict[str, dict[str, str]] = {}
        for account, card, source_file_id in rows:
            alias = account_identity_service.normalize_number(account)
            canonical = account_identity_service.canonical_number(alias, card)
            if alias and canonical and alias != canonical:
                candidates.setdefault(alias, {})[canonical] = source_file_id
        aliases = {
            alias: next(iter(cards.items()))
            for alias, cards in candidates.items() if len(cards) == 1
        }
        conflicts = {
            alias: sorted(cards)
            for alias, cards in candidates.items() if len(cards) > 1
        }
        return aliases, conflicts

    @staticmethod
    def _merge_project_account(conn, project_id: str, alias: str, canonical: str) -> None:
        alias_row = conn.execute(
            "SELECT * FROM project_accounts WHERE project_id = ? AND account_number = ?", (project_id, alias)
        ).fetchone()
        canonical_row = conn.execute(
            "SELECT * FROM project_accounts WHERE project_id = ? AND account_number = ?", (project_id, canonical)
        ).fetchone()
        if not alias_row:
            return
        if not canonical_row:
            conn.execute(
                """UPDATE project_accounts SET account_number = ?, card_number = ?, account_type = 'bank_card',
                          account_type_confidence = 1.0,
                          account_type_basis = '原始材料明确关联银行内部账号与银行卡号'
                   WHERE id = ?""",
                (canonical, canonical, alias_row["id"]),
            )
            return

        owner_id = canonical_row["owner_entity_id"] or alias_row["owner_entity_id"]
        owner_type = canonical_row["owner_entity_type"] or alias_row["owner_entity_type"]
        status = "verified" if "verified" in (alias_row["verification_status"], canonical_row["verification_status"]) else canonical_row["verification_status"]
        conn.execute(
            """UPDATE project_accounts SET account_name = COALESCE(NULLIF(account_name, ''), ?),
                      bank_name = COALESCE(NULLIF(bank_name, ''), ?), card_number = ?,
                      account_type = 'bank_card', account_type_confidence = 1.0,
                      account_type_basis = '原始材料明确关联银行内部账号与银行卡号',
                      owner_entity_type = ?, owner_entity_id = ?, verification_status = ?
               WHERE id = ?""",
            (alias_row["account_name"], alias_row["bank_name"], canonical,
             owner_type, owner_id, status, canonical_row["id"]),
        )
        for evidence in conn.execute("SELECT * FROM account_ownership_evidence WHERE account_id = ?", (alias_row["id"],)).fetchall():
            duplicate = conn.execute(
                """SELECT 1 FROM account_ownership_evidence
                   WHERE project_id = ? AND source_file_id = ? AND account_id = ?""",
                (project_id, evidence["source_file_id"], canonical_row["id"]),
            ).fetchone()
            if duplicate:
                conn.execute("DELETE FROM account_ownership_evidence WHERE id = ?", (evidence["id"],))
            else:
                conn.execute("UPDATE account_ownership_evidence SET account_id = ? WHERE id = ?", (canonical_row["id"], evidence["id"]))
        conn.execute("DELETE FROM project_accounts WHERE id = ?", (alias_row["id"],))


account_canonicalization_service = AccountCanonicalizationService()
