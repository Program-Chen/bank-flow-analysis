from decimal import Decimal

from app.models.transaction import StandardTransaction
from app.services.transaction_service import TransactionService


def test_editable_fields_allow_expected_transaction_fields():
    service = TransactionService()

    assert "income_amount" in service.editable_fields
    assert "balance" in service.editable_fields
    assert "original_raw_text" not in service.editable_fields


def test_decimal_to_string_handles_none():
    from app.services.transaction_service import decimal_to_string

    assert decimal_to_string(Decimal("1.20")) == "1.20"
    assert decimal_to_string(None) is None

