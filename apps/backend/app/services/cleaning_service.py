import re
from decimal import Decimal, InvalidOperation


def normalize_account_number(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"[^0-9A-Za-z]", "", value)
    return cleaned or None


def normalize_name(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"\s+", "", value.strip())
    return cleaned or None


def parse_amount(value: str | int | float | Decimal | None) -> Decimal:
    if value is None or value == "":
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    text = str(value).strip()
    text = text.replace(",", "").replace("，", "")
    text = text.replace("￥", "").replace("¥", "")
    if text.startswith("(") and text.endswith(")"):
        text = f"-{text[1:-1]}"
    try:
        return Decimal(text).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"金额格式无效：{value}")


def infer_debit_credit(income: Decimal, expense: Decimal) -> tuple[Decimal, str | None]:
    if income and expense:
        raise ValueError("收入和支出不能同时有值")
    if income:
        return income, "credit"
    if expense:
        return -expense, "debit"
    return Decimal("0.00"), None

