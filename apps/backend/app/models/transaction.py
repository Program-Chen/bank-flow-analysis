from dataclasses import dataclass, field
from decimal import Decimal


@dataclass
class StandardTransaction:
    transaction_id: str
    project_id: str
    source_file_id: str
    source_page: int | None
    source_row: int | None
    account_name: str | None
    account_number: str | None
    card_number: str | None = None
    account_id_number: str | None = None
    bank_name: str | None = None
    currency: str = "CNY"
    transaction_date: str | None = None
    transaction_time: str | None = None
    posting_date: str | None = None
    income_amount: Decimal = Decimal("0")
    expense_amount: Decimal = Decimal("0")
    transaction_amount: Decimal = Decimal("0")
    debit_credit_flag: str | None = None
    transaction_type: str | None = None
    balance: Decimal | None = None
    counterparty_name: str | None = None
    counterparty_account: str | None = None
    counterparty_card_number: str | None = None
    counterparty_id_number: str | None = None
    counterparty_bank: str | None = None
    counterparty_bank_code: str | None = None
    original_counterparty_name: str | None = None
    original_counterparty_account: str | None = None
    original_counterparty_bank: str | None = None
    transaction_summary: str | None = None
    transaction_channel: str | None = None
    transaction_branch: str | None = None
    voucher_number: str | None = None
    bank_serial_number: str | None = None
    transaction_location: str | None = None
    terminal_number: str | None = None
    ip_address: str | None = None
    mac_address: str | None = None
    memo1: str | None = None
    memo2: str | None = None
    operator_name: str | None = None
    subject_number: str | None = None
    transaction_code: str | None = None
    weekday_name: str | None = None
    day_type: str | None = None
    original_raw_text: str | None = None
    original_fields: dict = field(default_factory=dict)
    normalized_fields: dict = field(default_factory=dict)
    field_confidence: dict = field(default_factory=dict)
    extraction_confidence: float = 0.0
    verification_status: str = "pending"
    manually_modified: bool = False
