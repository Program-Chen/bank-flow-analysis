from dataclasses import dataclass
from decimal import Decimal

from app.db.duckdb import get_duckdb_connection
from app.services.account_identity_service import account_identity_service
from app.services.analysis_scope_service import analysis_scope_service
from app.services.extended_field_service import extended_field_service
from app.services.project_service import project_service
from app.services.log_service import write_operation_log
from app.utils.export import export_path, preserve_excel_text


@dataclass(frozen=True)
class AnalysisField:
    key: str
    label: str
    expression: str
    category: str
    description: str
    unknown_label: str = "未识别"


FIELDS = (
    AnalysisField("account_name", "本方户名", "account_name", "账户信息", "银行流水中的本方开户名称"),
    AnalysisField("account_number", "本方账号", "account_number", "账户信息", "银行用于记录交易的本方账号"),
    AnalysisField("card_number", "本方卡号", "card_number", "账户信息", "银行材料中单独提供的银行卡号"),
    AnalysisField("bank_name", "开户银行", "bank_name", "账户信息", "本方开户银行"),
    AnalysisField("currency", "币种", "CASE WHEN UPPER(TRIM(currency)) IN ('CNY', 'RMB') OR TRIM(currency) = '人民币' THEN '人民币' ELSE currency END", "账户信息", "已将CNY、RMB和人民币统一为人民币"),
    AnalysisField("debit_credit_flag", "借贷标志", "debit_credit_flag", "交易信息", "银行原始借贷方向标志"),
    AnalysisField("counterparty_name", "交易对手名称", "counterparty_name", "交易对手", "标准化后的交易对手名称"),
    AnalysisField(
        "counterparty_account",
        "交易对手账号",
        analysis_scope_service.account_reference_expression("counterparty_account", "counterparty_card_number"),
        "交易对手",
        "交易对手银行账号或银行卡号",
    ),
    AnalysisField("original_counterparty_name", "原始对方户名", "original_counterparty_name", "交易对手", "银行材料中的原始对方名称，未经标准化"),
    AnalysisField("counterparty_bank", "对方开户行", "counterparty_bank", "交易对手", "交易对手开户银行"),
    AnalysisField("transaction_summary", "交易摘要", "transaction_summary", "交易信息", "银行原始摘要或附言"),
    AnalysisField("transaction_channel", "交易渠道", "transaction_channel", "交易信息", "柜台、ATM、网银、手机银行等渠道"),
    AnalysisField("transaction_branch", "交易网点", "transaction_branch", "交易信息", "办理交易的银行网点或地点"),
    AnalysisField("transaction_location", "交易地点", "transaction_location", "交易信息", "交易发生地区、地址或对方账户归属地"),
    AnalysisField("terminal_number", "终端编号", "terminal_number", "设备信息", "ATM、柜员或商户终端编号"),
    AnalysisField("ip_address", "IP地址", "ip_address", "设备信息", "交易或登录IP地址"),
    AnalysisField("mac_address", "MAC地址", "mac_address", "设备信息", "交易设备MAC地址"),
    AnalysisField("weekday_name", "星期", "weekday_name", "时间信息", "交易日期对应的星期"),
    AnalysisField("day_type", "工作日类型", "day_type", "时间信息", "自然工作日或周末，不直接等同于法定节假日"),
    AnalysisField("transaction_category", "交易分类", "transaction_category", "资金分析", "根据来源、去向、摘要和渠道形成的辅助分类"),
    AnalysisField("channel_category", "渠道分类", "channel_category", "资金分析", "统一后的柜台、ATM、网银、支付平台等渠道"),
    AnalysisField("internal_transfer_status", "内部划转状态", "internal_transfer_status", "资金分析", "明确内部划转、疑似内部划转或外部交易"),
    AnalysisField("memo1", "扩展备注一", "memo1", "原始扩展", "银行材料保留的第一个扩展备注字段"),
    AnalysisField("memo2", "扩展备注二", "memo2", "原始扩展", "银行材料保留的第二个扩展备注字段"),
    AnalysisField("voucher_number", "凭证号", "voucher_number", "证据字段", "银行凭证编号"),
    AnalysisField("bank_serial_number", "银行流水号", "bank_serial_number", "证据字段", "银行交易流水编号"),
    AnalysisField("verification_status", "数据状态", "verification_status", "数据质量", "自动通过、人工已复核或待复核"),
    AnalysisField("direct_source_type", "资金来源", "COALESCE(NULLIF(source_manual_type, ''), direct_source_type)", "资金分析", "入账资金的直接来源分类"),
    AnalysisField("fund_nature", "资金性质", "fund_nature", "资金分析", "工资、经营、借款、退款等经济性质"),
    AnalysisField("direct_destination_type", "资金去向", "direct_destination_type", "资金分析", "出账资金的直接去向分类"),
    AnalysisField("fund_use_nature", "资金用途", "fund_use_nature", "资金分析", "消费、经营、投资、还款等用途"),
)

FIELD_MAP = {field.key: field for field in FIELDS}
COUNTERPARTY_FIELDS = {"counterparty_name", "counterparty_account", "counterparty_bank"}


class StatisticsService:
    def export_xlsx(
        self,
        project_id: str,
        mode: str,
        scope_type: str = "project",
        scope_id: str | None = None,
        field_key: str = "counterparty_name",
        granularity: str = "month",
        start_date: str | None = None,
        end_date: str | None = None,
        direction: str | None = None,
        include_unknown: bool = False,
        include_internal: bool = False,
        include_platform: bool = False,
    ):
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter

        project = project_service.get_project(project_id)
        if not project:
            raise ValueError("项目不存在")
        if mode == "time":
            result = self.time_statistics(project_id, granularity, scope_type, scope_id, start_date, end_date, direction)
            title = "时间统计"
        elif mode == "field":
            result = self.field_statistics(project_id, field_key, scope_type, scope_id, start_date, end_date, direction, include_unknown, include_internal, include_platform, 2000)
            title = result["field"]["label"]
        else:
            raise ValueError("不支持的统计导出类型")
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = title[:31]
        sheet.append(["统计范围", scope_type, "范围值", scope_id or "整个项目", "开始日期", start_date or "", "结束日期", end_date or "", "方向", direction or "全部"])
        sheet.append(["统计内容", "交易笔数", "收入金额", "支出金额", "收支差额", "最大单笔", "首次交易", "最后交易"])
        for cell in sheet[2]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="0B63CE")
        for item in result["items"]:
            sheet.append([item.get(key) for key in ("value", "transaction_count", "income_amount", "expense_amount", "net_amount", "max_amount", "first_date", "last_date")])
        sheet.freeze_panes = "A3"
        sheet.auto_filter.ref = f"A2:H{sheet.max_row}"
        for column in sheet.columns:
            width = max(len(str(cell.value or "")) for cell in column[:100])
            sheet.column_dimensions[get_column_letter(column[0].column)].width = min(max(width + 2, 12), 34)
        path = export_path(project["project_code"], title, "xlsx")
        preserve_excel_text(workbook)
        workbook.save(path)
        write_operation_log(project_id=project_id, user_id=None, action_type="export_statistics", target_type="statistics", target_id=project_id, detail={"mode": mode, "field_key": field_key, "granularity": granularity, "filename": path.name})
        return path

    def catalog(
        self,
        project_id: str,
        scope_type: str = "project",
        scope_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        direction: str | None = None,
    ) -> dict:
        extended_field_service.enrich_project(project_id)
        where, params = self._scope_where(project_id, scope_type, scope_id, start_date, end_date, direction)
        select_parts = ["COUNT(*) AS total_count"]
        for field in FIELDS:
            select_parts.append(
                f"COUNT(*) FILTER (WHERE NULLIF(TRIM(CAST({field.expression} AS VARCHAR)), '') IS NOT NULL) AS {field.key}_filled"
            )
        with get_duckdb_connection() as conn:
            row = conn.execute(f"SELECT {', '.join(select_parts)} FROM transactions WHERE {where}", params).fetchone()
        total = int(row[0] or 0)
        items = []
        for index, field in enumerate(FIELDS, start=1):
            filled = int(row[index] or 0)
            items.append({
                "key": field.key,
                "label": field.label,
                "category": field.category,
                "description": field.description,
                "filled_count": filled,
                "missing_count": max(0, total - filled),
                "coverage": round(filled / total, 4) if total else 0,
                "available": filled > 0,
            })
        return {
            "transaction_count": total,
            "fields": items,
            "notice": "字段覆盖率按当前分析范围内已通过校验或人工复核的流水计算；没有数据的字段不会进入统计结果。",
        }

    def field_statistics(
        self,
        project_id: str,
        field_key: str,
        scope_type: str = "project",
        scope_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        direction: str | None = None,
        include_unknown: bool = False,
        include_internal: bool = False,
        include_platform: bool = False,
        limit: int = 500,
    ) -> dict:
        extended_field_service.enrich_project(project_id)
        field = self._field(field_key)
        where, params = self._field_where(
            project_id, field, scope_type, scope_id, start_date, end_date, direction,
            include_unknown, include_internal, include_platform,
        )
        limit = min(max(limit, 20), 2000)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT COALESCE(NULLIF(TRIM(CAST({field.expression} AS VARCHAR)), ''), ?) AS value,
                       COUNT(*) AS transaction_count,
                       SUM(COALESCE(income_amount, 0)) AS income_amount,
                       SUM(COALESCE(expense_amount, 0)) AS expense_amount,
                       SUM(COALESCE(income_amount, 0) - COALESCE(expense_amount, 0)) AS net_amount,
                       MAX(GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0))) AS max_amount,
                       MIN(transaction_date) AS first_date,
                       MAX(transaction_date) AS last_date
                FROM transactions
                WHERE {where}
                GROUP BY 1
                ORDER BY (SUM(COALESCE(income_amount, 0)) + SUM(COALESCE(expense_amount, 0))) DESC,
                         transaction_count DESC
                LIMIT ?
                """,
                [field.unknown_label, *params, limit],
            ).fetchall()
        items = [self._stat_row(row) for row in rows]
        return {
            "field": {"key": field.key, "label": field.label, "description": field.description},
            "items": items,
            "summary": self._summary(items),
            "notice": "交易对手字段默认排除内部账户、同名账户及支付清算渠道；可手动显示以核对原始记录。" if field_key in COUNTERPARTY_FIELDS else None,
        }

    def time_statistics(
        self,
        project_id: str,
        granularity: str = "month",
        scope_type: str = "project",
        scope_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        direction: str | None = None,
    ) -> dict:
        extended_field_service.enrich_project(project_id)
        expressions = {
            "day": "STRFTIME(transaction_date, '%Y-%m-%d')",
            "month": "STRFTIME(transaction_date, '%Y-%m')",
            "year": "STRFTIME(transaction_date, '%Y')",
            "weekday": "CASE DAYOFWEEK(transaction_date) WHEN 0 THEN '7 周日' WHEN 1 THEN '1 周一' WHEN 2 THEN '2 周二' WHEN 3 THEN '3 周三' WHEN 4 THEN '4 周四' WHEN 5 THEN '5 周五' ELSE '6 周六' END",
            "workday": "CASE WHEN DAYOFWEEK(transaction_date) IN (0, 6) THEN '周末' ELSE '工作日' END",
        }
        if granularity not in expressions:
            raise ValueError("不支持的时间统计维度")
        where, params = self._scope_where(project_id, scope_type, scope_id, start_date, end_date, direction)
        where += " AND transaction_date IS NOT NULL"
        expression = expressions[granularity]
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT {expression} AS value, COUNT(*) AS transaction_count,
                       SUM(COALESCE(income_amount, 0)) AS income_amount,
                       SUM(COALESCE(expense_amount, 0)) AS expense_amount,
                       SUM(COALESCE(income_amount, 0) - COALESCE(expense_amount, 0)) AS net_amount,
                       MAX(GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0))) AS max_amount,
                       MIN(transaction_date) AS first_date, MAX(transaction_date) AS last_date
                FROM transactions WHERE {where}
                GROUP BY 1 ORDER BY 1
                """,
                params,
            ).fetchall()
        items = [self._stat_row(row) for row in rows]
        return {
            "granularity": granularity,
            "items": items,
            "summary": self._summary(items),
            "notice": "工作日/周末按自然星期计算；法定节假日和调休安排尚未配置时，不把周末交易直接视为风险。" if granularity == "workday" else None,
        }

    def drilldown(
        self,
        project_id: str,
        scope_type: str,
        scope_id: str | None,
        field_key: str | None = None,
        value: str | None = None,
        granularity: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        direction: str | None = None,
        limit: int = 300,
        offset: int = 0,
        include_unknown: bool = True,
        include_internal: bool = True,
        include_platform: bool = True,
    ) -> dict:
        extended_field_service.enrich_project(project_id)
        if field_key:
            field = self._field(field_key)
            where, params = self._field_where(
                project_id, field, scope_type, scope_id, start_date, end_date, direction,
                include_unknown, include_internal, include_platform,
            )
            if value == field.unknown_label:
                where += f" AND (NULLIF(TRIM(CAST({field.expression} AS VARCHAR)), '') IS NULL OR TRIM(CAST({field.expression} AS VARCHAR)) = ?)"
                params.append(value)
            else:
                where += f" AND TRIM(CAST({field.expression} AS VARCHAR)) = ?"
                params.append(value)
        else:
            where, params = self._scope_where(project_id, scope_type, scope_id, start_date, end_date, direction)
        if granularity and value:
            time_where, time_params = self._time_bucket_filter(granularity, value)
            where += f" AND {time_where}"
            params.extend(time_params)
        limit = min(max(limit, 20), 1000)
        offset = max(offset, 0)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT transaction_id, source_file_id, source_page, source_row,
                       transaction_date, transaction_time, account_name, account_number,
                       income_amount, expense_amount, balance, counterparty_name,
                       COALESCE(NULLIF(counterparty_account, ''), counterparty_card_number) AS counterparty_account,
                       counterparty_card_number, counterparty_bank, transaction_summary,
                       verification_status
                FROM transactions WHERE {where}
                ORDER BY transaction_date DESC NULLS LAST, transaction_time DESC NULLS LAST,
                         source_file_id, source_row DESC NULLS LAST, transaction_id
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
            columns = [item[0] for item in conn.description]
            total = conn.execute(f"SELECT COUNT(*) FROM transactions WHERE {where}", params).fetchone()[0]
        return {"items": [dict(zip(columns, row)) for row in rows], "total": total, "limit": limit, "offset": offset}

    @staticmethod
    def infer_account_type(account_number: str, account_name: str | None = None) -> dict:
        return account_identity_service.infer_account_type(account_number, account_name)

    def _scope_where(self, project_id, scope_type, scope_id, start_date, end_date, direction):
        where, params, _ = analysis_scope_service.transaction_where(
            project_id,
            scope_type,
            scope_id,
            start_date=start_date,
            end_date=end_date,
            direction=direction,
        )
        return where, params

    def _field_where(
        self, project_id, field, scope_type, scope_id, start_date, end_date, direction,
        include_unknown, include_internal, include_platform,
    ):
        where, params, scope = analysis_scope_service.transaction_where(
            project_id, scope_type, scope_id, start_date=start_date, end_date=end_date, direction=direction,
        )
        extra = []
        if not include_unknown:
            extra.append(f"NULLIF(TRIM(CAST({field.expression} AS VARCHAR)), '') IS NOT NULL")
        if field.key in COUNTERPARTY_FIELDS and not include_internal:
            accounts = scope.accounts if scope.scope_type == "project" else scope.internal_accounts
            if accounts:
                placeholders = ", ".join("?" for _ in accounts)
                reference = analysis_scope_service.account_reference_expression("counterparty_account", "counterparty_card_number")
                extra.append(f"{reference} NOT IN ({placeholders})")
                params.extend(sorted(accounts))
            if scope.names:
                placeholders = ", ".join("?" for _ in scope.names)
                extra.append(f"COALESCE(REGEXP_REPLACE(counterparty_name, '\\s+', '', 'g'), '') NOT IN ({placeholders})")
                params.extend(sorted(scope.names))
        if field.key in COUNTERPARTY_FIELDS and not include_platform:
            extra.append(
                "NOT REGEXP_MATCHES(COALESCE(counterparty_name, ''), "
                "'(财付通|微信支付|支付宝|余额宝|网联|银联|合众易宝|京东支付|快钱支付|库存现金|^现金$|现金存入|现金支取|ATM取现|柜面取现)')"
            )
        return where + (" AND " + " AND ".join(extra) if extra else ""), params

    def _scope_identity(self, project_id: str, scope_type: str, scope_id: str | None) -> tuple[set[str], set[str]]:
        scope = analysis_scope_service.resolve(project_id, scope_type, scope_id)
        accounts = scope.accounts if scope.scope_type == "project" else scope.internal_accounts
        return set(accounts), set(scope.names)

    @staticmethod
    def _field(key: str) -> AnalysisField:
        field = FIELD_MAP.get(key)
        if not field:
            raise ValueError("不支持的统计字段")
        return field

    @staticmethod
    def _stat_row(row) -> dict:
        return {
            "value": str(row[0]),
            "transaction_count": int(row[1] or 0),
            "income_amount": str(row[2] or 0),
            "expense_amount": str(row[3] or 0),
            "net_amount": str(row[4] or 0),
            "max_amount": str(row[5] or 0),
            "first_date": str(row[6]) if row[6] else None,
            "last_date": str(row[7]) if row[7] else None,
        }

    @staticmethod
    def _summary(items: list[dict]) -> dict:
        return {
            "group_count": len(items),
            "transaction_count": sum(item["transaction_count"] for item in items),
            "income_amount": f"{sum((Decimal(item['income_amount']) for item in items), Decimal(0)):.2f}",
            "expense_amount": f"{sum((Decimal(item['expense_amount']) for item in items), Decimal(0)):.2f}",
        }

    @staticmethod
    def _time_bucket_filter(granularity: str, value: str) -> tuple[str, list]:
        if granularity == "day":
            return "STRFTIME(transaction_date, '%Y-%m-%d') = ?", [value]
        if granularity == "month":
            return "STRFTIME(transaction_date, '%Y-%m') = ?", [value]
        if granularity == "year":
            return "STRFTIME(transaction_date, '%Y') = ?", [value]
        if granularity == "weekday":
            number = value.split(" ", 1)[0]
            day_number = 0 if number == "7" else int(number)
            return "DAYOFWEEK(transaction_date) = ?", [day_number]
        if granularity == "workday":
            return ("DAYOFWEEK(transaction_date) IN (0, 6)", []) if value == "周末" else ("DAYOFWEEK(transaction_date) NOT IN (0, 6)", [])
        raise ValueError("不支持的时间统计维度")


statistics_service = StatisticsService()
