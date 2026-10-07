from decimal import Decimal

from app.models.transaction import StandardTransaction


BALANCE_TOLERANCE = Decimal("0.01")


def _balances_match(expected: Decimal, actual: Decimal) -> bool:
    return abs(expected - actual) <= BALANCE_TOLERANCE


def verify_balance_continuity(transactions: list[StandardTransaction]) -> list[dict]:
    issues: list[dict] = []
    account_groups: dict[str, list[StandardTransaction]] = {}
    for tx in transactions:
        account_groups.setdefault(tx.account_number or "", []).append(tx)
    direction_by_account: dict[str, bool] = {}
    for key, account_items in account_groups.items():
        peers = [item for item in account_items if item.transaction_date]
        direction_by_account[key] = False
        if len(peers) >= 2:
            source_order = sorted(peers, key=lambda item: item.source_row or 0)
            direction_by_account[key] = (
                (source_order[0].transaction_date or "", source_order[0].transaction_time or "")
                > (source_order[-1].transaction_date or "", source_order[-1].transaction_time or "")
            )
    sorted_items = sorted(
        transactions,
        key=lambda item: (
            item.account_number or "",
            item.transaction_date or "",
            item.transaction_time or "",
            -(item.source_row or 0) if direction_by_account.get(item.account_number or "") else (item.source_row or 0),
        ),
    )
    account_modes = _infer_account_balance_modes(sorted_items)
    # 仅保存可作为下一笔计算基准的余额。部分银行的合并导出会以 0.00
    # 表示余额未提供；若机械使用，会把后续整段流水误判为余额断层。
    previous_by_account: dict[str, StandardTransaction | None] = {}

    for tx in sorted_items:
        account_key = tx.account_number or ""
        mode_info = account_modes.get(account_key, {"mode": "asset", "reliability": 1.0, "pairs": 0})
        mode = mode_info["mode"]
        tx.normalized_fields["balance_accounting_mode"] = mode
        tx.normalized_fields["balance_series_reliability"] = mode_info["reliability"]
        if mode_info["pairs"] >= 10 and mode_info["reliability"] < 0.85:
            if not mode_info.get("reported"):
                issues.append(
                    {
                        "transaction_id": tx.transaction_id,
                        "rule_code": "BALANCE_SERIES_UNRELIABLE",
                        "rule_name": "余额序列完整性校验",
                        "expected_value": "逐笔余额应形成稳定连续链",
                        "actual_value": f"连续公式命中率 {mode_info['reliability']:.1%}",
                        "detail": f"该账户按{'信用卡负债' if mode == 'liability' else '资产账户'}口径试算，但余额序列可能存在缺失交易、中间状态或同秒顺序不确定，已合并为整户复核",
                    }
                )
                mode_info["reported"] = True
            previous_by_account[account_key] = tx
            continue
        previous = previous_by_account.get(account_key)
        if previous and previous.balance is not None and tx.balance is not None:
            expected = (
                previous.balance - tx.income_amount + tx.expense_amount
                if mode == "liability"
                else previous.balance + tx.income_amount - tx.expense_amount
            )
            # 即使零余额本笔可计算成立，若下一笔不能以零为基准连续，说明该零值
            # 在该银行合并导出中不是可靠的期末余额，应从当前非零余额重新建链。
            if mode == "asset" and previous.balance == Decimal("0.00") and not _balances_match(expected, tx.balance):
                tx.normalized_fields["balance_validation"] = "rebase_after_zero_balance"
                previous_by_account[account_key] = tx
                continue
            if mode == "asset" and tx.balance == Decimal("0.00") and not _balances_match(expected, tx.balance):
                tx.normalized_fields["balance_validation"] = "unavailable_zero_balance"
                # 断开当前余额链，等待下一笔可用余额重新建立基准。
                previous_by_account[account_key] = None
                continue
            if not _balances_match(expected, tx.balance):
                issues.append(
                    {
                        "transaction_id": tx.transaction_id,
                        "rule_code": "BALANCE_CONTINUITY",
                        "rule_name": "余额连续性校验",
                        "expected_value": str(expected),
                        "actual_value": str(tx.balance),
                        "detail": (
                            "信用卡负债余额不等于上笔余额 - 本笔收入 + 本笔支出"
                            if mode == "liability"
                            else "本笔余额不等于上笔余额 + 本笔收入 - 本笔支出"
                        ),
                        "account_number": account_key,
                    }
                )
        previous_by_account[account_key] = tx
    return issues


def _infer_account_balance_modes(sorted_items: list[StandardTransaction]) -> dict[str, dict]:
    """用相邻交易实际余额反推记账口径，避免只依赖卡号或银行名称。"""
    scores: dict[str, dict[str, int]] = {}
    previous: dict[str, StandardTransaction] = {}
    for tx in sorted_items:
        account = tx.account_number or ""
        score = scores.setdefault(account, {"pairs": 0, "asset": 0, "liability": 0})
        prior = previous.get(account)
        if prior and prior.balance is not None and tx.balance is not None:
            score["pairs"] += 1
            asset_expected = prior.balance + tx.income_amount - tx.expense_amount
            liability_expected = prior.balance - tx.income_amount + tx.expense_amount
            score["asset"] += int(_balances_match(asset_expected, tx.balance))
            score["liability"] += int(_balances_match(liability_expected, tx.balance))
        previous[account] = tx
    modes: dict[str, dict] = {}
    for account, score in scores.items():
        minimum_evidence = max(3, int(score["pairs"] * 0.1))
        mode = "liability" if score["liability"] >= minimum_evidence and score["liability"] > score["asset"] * 2 else "asset"
        best_hits = score[mode]
        modes[account] = {"mode": mode, "pairs": score["pairs"], "reliability": best_hits / max(score["pairs"], 1)}
    return modes
