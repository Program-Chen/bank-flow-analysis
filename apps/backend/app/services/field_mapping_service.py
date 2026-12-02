from datetime import date, datetime
from decimal import Decimal
import re
from uuid import uuid4

from app.models.transaction import StandardTransaction
from app.services.cleaning_service import (
    infer_debit_credit,
    normalize_account_number,
    normalize_name,
    parse_amount,
)
from app.services.account_identity_service import account_identity_service
from app.services.bank_identifier_service import bank_identifier_service


FIELD_ALIASES = {
    # “交易时间”不在这里与日期复用。若文件只有一个合并时间列，
    # build_header_mapping 会在未找到独立日期列时将它补为交易日期。
    "transaction_date": {"交易日期", "记账日期", "入账日期", "发生日期", "日期", "日期时间"},
    "transaction_time": {"交易时间", "发生时间", "时间"},
    "income_amount": {"收入", "收入金额", "贷方发生额", "贷方金额", "存入", "进账", "转入金额"},
    "expense_amount": {"支出", "支出金额", "借方发生额", "借方金额", "取出", "出账", "转出金额"},
    "transaction_amount": {"交易金额", "发生额", "交易数额", "金额", "入账金额"},
    "debit_credit_flag": {"借贷标志", "借贷方向", "收支标志"},
    "transaction_type": {"交易类型", "业务类型", "交易名称", "交易名", "交易代码描述"},
    "balance": {"余额", "交易余额", "交易后余额", "账户余额", "可用余额"},
    "counterparty_name": {
        "对方户名", "对方名称", "交易对手", "交易对方", "对手名称",
        "交易对方名称", "交易对方名称（对手方户名）", "对手户名", "交易对手户名",
        "对手账户名", "真实付款人账户名称/汇款人名称", "真实付款人账户名称",
        "汇款人名称", "收款人名称",
    },
    "counterparty_account": {
        "对方账号", "对方账户", "交易对手账号", "收付款账号",
        "交易对方账号", "交易对方账卡号（对手方账号）", "对手账号", "交易对手账号",
        "真实付款人账号/汇款人账号", "真实付款人账号", "汇款人账号", "收款人账号",
    },
    "counterparty_card_number": {"对方卡号", "交易对方卡号", "交易对手卡号", "对方银行卡号"},
    "counterparty_id_number": {"对方证件号码", "交易对方证件号码", "对手方证件号", "对方身份证号"},
    "counterparty_bank": {"对方开户行", "对方银行", "交易对手开户行", "交易对方账号开户行", "对手银行行名", "对手行名", "交易对手开户行名"},
    "counterparty_bank_code": {"对方开户行号", "交易对手开户行号", "对手行号"},
    "transaction_summary": {"摘要", "附言", "用途", "备注", "交易摘要", "交易描述"},
    "account_name": {
        "账户名称", "户名", "本方户名", "客户名称", "客户姓名", "本方姓名",
        "姓名(查询条件)", "姓名（查询条件）", "查询姓名", "查询对象名称", "账户户名", "姓名", "账户名", "卡姓名",
    },
    "account_number": {"账号", "账户", "银行账号", "本方账号", "本方账户", "账户号", "客户账号", "核算账号"},
    "card_number": {"银行卡号", "卡号", "本方卡号", "查询卡号", "产品号"},
    "account_id_number": {"证件号码", "本方证件号码", "查询证件号码", "身份证号", "证件号"},
    "bank_name": {"银行", "银行名称", "开户行", "反馈单位"},
    "currency": {"币种", "交易币种", "入账币种"},
    "bank_serial_number": {"流水号", "交易流水号", "银行流水号", "交易序号", "日志号"},
    "transaction_channel": {"交易渠道", "渠道", "交易方式", "交易类型"},
    "transaction_branch": {"交易网点", "交易网点名称", "办理网点", "处理行", "交易机构名", "发起行名称"},
    "voucher_number": {"凭证号", "传票号", "凭证号码"},
    "transaction_location": {"交易地点", "交易地区", "交易地址", "对方账户归属地", "交易发生地"},
    "terminal_number": {"终端号", "终端编号", "ATM编号", "柜员终端", "商户号", "商户编号"},
    "ip_address": {"IP地址", "IP", "交易IP", "登录IP"},
    "mac_address": {"MAC地址", "MAC", "设备MAC"},
    "memo1": {"备注一", "备注1", "附加信息一", "扩展字段一"},
    "memo2": {"备注二", "备注2", "附加信息二", "扩展字段二"},
    "operator_name": {"操作员", "柜员", "经办柜员", "操作员号"},
    "subject_number": {"科目号", "科目编号", "会计科目号"},
    "transaction_code": {"交易码", "交易代码", "业务代码"},
}


def normalize_header(header: str) -> str:
    return "".join(str(header).split()).strip()


def build_header_mapping(headers: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    normalized_aliases = {
        standard: {normalize_header(alias) for alias in aliases}
        for standard, aliases in FIELD_ALIASES.items()
    }
    for header in headers:
        normalized = normalize_header(header)
        for standard, aliases in normalized_aliases.items():
            if normalized in aliases:
                mapping.setdefault(standard, header)
                break
    # 某些银行只提供“交易时间”（14位日期时间），此时它同时承担日期来源。
    # 一旦已有独立“交易日期”，就不得被时间列覆盖。
    if "transaction_date" not in mapping and "transaction_time" in mapping:
        mapping["transaction_date"] = mapping["transaction_time"]
    return mapping


def rows_to_transactions(
    rows: list[dict],
    *,
    project_id: str,
    source_file_id: str,
    source_page: int | None = None,
    mapping_override: dict[str, str] | None = None,
    direction_rules: dict | None = None,
    default_bank_name: str | None = None,
) -> tuple[list[StandardTransaction], list[dict]]:
    headers = list(rows[0].keys()) if rows else []
    detected_mapping = build_header_mapping(headers)
    # 同一模板可能同时给出“对方账号/对方卡号”等同义列，优先取实际有值的列，避免空列覆盖有效列。
    normalized_aliases = {
        standard: {normalize_header(alias) for alias in aliases}
        for standard, aliases in FIELD_ALIASES.items()
    }
    for standard, aliases in normalized_aliases.items():
        candidates = [header for header in headers if normalize_header(header) in aliases]
        if len(candidates) > 1:
            detected_mapping[standard] = max(
                candidates,
                key=lambda header: sum(1 for row in rows if row.get(header) not in (None, "")),
            )
    if not detected_mapping.get("transaction_date") and detected_mapping.get("transaction_time"):
        detected_mapping["transaction_date"] = detected_mapping["transaction_time"]
    mapping = {**detected_mapping, **{key: value for key, value in (mapping_override or {}).items() if value in headers}}
    effective_direction_rules = dict(direction_rules or {})
    if "positive_amount_direction" not in effective_direction_rules:
        convention = _infer_positive_amount_direction(rows, mapping)
        if convention:
            effective_direction_rules["positive_amount_direction"] = convention
    transactions: list[StandardTransaction] = []
    row_errors: list[dict] = []

    for fallback_row_index, row in enumerate(rows, start=2):
        source_row = row.get("_source_row") or fallback_row_index
        try:
            tx = row_to_transaction(
                row,
                mapping=mapping,
                project_id=project_id,
                source_file_id=source_file_id,
                source_page=source_page,
                source_row=int(source_row),
                direction_rules=effective_direction_rules,
                default_bank_name=default_bank_name,
            )
            transactions.append(tx)
        except ValueError as exc:
            row_errors.append(
                {
                    "source_row": source_row,
                    "issue_type": "PARSE_ERROR",
                    "issue_detail": str(exc),
                    "raw_row": row,
                }
            )
    _resolve_unknown_directions(transactions)
    return transactions, row_errors


def row_to_transaction(
    row: dict,
    *,
    mapping: dict[str, str],
    project_id: str,
    source_file_id: str,
    source_page: int | None,
    source_row: int | None,
    direction_rules: dict | None = None,
    default_bank_name: str | None = None,
) -> StandardTransaction:
    def value(standard_field: str):
        header = mapping.get(standard_field)
        return row.get(header) if header else None

    raw_amount = parse_amount(value("transaction_amount")) if mapping.get("transaction_amount") else Decimal("0")
    transaction_type = str(value("transaction_type") or "")
    direction_flag = str(value("debit_credit_flag") or "").strip()
    direction_source = "direct"
    direction_conflict = False
    if not mapping.get("income_amount") and not mapping.get("expense_amount") and mapping.get("transaction_amount"):
        summary_text = str(value("transaction_summary") or "")
        type_direction = _transaction_type_direction(f"{transaction_type} {summary_text}")
        outgoing_type = type_direction == "expense"
        incoming_type = type_direction == "income"
        outgoing_values = set((direction_rules or {}).get("expense_values") or ["出", "借", "支出", "借方"])
        incoming_values = set((direction_rules or {}).get("income_values") or ["进", "入", "贷", "收入", "贷方"])
        outgoing_flag = direction_flag in outgoing_values
        incoming_flag = direction_flag in incoming_values
        positive_direction = (direction_rules or {}).get("positive_amount_direction")
        convention_direction = None
        if raw_amount != 0 and positive_direction in {"income", "expense"}:
            convention_direction = positive_direction if raw_amount > 0 else (
                "expense" if positive_direction == "income" else "income"
            )
        if outgoing_flag or incoming_flag:
            direction_source = "debit_credit_flag"
            direction_conflict = (outgoing_flag and incoming_type) or (incoming_flag and outgoing_type)
        elif convention_direction:
            direction_source = "amount_sign_convention"
            direction_conflict = bool(type_direction and type_direction != convention_direction)
        elif outgoing_type or incoming_type:
            direction_source = "transaction_type"
        else:
            direction_source = "unknown"
        outgoing = outgoing_flag or (
            not incoming_flag and (
                convention_direction == "expense"
                or (convention_direction is None and outgoing_type)
                or (convention_direction is None and not type_direction and raw_amount < 0)
            )
        )
        if outgoing:
            expense, income = abs(raw_amount), Decimal("0")
        else:
            income, expense = abs(raw_amount), Decimal("0")
    else:
        income = parse_amount(value("income_amount"))
        expense = parse_amount(value("expense_amount"))
        # 部分银行将“入账金额”或单一收支列保留为带符号数值。
        # 标准库的收入/支出必须始终为非负数，方向由落入哪一列表达。
        if income < 0 and expense == 0:
            income, expense = Decimal("0"), abs(income)
            direction_source = "signed_income_column"
        elif expense < 0 and income == 0:
            income, expense = abs(expense), Decimal("0")
            direction_source = "signed_expense_column"
    balance_value = value("balance")
    # “-”通常表示银行未提供该笔余额，不应因此丢掉整笔真实交易。
    missing_amount_markers = {"", "-", "--", "/", "无", "不详", "N/A", "NA", "NULL", "None"}
    balance = None if balance_value is None or str(balance_value).strip() in missing_amount_markers else parse_amount(balance_value)
    transaction_amount, debit_credit_flag = infer_debit_credit(income, expense)

    if not value("transaction_date"):
        raise ValueError("缺少交易日期字段")

    field_confidence = {}
    for required in ("transaction_date", "income_amount", "expense_amount", "balance"):
        if mapping.get(required):
            field_confidence[required] = 0.95
        elif mapping.get("transaction_amount") and direction_source in {
            "debit_credit_flag", "transaction_type", "amount_sign_convention", "balance_change",
        }:
            field_confidence[required] = 0.95
        elif mapping.get("transaction_amount"):
            field_confidence[required] = 0.9
        else:
            field_confidence[required] = 0.4

    confidence = Decimal(str(sum(field_confidence.values()) / len(field_confidence)))
    status = "auto_pass" if confidence >= Decimal("0.95") else "needs_review"

    normalized_date = normalize_transaction_date(value("transaction_date"))
    weekday_name, day_type = transaction_day_labels(normalized_date)
    raw_account = value("account_number") or value("card_number")
    raw_card_number = value("card_number")
    raw_counterparty_account = value("counterparty_account") or value("counterparty_card_number")
    raw_counterparty_card_number = value("counterparty_card_number")
    raw_counterparty_id_number = value("counterparty_id_number")
    raw_counterparty_name = value("counterparty_name")
    raw_counterparty_bank = value("counterparty_bank")
    compound_descriptor = None
    if not raw_counterparty_name and not raw_counterparty_account:
        compound = _parse_compound_counterparty(row.get("对手信息"))
        raw_counterparty_account = compound["account"]
        raw_counterparty_card_number = compound["card_number"]
        raw_counterparty_id_number = compound["id_number"]
        raw_counterparty_name = compound["name"]
        raw_counterparty_bank = raw_counterparty_bank or compound["bank"]
        compound_descriptor = compound["descriptor"]

    raw_bank_name = value("bank_name")
    account_name = normalize_name(value("account_name"))
    counterparty_name = normalize_name(raw_counterparty_name)
    bank_recognition = bank_identifier_service.recognize(
        account_number=raw_account,
        card_number=raw_card_number,
        explicit_bank_name=str(raw_bank_name) if raw_bank_name not in (None, "") else None,
        fallback_bank_name=default_bank_name,
        account_name=account_name,
    )
    counterparty_bank_recognition = bank_identifier_service.recognize(
        account_number=raw_counterparty_account,
        card_number=raw_counterparty_card_number,
        bank_code=value("counterparty_bank_code"),
        explicit_bank_name=str(raw_counterparty_bank) if raw_counterparty_bank not in (None, "") else None,
        account_name=counterparty_name,
    )
    field_confidence["bank_name"] = bank_recognition["confidence"]
    field_confidence["counterparty_bank"] = counterparty_bank_recognition["confidence"]

    normalized_fields = {
        "header_mapping": mapping,
        "account_number": normalize_account_number(raw_account),
        "counterparty_account": normalize_account_number(raw_counterparty_account),
        "counterparty_card_number": normalize_account_number(raw_counterparty_card_number),
        "counterparty_id_number": normalize_account_number(raw_counterparty_id_number),
        "compound_counterparty_descriptor": compound_descriptor,
        "direction_source": direction_source,
        "direction_conflict": direction_conflict,
        "positive_amount_direction": (direction_rules or {}).get("positive_amount_direction"),
        "bank_recognition": bank_recognition,
        "counterparty_bank_recognition": counterparty_bank_recognition,
    }

    return StandardTransaction(
        transaction_id=str(uuid4()),
        project_id=project_id,
        source_file_id=source_file_id,
        source_page=row.get("_source_page") or source_page,
        source_row=source_row,
        account_name=account_name,
        account_number=normalize_account_number(raw_account) or "",
        card_number=normalize_account_number(raw_card_number),
        account_id_number=normalize_account_number(value("account_id_number")),
        bank_name=normalize_name(bank_recognition.get("display_name")),
        currency=_normalize_currency(value("currency")),
        transaction_date=normalized_date,
        transaction_time=normalize_transaction_time(value("transaction_time") or value("transaction_date")),
        income_amount=income,
        expense_amount=expense,
        transaction_amount=transaction_amount,
        debit_credit_flag=debit_credit_flag,
        transaction_type=str(value("transaction_type")) if value("transaction_type") not in (None, "") else None,
        balance=balance,
        counterparty_name=counterparty_name,
        counterparty_account=account_identity_service.canonical_number(raw_counterparty_account, raw_counterparty_card_number),
        counterparty_card_number=normalize_account_number(raw_counterparty_card_number),
        counterparty_id_number=normalize_account_number(raw_counterparty_id_number),
        counterparty_bank=normalize_name(counterparty_bank_recognition.get("display_name")),
        counterparty_bank_code=normalize_account_number(value("counterparty_bank_code")),
        original_counterparty_name=str(raw_counterparty_name) if raw_counterparty_name not in (None, "") else None,
        original_counterparty_account=str(raw_counterparty_account) if raw_counterparty_account not in (None, "") else None,
        original_counterparty_bank=str(raw_counterparty_bank) if raw_counterparty_bank not in (None, "") else None,
        transaction_summary=str(value("transaction_summary")) if value("transaction_summary") else None,
        transaction_channel=str(value("transaction_channel")) if value("transaction_channel") else None,
        transaction_branch=normalize_name(value("transaction_branch")),
        voucher_number=str(value("voucher_number")) if value("voucher_number") else None,
        bank_serial_number=str(value("bank_serial_number")) if value("bank_serial_number") else None,
        transaction_location=normalize_name(value("transaction_location")),
        terminal_number=str(value("terminal_number")) if value("terminal_number") else None,
        ip_address=str(value("ip_address")) if value("ip_address") else None,
        mac_address=str(value("mac_address")) if value("mac_address") else None,
        memo1=str(value("memo1")) if value("memo1") else None,
        memo2=str(value("memo2")) if value("memo2") else None,
        operator_name=str(value("operator_name")) if value("operator_name") not in (None, "") else None,
        subject_number=str(value("subject_number")) if value("subject_number") not in (None, "") else None,
        transaction_code=str(value("transaction_code")) if value("transaction_code") not in (None, "") else None,
        weekday_name=weekday_name,
        day_type=day_type,
        original_raw_text=str(row),
        original_fields=row,
        normalized_fields=normalized_fields,
        field_confidence={key: float(score) for key, score in field_confidence.items()},
        extraction_confidence=float(confidence),
        verification_status=status,
    )


def _transaction_type_direction(value: str | None) -> str | None:
    text = str(value or "").replace(" ", "")
    incoming = (
        "收入", "存入", "转入", "现收", "现存", "贷记", "退款", "退货", "退回", "返还",
        "冲正", "冲减", "还入", "入账", "收款", "赎回", "结息",
    )
    outgoing = (
        "付出", "支出", "取出", "转出", "支付", "消费", "取款", "支取", "扣款", "代扣",
        "手续费", "服务费", "年费", "分期", "分期本金", "新快现", "圆梦金", "还款", "缴费",
        "现开", "折取", "借记",
    )
    incoming_hit = any(word in text for word in incoming)
    outgoing_hit = any(word in text for word in outgoing)
    if incoming_hit != outgoing_hit:
        return "income" if incoming_hit else "expense"
    return None


def _explicit_direction_hint(value: str | None) -> str | None:
    """Use only unambiguous wording when learning a file's positive/negative convention."""
    text = str(value or "").replace(" ", "")
    incoming = ("收入", "存入", "转入", "贷记调整", "退款", "退回", "返还", "收款", "赎回")
    outgoing = ("付出", "支出", "消费", "取款", "支取", "扣款", "借记调整", "手续费", "缴费")
    incoming_hit = any(word in text for word in incoming)
    outgoing_hit = any(word in text for word in outgoing)
    if incoming_hit != outgoing_hit:
        return "income" if incoming_hit else "expense"
    return None


def _infer_positive_amount_direction(rows: list[dict], mapping: dict[str, str]) -> str | None:
    amount_header = mapping.get("transaction_amount")
    if not amount_header:
        return None
    type_header = mapping.get("transaction_type")
    summary_header = mapping.get("transaction_summary")
    votes = {"income": 0, "expense": 0}
    for row in rows[:500]:
        try:
            amount = parse_amount(row.get(amount_header))
        except ValueError:
            continue
        if not amount:
            continue
        hint = _explicit_direction_hint(
            f"{row.get(type_header) if type_header else ''} {row.get(summary_header) if summary_header else ''}"
        )
        if not hint:
            continue
        positive_direction = hint if amount > 0 else ("expense" if hint == "income" else "income")
        votes[positive_direction] += 1
    total = sum(votes.values())
    winner = max(votes, key=votes.get)
    # 单笔交易不足以代表整份文件的正负号口径，至少要有两笔明确语义相互印证。
    return winner if total >= 2 and votes[winner] / total >= 0.75 else None


def _parse_compound_counterparty(value) -> dict[str, str | None]:
    result = {
        "account": None,
        "card_number": None,
        "name": None,
        "bank": None,
        "id_number": None,
        "descriptor": None,
    }
    text = str(value or "").strip()
    if not text:
        return result

    parts = [item.strip() for item in re.split(r"[,，;；|｜]", text) if item.strip()]
    placeholders = {"-", "--", "无", "未知", "不详", "无卡号", "无账号", "无账户", "已销户"}
    descriptor_words = ("代理及中间业务", "代理业务", "中间业务")
    bank_words = ("银行", "信用社", "合作联社", "农村信用", "支行", "分行", "联社")
    numeric_candidates: list[str] = []
    name_candidates: list[str] = []

    for part in parts:
        compact = normalize_account_number(part) or ""
        if part in placeholders:
            continue
        if any(word in part for word in descriptor_words):
            result["descriptor"] = part
            continue
        if re.fullmatch(r"\d{17}[\dXx]", compact):
            result["id_number"] = compact.upper()
            continue
        if any(word in part for word in bank_words):
            result["bank"] = part
            continue
        if compact.isdigit() and len(compact) >= 8:
            numeric_candidates.append(compact)
            continue
        if re.search(r"[\u4e00-\u9fffA-Za-z]", part):
            name_candidates.append(part)

    preferred_cards = [item for item in numeric_candidates if account_identity_service.is_preferred_card_number(item)]
    result["card_number"] = preferred_cards[0] if preferred_cards else None
    result["account"] = next(
        (item for item in numeric_candidates if item != result["card_number"]),
        result["card_number"],
    )
    result["name"] = name_candidates[0] if name_candidates else None
    return result


def _normalize_currency(value) -> str:
    text = str(value or "").strip().upper()
    return {
        "": "CNY", "人民币": "CNY", "RMB": "CNY", "CNY": "CNY",
        "美元": "USD", "USD": "USD", "港币": "HKD", "HKD": "HKD",
        "欧元": "EUR", "EUR": "EUR", "日元": "JPY", "JPY": "JPY",
    }.get(text, text or "CNY")


def _raw_transaction_type(tx: StandardTransaction) -> str:
    mapping = tx.normalized_fields.get("header_mapping") or {}
    header = mapping.get("transaction_type")
    return str(tx.original_fields.get(header) or "") if header else ""


def _resolve_unknown_directions(transactions: list[StandardTransaction]) -> None:
    groups: dict[str, list[StandardTransaction]] = {}
    for tx in transactions:
        groups.setdefault(tx.account_number or "", []).append(tx)
    credit_markers = ("分期", "信用卡", "新快现", "圆梦金", "账单", "最低还款", "取现手续费")
    for items in groups.values():
        source_order = sorted(items, key=lambda tx: (tx.source_row or 0))
        dated = [tx for tx in source_order if tx.transaction_date]
        descending = len(dated) >= 2 and (dated[0].transaction_date, dated[0].transaction_time or "") > (dated[-1].transaction_date, dated[-1].transaction_time or "")
        ordered = sorted(items, key=lambda tx: (tx.transaction_date or "", tx.transaction_time or "", -(tx.source_row or 0) if descending else (tx.source_row or 0)))
        liability = sum(any(word in _raw_transaction_type(tx) for word in credit_markers) for tx in items) >= max(2, len(items) // 20)
        previous: StandardTransaction | None = None
        for tx in ordered:
            if tx.normalized_fields.get("direction_source") != "unknown":
                previous = tx
                continue
            raw_amount = abs(tx.transaction_amount)
            resolved = None
            if previous and previous.balance is not None and tx.balance is not None and raw_amount > 0:
                delta = tx.balance - previous.balance
                if abs(abs(delta) - raw_amount) <= Decimal("0.01"):
                    if liability:
                        resolved = "expense" if delta > 0 else "income"
                    else:
                        resolved = "income" if delta > 0 else "expense"
            if resolved:
                tx.income_amount = raw_amount if resolved == "income" else Decimal("0")
                tx.expense_amount = raw_amount if resolved == "expense" else Decimal("0")
                tx.transaction_amount, tx.debit_credit_flag = infer_debit_credit(tx.income_amount, tx.expense_amount)
                tx.normalized_fields["direction_source"] = "balance_change"
                tx.normalized_fields["balance_accounting_hint"] = "liability" if liability else "asset"
                tx.field_confidence["income_amount"] = 0.98
                tx.field_confidence["expense_amount"] = 0.98
                tx.extraction_confidence = max(tx.extraction_confidence, 0.95)
                tx.verification_status = "auto_pass"
            previous = tx


def normalize_transaction_date(value) -> str | None:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip() if value not in (None, "") else ""
    if len(text) >= 10 and text[4] in "-/" and text[7] in "-/":
        return text[:10].replace("/", "-")
    if len(text) >= 8 and text[:8].isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text or None


def normalize_transaction_time(value) -> str | None:
    if isinstance(value, datetime):
        return value.strftime("%H:%M:%S")
    text = str(value).strip() if value not in (None, "") else ""
    if not text:
        return None
    if "T" in text:
        text = text.split("T", 1)[1]
    elif " " in text:
        text = text.split(" ", 1)[1]
    digits = re.sub(r"\D", "", text)
    if text.isdigit() and len(text) >= 14:
        digits = text[8:14]
    if digits and len(digits) <= 6 and text.isdigit():
        # Excel 数字单元格会吞掉时间前导零，如 004757 读成 4757。
        digits = digits.zfill(6)
    if len(digits) == 6:
        hour, minute, second = int(digits[0:2]), int(digits[2:4]), int(digits[4:6])
        if hour < 24 and minute < 60 and second < 60:
            return f"{hour:02d}:{minute:02d}:{second:02d}"
        return None
    if re.fullmatch(r"[0-2]?\d:[0-5]\d(?::[0-5]\d)?", text):
        parts = text.split(":")
        return f"{int(parts[0]):02d}:{parts[1]}:{parts[2] if len(parts) > 2 else '00'}"
    # 单独的8位数通常是 YYYYMMDD，不应被当成交易时间。
    return None


def transaction_day_labels(value: str | None) -> tuple[str | None, str | None]:
    if not value:
        return None, None
    try:
        day = datetime.strptime(value[:10], "%Y-%m-%d")
    except ValueError:
        return None, None
    names = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
    return names[day.weekday()], "周末" if day.weekday() >= 5 else "工作日"
