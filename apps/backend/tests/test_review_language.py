from app.services.review_service import describe_review_issue


def test_balance_series_issue_is_explained_in_plain_language():
    result = describe_review_issue({
        "issue_type": "BALANCE_SERIES_UNRELIABLE",
        "issue_detail": "该账户按资产账户口径试算；账户：62280001；共影响 1 笔；流水实际余额：连续公式命中率 48.4%",
        "transaction": {"account_number": "62280001"},
    })

    assert result["issue_title"] == "该账户的余额记录不够连续"
    assert "48.4%" in result["issue_summary"]
    assert "缺页" in result["issue_summary"]
    assert "原始流水" in result["review_suggestion"]


def test_balance_difference_mentions_expected_actual_and_zero_balance_hint():
    result = describe_review_issue({
        "issue_type": "BALANCE_CONTINUITY",
        "issue_detail": "本笔余额不等于上笔余额 + 本笔收入 - 本笔支出；系统计算值：0.01；流水实际余额：0.00",
        "transaction": {"balance": "0.00"},
    })

    assert "0.01 元" in result["issue_summary"]
    assert "0.00 元" in result["issue_summary"]
    assert "银行未导出" in result["issue_summary"]


def test_direction_conflict_gives_a_direct_review_action():
    result = describe_review_issue({"issue_type": "DIRECTION_CONFLICT", "issue_detail": "方向冲突"})

    assert "识别反了" in result["issue_title"]
    assert "转入还是转出" in result["review_suggestion"]
