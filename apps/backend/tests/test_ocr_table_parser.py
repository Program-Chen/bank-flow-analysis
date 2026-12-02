from app.parsers.ocr_table_parser import ocr_table_parser


def test_missing_ocr_cell_does_not_shift_money_into_the_wrong_column():
    lines = [
        {"text": text, "confidence": 0.99, "box": [x, y, 70, 16]}
        for text, x, y in [
            ("交易日期", 30, 20), ("收入", 240, 20), ("支出", 460, 20),
            ("2026-06-01", 30, 80), ("100.00", 460, 80),
        ]
    ]

    rows, diagnostics = ocr_table_parser.reconstruct({"pages": [{"page": 1, "lines": lines}]})

    assert rows == []
    assert diagnostics["requires_calibration"]
    assert diagnostics["pages"][0]["ambiguous_row"] == 2
