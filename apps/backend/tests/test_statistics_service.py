import pytest
import inspect

from app.services.account_identity_service import account_identity_service
from app.services.statistics_service import FIELD_MAP, statistics_service
from app.services.extended_field_service import extended_field_service
from app.api.analysis import field_statistics


def test_currency_statistics_uses_one_normalized_rmb_label():
    expression = FIELD_MAP["currency"].expression
    assert "CNY" in expression
    assert "RMB" in expression
    assert "人民币" in expression


def test_unknown_statistics_field_is_rejected():
    with pytest.raises(ValueError, match="不支持的统计字段"):
        statistics_service._field("unsafe_sql_field")


def test_time_bucket_filters_are_parameterized():
    where, params = statistics_service._time_bucket_filter("month", "2026-07")
    assert where.endswith("= ?")
    assert params == ["2026-07"]


def test_bank_card_and_internal_account_are_distinguished_conservatively():
    card = account_identity_service.infer_account_type("6228410000000000625", "张某")
    internal = account_identity_service.infer_account_type("11710122010013486", "张某")
    assert card["code"] == "bank_card"
    assert internal["code"] == "bank_account"
    assert card["confidence"] < 1
    assert internal["confidence"] < 1


def test_internal_transfer_requires_account_evidence_or_is_only_possible():
    assert extended_field_service._internal_transfer("SOURCE_OWN_ACCOUNT", "")[0] == "confirmed"
    assert extended_field_service._internal_transfer("SOURCE_SAME_NAME_ACCOUNT", "")[0] == "possible"
    assert extended_field_service._internal_transfer("SOURCE_DIRECT_TRANSFER", "")[0] == "external"


def test_field_statistics_api_exposes_platform_channel_switch():
    assert "include_platform" in inspect.signature(field_statistics).parameters
