import json
from dataclasses import dataclass

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.services.account_identity_service import account_identity_service
from app.services.cleaning_service import normalize_name


ANALYSIS_STATUSES = ("auto_pass", "reviewed")
PROFILE_ANALYSIS_STATUSES = (*ANALYSIS_STATUSES, "needs_review")


@dataclass(frozen=True)
class AnalysisScope:
    scope_type: str
    scope_id: str | None
    accounts: frozenset[str]
    internal_accounts: frozenset[str]
    names: frozenset[str]
    label: str


class AnalysisScopeService:
    """统一解析各页面和算法使用的项目、人员、单位及账户范围。"""

    supported_scope_types = frozenset({"project", "person", "organization", "company", "account"})

    def resolve(self, project_id: str, scope_type: str = "project", scope_id: str | None = None) -> AnalysisScope:
        normalized_type = "organization" if scope_type == "company" else scope_type
        if normalized_type not in self.supported_scope_types:
            raise ValueError("不支持的分析范围")
        if normalized_type != "project" and not scope_id:
            return AnalysisScope(normalized_type, scope_id, frozenset(), frozenset(), frozenset(), "未选择分析对象")
        if normalized_type == "project":
            return self._project_scope(project_id)
        if normalized_type in {"person", "organization"}:
            return self._entity_scope(project_id, normalized_type, str(scope_id))
        return self._account_scope(project_id, str(scope_id))

    def transaction_where(
        self,
        project_id: str,
        scope_type: str = "project",
        scope_id: str | None = None,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        direction: str | None = None,
        table_alias: str = "",
        statuses: tuple[str, ...] = ANALYSIS_STATUSES,
    ) -> tuple[str, list[object], AnalysisScope]:
        scope = self.resolve(project_id, scope_type, scope_id)
        prefix = f"{table_alias}." if table_alias else ""
        placeholders = ", ".join("?" for _ in statuses)
        conditions = [f"{prefix}project_id = ?", f"{prefix}verification_status IN ({placeholders})"]
        params: list[object] = [project_id, *statuses]
        if scope.scope_type != "project":
            account_sql, account_params = self.account_condition(scope.accounts, table_alias=table_alias)
            conditions.append(account_sql)
            params.extend(account_params)
        if start_date:
            conditions.append(f"{prefix}transaction_date >= ?")
            params.append(start_date)
        if end_date:
            conditions.append(f"{prefix}transaction_date <= ?")
            params.append(end_date)
        if direction == "income":
            conditions.append(f"COALESCE({prefix}income_amount, 0) > 0")
        elif direction == "expense":
            conditions.append(f"COALESCE({prefix}expense_amount, 0) > 0")
        return " AND ".join(conditions), params, scope

    @classmethod
    def account_condition(cls, accounts, *, table_alias: str = "") -> tuple[str, list[object]]:
        normalized = sorted({
            account_identity_service.normalize_number(item)
            for item in accounts
            if account_identity_service.normalize_number(item)
        })
        if not normalized:
            return "1 = 0", []
        placeholders = ", ".join("?" for _ in normalized)
        # 标准流水在入库和人工修改时已经清洗账号。这里直接匹配才能使用索引，
        # 避免每次打开页面都对项目全部流水逐行执行正则替换。
        prefix = f"{table_alias}." if table_alias else ""
        account_expression = f"COALESCE({prefix}account_number, '')"
        card_expression = f"COALESCE({prefix}card_number, '')"
        expression = (
            f"({account_expression} IN ({placeholders}) "
            f"OR {card_expression} IN ({placeholders}))"
        )
        return expression, [*normalized, *normalized]

    @staticmethod
    def normalized_account_expression(field: str, *, table_alias: str = "") -> str:
        """返回统一的账号清洗 SQL，供所有分析页面复用。"""
        prefix = f"{table_alias}." if table_alias else ""
        return f"REGEXP_REPLACE(COALESCE({prefix}{field}, ''), '[\\s-]', '', 'g')"

    @classmethod
    def account_reference_expression(
        cls,
        primary_field: str,
        alternate_field: str,
        *,
        table_alias: str = "",
    ) -> str:
        """优先使用银行账号，缺失时使用银行卡号，避免同一账户在不同页面口径不一。"""
        primary = cls.normalized_account_expression(primary_field, table_alias=table_alias)
        alternate = cls.normalized_account_expression(alternate_field, table_alias=table_alias)
        return f"COALESCE(NULLIF({primary}, ''), NULLIF({alternate}, ''), '')"

    def _project_scope(self, project_id: str) -> AnalysisScope:
        with get_duckdb_connection() as conn:
            transaction_rows = conn.execute(
                """SELECT DISTINCT account_number, card_number, account_name
                   FROM transactions WHERE project_id = ?""",
                [project_id],
            ).fetchall()
        with get_sqlite_connection() as conn:
            account_rows = conn.execute(
                """SELECT pa.account_number, pa.card_number, pa.account_name,
                          COALESCE(pp.person_name, pc.company_name, pa.account_name, '') AS owner_name
                   FROM project_accounts pa
                   LEFT JOIN project_people pp ON pp.id = pa.owner_entity_id AND pa.owner_entity_type = 'person'
                   LEFT JOIN project_companies pc ON pc.id = pa.owner_entity_id AND pa.owner_entity_type = 'company'
                   WHERE pa.project_id = ?""",
                (project_id,),
            ).fetchall()
        accounts = self._account_values(transaction_rows, (0, 1)) | self._account_values(account_rows, (0, 1))
        names = self._name_values(transaction_rows, (2,)) | self._name_values(account_rows, (2, 3))
        # 项目范围没有单一“本人”，不能把所有已导入账户都当作同一主体的内部账户。
        return AnalysisScope("project", None, frozenset(accounts), frozenset(), frozenset(names), "整个项目")

    def _entity_scope(self, project_id: str, scope_type: str, scope_id: str) -> AnalysisScope:
        owner_type = "person" if scope_type == "person" else "company"
        with get_sqlite_connection() as conn:
            account_rows = conn.execute(
                """SELECT account_number, card_number, account_name
                   FROM project_accounts
                   WHERE project_id = ? AND owner_entity_type = ? AND owner_entity_id = ?""",
                (project_id, owner_type, scope_id),
            ).fetchall()
            if scope_type == "person":
                entity = conn.execute(
                    "SELECT person_name AS name, aliases AS aliases FROM project_people WHERE project_id = ? AND id = ?",
                    (project_id, scope_id),
                ).fetchone()
            else:
                entity = conn.execute(
                    "SELECT company_name AS name, short_name AS aliases FROM project_companies WHERE project_id = ? AND id = ?",
                    (project_id, scope_id),
                ).fetchone()
        accounts = self._account_values(account_rows, (0, 1))
        names = self._name_values(account_rows, (2,))
        display_name = "所选人员" if scope_type == "person" else "所选单位"
        if entity:
            display_name = str(entity["name"] or display_name)
            names.add(self._clean_name(display_name))
            aliases = entity["aliases"]
            if scope_type == "person":
                try:
                    names.update(self._clean_name(item) for item in json.loads(aliases or "[]") if self._clean_name(item))
                except (TypeError, json.JSONDecodeError):
                    pass
            elif self._clean_name(aliases):
                names.add(self._clean_name(aliases))
        label = f"{display_name}的全部账户"
        return AnalysisScope(scope_type, scope_id, frozenset(accounts), frozenset(accounts), frozenset(name for name in names if name), label)

    def _account_scope(self, project_id: str, scope_id: str) -> AnalysisScope:
        selected = account_identity_service.normalize_number(scope_id)
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                """SELECT account_number, card_number, account_name, owner_entity_type, owner_entity_id
                   FROM project_accounts WHERE project_id = ?""",
                (project_id,),
            ).fetchall()
        selected_rows = [row for row in rows if selected in self._row_account_values(row, (0, 1))]
        owner_keys = {
            (row["owner_entity_type"], row["owner_entity_id"])
            for row in selected_rows if row["owner_entity_id"]
        }
        internal_rows = [
            row for row in rows
            if owner_keys and (row["owner_entity_type"], row["owner_entity_id"]) in owner_keys
        ] or selected_rows
        accounts = self._account_values(selected_rows, (0, 1)) or ({selected} if selected else set())
        internal_accounts = self._account_values(internal_rows, (0, 1)) or set(accounts)
        names = self._name_values(selected_rows, (2,))
        masked = f"****{selected[-4:]}" if len(selected) > 4 else selected or "未识别"
        return AnalysisScope("account", scope_id, frozenset(accounts), frozenset(internal_accounts), frozenset(names), f"账户 {masked}")

    @classmethod
    def _row_account_values(cls, row, indexes: tuple[int, ...]) -> set[str]:
        return {
            normalized
            for index in indexes
            if (normalized := account_identity_service.normalize_number(row[index]))
        }

    @classmethod
    def _account_values(cls, rows, indexes: tuple[int, ...]) -> set[str]:
        result: set[str] = set()
        for row in rows:
            result.update(cls._row_account_values(row, indexes))
        return result

    @staticmethod
    def _clean_name(value) -> str:
        return "".join(str(normalize_name(value) or "").split())

    @classmethod
    def _name_values(cls, rows, indexes: tuple[int, ...]) -> set[str]:
        return {
            name
            for row in rows
            for index in indexes
            if (name := cls._clean_name(row[index]))
        }


analysis_scope_service = AnalysisScopeService()
