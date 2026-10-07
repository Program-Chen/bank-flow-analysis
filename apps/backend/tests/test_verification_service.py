from decimal import Decimal
import unittest

from app.models.transaction import StandardTransaction
from app.services.verification_service import verify_balance_continuity


def make_tx(tx_id: str, income: str, expense: str, balance: str, row: int) -> StandardTransaction:
    return StandardTransaction(
        transaction_id=tx_id,
        project_id="p1",
        source_file_id="f1",
        source_page=None,
        source_row=row,
        account_name="张某",
        account_number="62220001",
        bank_name="工商银行",
        transaction_date="2024-01-01",
        income_amount=Decimal(income),
        expense_amount=Decimal(expense),
        balance=Decimal(balance),
    )


class VerificationServiceTest(unittest.TestCase):
    def test_verify_balance_continuity_passes(self):
        issues = verify_balance_continuity(
            [
                make_tx("t1", "100.00", "0.00", "100.00", 1),
                make_tx("t2", "0.00", "30.00", "70.00", 2),
            ]
        )
        self.assertEqual(issues, [])

    def test_verify_balance_continuity_reports_issue(self):
        issues = verify_balance_continuity(
            [
                make_tx("t1", "100.00", "0.00", "100.00", 1),
                make_tx("t2", "0.00", "30.00", "80.00", 2),
            ]
        )
        self.assertEqual(issues[0]["rule_code"], "BALANCE_CONTINUITY")

    def test_unavailable_zero_balance_rebases_validation_chain(self):
        transactions = [
            make_tx("t1", "100.00", "0.00", "100.00", 1),
            make_tx("t2", "0.00", "30.00", "0.00", 2),
            make_tx("t3", "20.00", "0.00", "90.00", 3),
        ]

        issues = verify_balance_continuity(transactions)

        self.assertEqual(issues, [])
        self.assertEqual(transactions[1].normalized_fields["balance_validation"], "unavailable_zero_balance")

    def test_real_zero_balance_remains_a_valid_anchor(self):
        issues = verify_balance_continuity(
            [
                make_tx("t1", "100.00", "0.00", "100.00", 1),
                make_tx("t2", "0.00", "100.00", "0.00", 2),
                make_tx("t3", "20.00", "0.00", "20.00", 3),
            ]
        )

        self.assertEqual(issues, [])

    def test_non_continuous_balance_after_zero_rebases_without_review_task(self):
        transactions = [
            make_tx("t1", "100.00", "0.00", "100.00", 1),
            make_tx("t2", "0.00", "100.00", "0.00", 2),
            make_tx("t3", "20.00", "0.00", "90.00", 3),
        ]

        issues = verify_balance_continuity(transactions)

        self.assertEqual(issues, [])
        self.assertEqual(transactions[2].normalized_fields["balance_validation"], "rebase_after_zero_balance")

    def test_credit_card_liability_balance_mode_is_inferred(self):
        transactions = [
            make_tx("t1", "0.00", "1000.00", "1000.00", 1),
            make_tx("t2", "200.00", "0.00", "800.00", 2),
            make_tx("t3", "0.00", "50.00", "850.00", 3),
            make_tx("t4", "850.00", "0.00", "0.00", 4),
        ]

        issues = verify_balance_continuity(transactions)

        self.assertEqual(issues, [])
        self.assertTrue(all(item.normalized_fields["balance_accounting_mode"] == "liability" for item in transactions))


if __name__ == "__main__":
    unittest.main()
