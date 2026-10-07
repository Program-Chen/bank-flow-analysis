from app.services.account_identity_service import account_identity_service
from app.services.account_canonicalization_service import account_canonicalization_service


def test_explicit_bank_card_number_is_preferred() -> None:
    assert account_identity_service.canonical_number(
        "101000000000010", "6228410000000000624"
    ) == "6228410000000000624"


def test_non_card_number_is_not_used_as_canonical_number() -> None:
    assert account_identity_service.canonical_number(
        "101000000000010", "2039000000000000000001"
    ) == "101000000000010"


def test_account_number_normalization_removes_visual_separators() -> None:
    assert account_identity_service.normalize_number("6228 4100-0000 0000 624") == "6228410000000000624"


def test_sqlite_match_condition_checks_account_and_card_aliases() -> None:
    condition, params = account_identity_service.sqlite_match_condition((" 6222-0001 ", ""))

    assert "account_number" in condition
    assert "card_number" in condition
    assert params == ["62220001", "62220001"]


def test_canonicalization_service_is_importable() -> None:
    assert account_canonicalization_service is not None
