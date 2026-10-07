from app.services.public_fund_service import public_fund_service


def test_merchant_name_containing_huinong_is_not_public_fund():
    item = {
        "income_amount": 0,
        "expense_amount": 190,
        "counterparty_name": "财付通",
        "transaction_summary": "财付通-丁世惠农资经营部",
    }
    assert public_fund_service.classify(item) == []


def test_small_incoming_merchant_payment_is_not_public_fund():
    item = {
        "income_amount": 45,
        "expense_amount": 0,
        "counterparty_name": "财付通",
        "transaction_summary": "财付通-丁世惠农资经营部",
    }
    assert public_fund_service.classify(item) == []


def test_government_entity_incoming_payment_is_marked():
    item = {
        "income_amount": 20000,
        "expense_amount": 0,
        "counterparty_name": "某县财政局",
        "transaction_summary": "拨款",
    }
    assert public_fund_service.classify(item) == ["财政局转入"]


def test_explicit_special_fund_is_marked():
    item = {
        "income_amount": 6000,
        "expense_amount": 0,
        "counterparty_name": "某县农业农村局",
        "transaction_summary": "乡村振兴资金",
    }
    assert "乡村振兴资金" in public_fund_service.classify(item)


def test_text_candidate_suggests_specific_fund_type_without_confirming_it():
    assert public_fund_service.suggest_fund_type("征地补偿") == "LAND_COMPENSATION"
    assert public_fund_service.suggest_fund_type("乡村振兴资金") == "RURAL_REVITALIZATION"
    assert public_fund_service.suggest_fund_type("惠农补贴") == "AGRICULTURAL_SUBSIDY"
    assert public_fund_service.suggest_fund_type("财政局转入") == "OTHER_SPECIAL_FUNDS"
    assert public_fund_service.suggest_fund_source("财政局转入") == "财政局"
    assert public_fund_service.suggest_fund_source("专项资金") == ""
