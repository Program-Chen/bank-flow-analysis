from app.services.risk_service import DEFAULT_RISK_PARAMS


def test_default_risk_params_include_mvp_rules():
    assert DEFAULT_RISK_PARAMS["quick_in_out_min_amount"] > 0
    assert DEFAULT_RISK_PARAMS["scatter_min_in_count"] >= 2
    assert DEFAULT_RISK_PARAMS["scatter_out_ratio"] <= 1
    assert DEFAULT_RISK_PARAMS["integer_min_count"] >= 2
    assert DEFAULT_RISK_PARAMS["periodic_min_count"] >= 2
    assert DEFAULT_RISK_PARAMS["dormant_days"] > 0
