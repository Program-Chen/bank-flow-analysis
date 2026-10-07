from decimal import Decimal
import unittest

from app.services.cleaning_service import (
    infer_debit_credit,
    normalize_account_number,
    normalize_name,
    parse_amount,
)


class CleaningServiceTest(unittest.TestCase):
    def test_parse_amount_handles_common_formats(self):
        self.assertEqual(parse_amount("1,234.50"), Decimal("1234.50"))
        self.assertEqual(parse_amount("￥2,000"), Decimal("2000.00"))
        self.assertEqual(parse_amount("(35.20)"), Decimal("-35.20"))

    def test_parse_amount_rejects_invalid_value(self):
        with self.assertRaises(ValueError):
            parse_amount("abc")

    def test_normalize_account_number(self):
        self.assertEqual(normalize_account_number(" 6222 8888-0001 "), "622288880001")

    def test_normalize_name(self):
        self.assertEqual(normalize_name(" 张  某 "), "张某")

    def test_infer_debit_credit(self):
        self.assertEqual(infer_debit_credit(Decimal("100.00"), Decimal("0")), (Decimal("100.00"), "credit"))
        self.assertEqual(infer_debit_credit(Decimal("0"), Decimal("20.00")), (Decimal("-20.00"), "debit"))
        with self.assertRaises(ValueError):
            infer_debit_credit(Decimal("1.00"), Decimal("1.00"))


if __name__ == "__main__":
    unittest.main()
