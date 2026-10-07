import json

from app.db.duckdb import get_duckdb_connection
from app.db.duckdb_bulk import bulk_update
from app.db.sqlite import get_sqlite_connection
from app.services.log_service import write_operation_log


class FundSourceService:
    def classify_file(self, project_id: str, source_file_id: str) -> int:
        return self._classify(project_id, "source_file_id = ?", [source_file_id])

    def classify_project(self, project_id: str) -> int:
        return self._classify(project_id, "1 = 1", [])

    def classify_transaction(self, project_id: str, transaction_id: str) -> int:
        return self._classify(project_id, "transaction_id = ?", [transaction_id])

    def _classify(self, project_id: str, extra_condition: str, extra_params: list) -> int:
        ownership = self._account_ownership(project_id)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""SELECT transaction_id, account_number, account_name, bank_name, income_amount, expense_amount,
                           counterparty_name, counterparty_account, counterparty_bank,
                           transaction_summary, transaction_channel, original_fields_json
                    FROM transactions WHERE project_id = ? AND {extra_condition}""",
                [project_id, *extra_params],
            ).fetchall()
            updates = []
            for row in rows:
                result = self._classify_transaction(row, ownership)
                destination = self._classify_destination(row, ownership)
                updates.append([
                    result["direct_type"], result["subtype"], result["nature"], result["final_source"],
                    result["trace_status"], result["confidence"], result["basis"], result["rule_code"],
                    destination["direct_type"], destination["subtype"], destination["nature"], destination["final_destination"],
                    destination["trace_status"], destination["confidence"], destination["basis"], destination["rule_code"],
                    row[0], project_id,
                ])
            if updates:
                columns = [
                    "direct_source_type", "direct_source_subtype", "fund_nature", "final_source", "source_trace_status",
                    "source_confidence", "source_basis", "source_rule_code", "direct_destination_type",
                    "direct_destination_subtype", "fund_use_nature", "final_destination", "destination_trace_status",
                    "destination_confidence", "destination_basis", "destination_rule_code", "transaction_id", "project_id",
                ]
                bulk_update(conn, "transactions", columns, ["transaction_id", "project_id"], updates)
        return len(updates)

    @staticmethod
    def _account_ownership(project_id: str) -> dict[str, dict]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                """SELECT account_number, bank_name, owner_entity_type, owner_entity_id
                   FROM project_accounts WHERE project_id = ?""",
                (project_id,),
            ).fetchall()
        return {str(row["account_number"]): dict(row) for row in rows if row["account_number"]}

    def _classify_transaction(self, row: tuple, ownership: dict[str, dict]) -> dict:
        _, account, account_name, bank, income, expense, counterparty, counterparty_account, counterparty_bank, summary, channel, raw_json = row
        if float(income or 0) <= 0:
            return self._result("-", "支出交易", "资金支出", "-", "不适用", 1.0, "该笔为支出交易，不适用资金来源分类", "SOURCE_OUTGOING")

        try:
            raw = json.loads(raw_json or "{}")
        except (TypeError, json.JSONDecodeError):
            raw = {}
        raw_type = str(raw.get("交易类型") or raw.get("业务类型") or "")
        text = " ".join(str(value or "") for value in (counterparty, counterparty_bank, summary, channel, raw_type))
        account = str(account or "").strip()
        cp_account = str(counterparty_account or "").strip()

        current_owner = ownership.get(account) or {}
        cp_owner = ownership.get(cp_account) or {}
        same_owner = bool(cp_account and cp_account != account and current_owner.get("owner_entity_id") and current_owner.get("owner_entity_id") == cp_owner.get("owner_entity_id"))
        if same_owner:
            subtype = "本人同银行账户转入" if bank and cp_owner.get("bank_name") == bank else "本人跨账户转入"
            return self._result("本人账户转入", subtype, "本人资金内部划转", "待继续追溯上游账户", "未穿透", 0.98, "交易对手账号精确匹配同一账户所有人的其他账户", "SOURCE_OWN_ACCOUNT")
        if cp_account and cp_account != account and counterparty and str(counterparty).strip() == str(account_name or "").strip():
            return self._result("本人账户转入", "疑似本人其他账户转入", "本人资金内部划转", "待核实账号归属并继续追溯", "未穿透", 0.86, "交易对手户名与本方开户名完全一致，但对手账号尚未纳入账户库", "SOURCE_SAME_NAME_ACCOUNT")

        if any(word in text for word in ("结息", "利息", "存息")):
            return self._result("投资理财类", "存款利息", "投资收益", counterparty or "开户银行", "直接来源", 0.94, "交易摘要或交易类型包含结息/利息", "SOURCE_INTEREST")
        if cp_account and cp_account == account:
            return self._result("本账户内部入账", "银行内部记账", "账户内部资金", "当前账户", "直接来源", 0.9, "交易对手账号与本方账号完全相同", "SOURCE_SAME_ACCOUNT")
        if any(word in text for word in ("现金", "存现", "现存", "ATM存款", "柜面存款")) or str(summary or "").strip() == "存款":
            subtype = "ATM现金存款" if "ATM" in text else "银行柜台或其他现金存入"
            return self._result("现金存入", subtype, "现金来源待核实", "现金实际提供人待查", "无法穿透", 0.82, "交易摘要、渠道或交易类型包含现金存入特征", "SOURCE_CASH")

        platform_rules = (
            (("财付通", "微信支付", "微信零钱", "微信"), "微信提现/结算"),
            (("支付宝", "网商银行", "蚂蚁"), "支付宝提现/结算"),
            (("银联商务", "拉卡拉", "通联支付", "云闪付"), "支付机构结算"),
            (("京东支付", "京东金融"), "京东支付转入"),
        )
        for keywords, subtype in platform_rules:
            if any(word in text for word in keywords):
                nature = "经营结算" if any(word in text for word in ("商户", "结算", "收单")) else "支付平台资金转入"
                return self._result("支付平台提现", subtype, nature, "平台上游真实来源待继续穿透", "部分穿透", 0.82, f"对手方或摘要命中支付平台特征：{subtype}", "SOURCE_PAYMENT_PLATFORM")

        keyword_rules = (
            (("工资", "薪酬", "代发", "奖金", "绩效", "津贴"), "工资劳务", "工资/奖金/津贴", "劳动报酬", "SOURCE_SALARY", 0.9),
            (("报销", "差旅", "备用金", "垫付"), "单位支付", "报销或备用金", "费用返还", "SOURCE_REIMBURSEMENT", 0.82),
            (("贷款", "放款", "借款", "借呗", "微粒贷", "消费贷"), "借款融资", "贷款或借款转入", "负债性资金", "SOURCE_LOAN", 0.86),
            (("赎回", "理财到期", "基金", "证券转出", "银证转账"), "投资理财类", "理财或投资赎回", "投资本金及收益", "SOURCE_INVESTMENT", 0.84),
            (("退款", "退货", "退费", "退回", "返还", "退税"), "退款返还", "退款或返还", "原支出资金回流", "SOURCE_REFUND", 0.85),
            (("货款", "工程款", "服务费", "项目款", "销售", "租金", "承包"), "经营收入", "经营或商业收入", "经营性资金", "SOURCE_BUSINESS", 0.8),
            (("养老金", "社保", "公积金", "补贴", "财政", "救助"), "政府社保", "社会保障或政府款项", "保障/财政资金", "SOURCE_GOVERNMENT", 0.84),
            (("保险", "理赔", "赔偿", "补偿", "执行款"), "赔偿保障", "保险赔付或补偿", "赔付/补偿资金", "SOURCE_COMPENSATION", 0.8),
        )
        for keywords, direct_type, subtype, nature, code, confidence in keyword_rules:
            matched = next((word for word in keywords if word in text), None)
            if matched:
                return self._result(direct_type, subtype, nature, counterparty or "直接转入方", "直接来源", confidence, f"摘要、渠道或对手方命中关键词“{matched}”", code)

        if cp_account or counterparty:
            is_company = any(word in str(counterparty or "") for word in ("公司", "集团", "银行", "支行", "信用社", "中心", "委员会", "合作社", "财政", "政府"))
            direct_type = "企业或组织转入" if is_company else "他人转账"
            subtype = "用途不明的企业转入" if is_company else "用途不明的个人转入"
            return self._result(direct_type, subtype, "用途待核实", counterparty or cp_account, "直接来源", 0.66 if cp_account else 0.52, "根据交易对手名称和账号识别，经济性质缺少明确依据", "SOURCE_DIRECT_TRANSFER")
        return self._result("来源不明", "缺少交易对手信息", "用途待核实", "未知", "未穿透", 0.3, "当前流水缺少对方名称、账号及明确摘要", "SOURCE_UNKNOWN")

    def _classify_destination(self, row: tuple, ownership: dict[str, dict]) -> dict:
        _, account, account_name, bank, income, expense, counterparty, counterparty_account, counterparty_bank, summary, channel, raw_json = row
        if float(expense or 0) <= 0:
            return self._destination_result("-", "收入交易", "资金收入", "-", "不适用", 1.0, "该笔为收入交易", "DESTINATION_INCOMING")
        try:
            raw = json.loads(raw_json or "{}")
        except (TypeError, json.JSONDecodeError):
            raw = {}
        raw_type = str(raw.get("交易类型") or raw.get("业务类型") or "")
        text = " ".join(str(value or "") for value in (counterparty, counterparty_bank, summary, channel, raw_type))
        account, cp_account = str(account or "").strip(), str(counterparty_account or "").strip()
        current_owner, cp_owner = ownership.get(account) or {}, ownership.get(cp_account) or {}
        same_owner = bool(cp_account and cp_account != account and current_owner.get("owner_entity_id") and current_owner.get("owner_entity_id") == cp_owner.get("owner_entity_id"))
        if same_owner:
            subtype = "本人同银行账户转出" if bank and cp_owner.get("bank_name") == bank else "本人跨账户转出"
            return self._destination_result("本人账户转出", subtype, "本人资金内部划转", "待继续追踪下游账户", "未穿透", 0.98, "交易对手账号精确匹配同一所有人其他账户", "DESTINATION_OWN_ACCOUNT")
        if cp_account and cp_account != account and counterparty and str(counterparty).strip() == str(account_name or "").strip():
            return self._destination_result("本人账户转出", "疑似本人其他账户转出", "本人资金内部划转", "待核实账号归属并继续追踪", "未穿透", 0.86, "对手户名与本方开户名一致", "DESTINATION_SAME_NAME_ACCOUNT")
        if any(word in text for word in ("取现", "现金", "ATM取款", "柜面取款")):
            return self._destination_result("现金取出", "ATM或柜面取现", "现金用途待核实", "现金实际使用人待查", "无法穿透", 0.86, "摘要、渠道或交易类型命中取现特征", "DESTINATION_CASH")
        rules = (
            (("财付通", "微信支付", "支付宝", "网商银行", "云闪付"), "支付平台支出", "支付、充值或平台转出", "DESTINATION_PAYMENT", 0.82),
            (("理财", "基金", "证券", "银证转账", "保险"), "投资理财", "投资或资产转换", "DESTINATION_INVESTMENT", 0.84),
            (("还款", "贷款", "本息", "借款"), "债务偿还", "还本付息或个人还款", "DESTINATION_REPAYMENT", 0.84),
            (("POS", "消费", "商户", "购物"), "消费支出", "日常或商户消费", "DESTINATION_CONSUMPTION", 0.78),
            (("货款", "工程款", "服务费", "采购", "项目款"), "经营支出", "经营、采购或项目支出", "DESTINATION_BUSINESS", 0.8),
            (("税", "财政", "社保", "公积金"), "税费社保", "税费或社会保障支出", "DESTINATION_GOVERNMENT", 0.82),
        )
        for keywords, direct_type, nature, code, confidence in rules:
            matched = next((word for word in keywords if word in text), None)
            if matched:
                return self._destination_result(direct_type, f"命中特征：{matched}", nature, counterparty or cp_account or "直接收款方", "直接去向", confidence, f"摘要、渠道或对手方命中“{matched}”", code)
        if cp_account or counterparty:
            is_company = any(word in str(counterparty or "") for word in ("公司", "集团", "银行", "支行", "中心", "委员会", "合作社", "政府"))
            direct_type = "转向企业或组织" if is_company else "转向他人"
            return self._destination_result(direct_type, "用途待核实的直接转账", "资金用途待核实", counterparty or cp_account, "直接去向", 0.66 if cp_account else 0.52, "根据交易对手名称和账号识别", "DESTINATION_DIRECT_TRANSFER")
        return self._destination_result("去向不明", "缺少交易对手信息", "资金用途待核实", "未知", "未穿透", 0.3, "当前流水缺少对方名称、账号及明确摘要", "DESTINATION_UNKNOWN")

    @staticmethod
    def _result(direct_type: str, subtype: str, nature: str, final_source: str, trace_status: str, confidence: float, basis: str, rule_code: str) -> dict:
        return {"direct_type": direct_type, "subtype": subtype, "nature": nature, "final_source": final_source, "trace_status": trace_status, "confidence": confidence, "basis": basis, "rule_code": rule_code}

    @staticmethod
    def _destination_result(direct_type: str, subtype: str, nature: str, final_destination: str, trace_status: str, confidence: float, basis: str, rule_code: str) -> dict:
        return {"direct_type": direct_type, "subtype": subtype, "nature": nature, "final_destination": final_destination, "trace_status": trace_status, "confidence": confidence, "basis": basis, "rule_code": rule_code}

    def update_manual_source(self, project_id: str, transaction_id: str, source_type: str, note: str | None) -> dict | None:
        with get_duckdb_connection() as conn:
            exists = conn.execute("SELECT 1 FROM transactions WHERE project_id = ? AND transaction_id = ?", [project_id, transaction_id]).fetchone()
            if not exists:
                return None
            conn.execute(
                """UPDATE transactions SET source_manual_type = ?, source_manual_note = ?,
                          source_review_status = 'confirmed', updated_at = CURRENT_TIMESTAMP
                   WHERE project_id = ? AND transaction_id = ?""",
                [source_type, note, project_id, transaction_id],
            )
        write_operation_log(project_id=project_id, user_id=None, action_type="confirm_fund_source", target_type="transaction", target_id=transaction_id, detail={"source_type": source_type, "note": note})
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"确认流水资金来源：{transaction_id}")
        return {"transaction_id": transaction_id, "source_manual_type": source_type, "source_manual_note": note, "source_review_status": "confirmed"}


fund_source_service = FundSourceService()
