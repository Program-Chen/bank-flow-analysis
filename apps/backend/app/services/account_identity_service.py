import re


class AccountIdentityService:
    """保守识别账号用途；低置信度结果只作提示，不直接改变分析口径。"""

    @staticmethod
    def infer_account_type(account_number: str, account_name: str | None = None) -> dict:
        number = re.sub(r"[\s-]", "", str(account_number or ""))
        name = str(account_name or "")
        if any(word in name for word in ("有限公司", "股份", "集团", "合作社", "委员会", "人民政府", "财政局", "财政所", "管理局", "事业单位", "中心", "学校", "医院")):
            return {
                "code": "corporate_settlement",
                "label": "单位或组织对公账户",
                "confidence": 0.9,
                "basis": "开户名称具有企业、政府、集体或事业单位特征",
            }
        if number.isdigit() and 16 <= len(number) <= 19 and AccountIdentityService._passes_luhn(number):
            return {
                "code": "bank_card",
                "label": "银行卡号",
                "confidence": 0.88,
                "basis": "账号长度及银行卡校验位符合常见银行卡规则，仍需结合银行账户信息确认",
            }
        if number:
            return {
                "code": "bank_account",
                "label": "银行账号/内部账号",
                "confidence": 0.62,
                "basis": "账号不符合常见银行卡号长度，可能为银行结算或内部账号",
            }
        return {
            "code": "unknown",
            "label": "账户类型待确认",
            "confidence": 0.0,
            "basis": "缺少有效账号",
        }

    @staticmethod
    def normalize_number(value: str | None) -> str:
        return re.sub(r"[\s-]", "", str(value or "")).strip()

    @classmethod
    def sqlite_match_condition(
        cls,
        values,
        *,
        fields: tuple[str, ...] = ("account_number", "card_number"),
        table_alias: str = "",
    ) -> tuple[str, list[str]]:
        """Build one SQLite condition for every stored identifier of an account."""
        normalized = sorted({
            number
            for value in values
            if (number := cls.normalize_number(value))
        })
        if not normalized:
            return "1 = 0", []
        prefix = f"{table_alias}." if table_alias else ""
        placeholders = ", ".join("?" for _ in normalized)
        expressions = [
            f"REPLACE(REPLACE(COALESCE({prefix}{field}, ''), ' ', ''), '-', '') IN ({placeholders})"
            for field in fields
        ]
        return f"({' OR '.join(expressions)})", normalized * len(fields)

    @classmethod
    def is_preferred_card_number(cls, value: str | None) -> bool:
        number = cls.normalize_number(value)
        return number.isdigit() and number.startswith("6") and 16 <= len(number) <= 19

    @classmethod
    def canonical_number(cls, account_number: str | None, card_number: str | None = None) -> str:
        """仅在账号与卡号存在明确关联时，优先采用6开头银行卡号。"""
        account = cls.normalize_number(account_number)
        card = cls.normalize_number(card_number)
        return card if card != account and cls.is_preferred_card_number(card) else account or card

    @staticmethod
    def _passes_luhn(number: str) -> bool:
        total = 0
        parity = len(number) % 2
        for index, char in enumerate(number):
            digit = int(char)
            if index % 2 == parity:
                digit *= 2
                if digit > 9:
                    digit -= 9
            total += digit
        return total % 10 == 0


account_identity_service = AccountIdentityService()
