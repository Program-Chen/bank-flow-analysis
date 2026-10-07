import json
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

from app.db.sqlite import get_sqlite_connection
from app.services.account_identity_service import account_identity_service
from app.services.cleaning_service import normalize_account_number, normalize_name
from app.services.template_service import template_service


class AccountMaterialService:
    """Extract explicit account/card links from small bank account-information workbooks."""

    def ingest(self, source_file: dict) -> dict:
        previews = template_service._excel_preview_rows(
            Path(source_file["stored_path"]), source_file["file_type"], max_rows=5000, max_cols=80
        )
        records: list[dict] = []
        for sheet in previews:
            if not sheet["rows"]:
                continue
            headers = [str(value or "").strip() for value in sheet["rows"][0]]
            index = {header: position for position, header in enumerate(headers) if header}
            for raw in sheet["rows"][1:]:
                def cell(name: str):
                    position = index.get(name)
                    return raw[position] if position is not None and position < len(raw) else None

                if {"卡号", "卡姓名", "账户号（人民币）"}.issubset(index):
                    records.append({
                        "account_name": cell("卡姓名"),
                        "account_number": cell("账户号（人民币）"),
                        "card_number": cell("卡号"),
                        "card_role": cell("主卡/附卡"),
                    })
                elif {"客户名称", "客户账号"}.issubset(index):
                    records.append({
                        "account_name": cell("客户名称"),
                        "account_number": cell("客户账号"),
                        "card_number": None,
                        "card_role": None,
                        "product_name": cell("产品名称"),
                    })
        records = [item for item in records if normalize_account_number(item.get("account_number") or item.get("card_number"))]
        if not records:
            return {"account_count": 0, "alias_count": 0}

        grouped: dict[str, list[dict]] = defaultdict(list)
        for item in records:
            group_key = normalize_account_number(item.get("account_number")) or normalize_account_number(item.get("card_number"))
            grouped[group_key].append(item)

        account_count = 0
        alias_count = 0
        with get_sqlite_connection() as conn:
            for internal_number, items in grouped.items():
                primary = next((item for item in items if str(item.get("card_role") or "").strip() == "主卡"), items[0])
                primary_card = normalize_account_number(primary.get("card_number"))
                canonical = account_identity_service.canonical_number(internal_number, primary_card)
                account_name = normalize_name(primary.get("account_name"))
                inferred = account_identity_service.infer_account_type(canonical, account_name)
                owner_type, owner_id = self._find_owner(conn, source_file["project_id"], account_name)
                match_sql, match_params = account_identity_service.sqlite_match_condition(
                    (canonical, internal_number, primary_card)
                )
                existing = conn.execute(
                    f"SELECT * FROM project_accounts WHERE project_id = ? AND {match_sql} LIMIT 1",
                    (source_file["project_id"], *match_params),
                ).fetchone()
                if existing:
                    account_id = existing["id"]
                    conn.execute(
                        """UPDATE project_accounts SET
                           account_name = COALESCE(NULLIF(account_name, ''), ?),
                           card_number = COALESCE(NULLIF(card_number, ''), ?),
                           account_type = COALESCE(NULLIF(account_type, ''), ?),
                           account_type_confidence = MAX(COALESCE(account_type_confidence, 0), ?),
                           account_type_basis = COALESCE(NULLIF(account_type_basis, ''), ?),
                           owner_entity_type = COALESCE(owner_entity_type, ?),
                           owner_entity_id = COALESCE(owner_entity_id, ?)
                           WHERE id = ?""",
                        (account_name, primary_card, inferred["code"], inferred["confidence"],
                         "银行账户资料明确列示账号与卡号关系", owner_type, owner_id, account_id),
                    )
                else:
                    account_id = str(uuid4())
                    conn.execute(
                        """INSERT INTO project_accounts
                           (id, project_id, account_name, account_number, card_number, bank_name,
                            account_type, account_type_confidence, account_type_basis,
                            owner_entity_type, owner_entity_id, verification_status)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')""",
                        (account_id, source_file["project_id"], account_name, canonical, primary_card,
                         source_file.get("detected_bank_name"), inferred["code"], inferred["confidence"],
                         "银行账户资料明确列示账号与卡号关系", owner_type, owner_id),
                    )
                    account_count += 1

                aliases = {internal_number}
                aliases.update(normalize_account_number(item.get("card_number")) for item in items)
                for alias in {item for item in aliases if item and item != canonical}:
                    conn.execute(
                        """INSERT INTO account_number_aliases
                           (id, project_id, canonical_number, alias_number, relation_type, confidence, evidence_source_file_id)
                           VALUES (?, ?, ?, ?, 'bank_account_material', 1.0, ?)
                           ON CONFLICT(project_id, alias_number) DO UPDATE SET
                             canonical_number = excluded.canonical_number,
                             relation_type = excluded.relation_type,
                             confidence = excluded.confidence,
                             evidence_source_file_id = excluded.evidence_source_file_id""",
                        (str(uuid4()), source_file["project_id"], canonical, alias, source_file["id"]),
                    )
                    alias_count += 1

                if owner_id and not conn.execute(
                    "SELECT 1 FROM account_ownership_evidence WHERE project_id = ? AND source_file_id = ? AND account_id = ? LIMIT 1",
                    (source_file["project_id"], source_file["id"], account_id),
                ).fetchone():
                    conn.execute(
                        """INSERT INTO account_ownership_evidence
                           (id, project_id, account_id, owner_entity_type, owner_entity_id, source_file_id,
                            link_type, confidence, verification_status, evidence_json)
                           VALUES (?, ?, ?, ?, ?, ?, 'bank_account_material', 0.98, 'pending', ?)""",
                        (str(uuid4()), source_file["project_id"], account_id, owner_type, owner_id, source_file["id"],
                         json.dumps({"basis": "银行账户资料中的户名与项目主体名称一致"}, ensure_ascii=False)),
                    )

            first = records[0]
            conn.execute(
                "UPDATE source_files SET detected_account_name = ?, detected_account_number = ? WHERE id = ?",
                (normalize_name(first.get("account_name")),
                 account_identity_service.canonical_number(first.get("account_number"), first.get("card_number")),
                 source_file["id"]),
            )
        return {"account_count": account_count, "alias_count": alias_count}

    @staticmethod
    def _find_owner(conn, project_id: str, account_name: str | None) -> tuple[str | None, str | None]:
        if not account_name:
            return None, None
        person = conn.execute(
            "SELECT id FROM project_people WHERE project_id = ? AND person_name = ? LIMIT 1",
            (project_id, account_name),
        ).fetchone()
        if person:
            return "person", person["id"]
        company = conn.execute(
            "SELECT id FROM project_companies WHERE project_id = ? AND company_name = ? LIMIT 1",
            (project_id, account_name),
        ).fetchone()
        return ("company", company["id"]) if company else (None, None)


account_material_service = AccountMaterialService()
