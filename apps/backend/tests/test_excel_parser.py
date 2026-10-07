from pathlib import Path

from openpyxl import Workbook

from app.parsers.excel_parser import ExcelParser


class BrokenDimensionSheet:
    max_row = 1
    max_column = 1

    def __init__(self):
        self.reset_called = False

    def calculate_dimension(self):
        return "A1:A1"

    def reset_dimensions(self):
        self.reset_called = True
        self.max_row = None
        self.max_column = None


def test_repair_broken_dimensions():
    sheet = BrokenDimensionSheet()

    repaired = ExcelParser._repair_broken_dimensions(sheet)

    assert repaired is True
    assert sheet.reset_called is True
from app.services.field_mapping_service import rows_to_transactions


def test_excel_parser_selects_transaction_sheet_and_maps_counterparty_fields(tmp_path: Path):
    path = tmp_path / "bank.xlsx"
    workbook = Workbook()
    info = workbook.active
    info.title = "查询信息"
    info.append(["查询机构", "查询时间"])
    info.append(["某银行", "2025"])
    detail = workbook.create_sheet("交易明细")
    detail.append(["账户名称", "账号", "交易类型", "交易金额", "交易余额", "交易时间", "交易对方名称（对手方户名）", "交易对方账卡号（对手方账号）", "交易对方账号开户行"])
    detail.append(["张三", "6222 01", "转账收入", "100.00", "100.00", "2025-01-01 10:20:30", "李四", "622202", "某银行支行"])
    detail.append(["张三", "6222 01", "现支付", "30.00", "70.00", "2025-01-01 10:21:30", "李四", "622202", "某银行支行"])
    workbook.save(path)

    parsed = ExcelParser().parse(path, project_id="p", source_file_id="f")
    transactions, errors = rows_to_transactions(parsed["rows"], project_id="p", source_file_id="f")

    assert [item["name"] for item in parsed["selected_sheets"]] == ["交易明细"]
    assert len(transactions) == 2
    assert errors == []
    assert transactions[0].income_amount == 100
    assert transactions[0].counterparty_account == "622202"
    assert transactions[0].counterparty_bank == "某银行支行"
    assert transactions[1].income_amount == 0
    assert transactions[1].expense_amount == 30
    assert transactions[1].normalized_fields["direction_source"] == "transaction_type"


def test_excel_parser_finds_deep_header_and_removes_repeated_sheet(tmp_path: Path):
    path = tmp_path / "deep-header.xlsx"
    workbook = Workbook()
    detail = workbook.active
    detail.title = "明细一"
    for index in range(15):
        detail.append([f"说明行{index + 1}"])
    headers = ["交易时间", "本方账号", "借贷标志", "交易金额", "交易余额", "交易对方名称"]
    row = ["20250102103000", "622201", "进", "100.00", "100.00", "李四"]
    detail.append(headers)
    detail.append(row)
    repeated = workbook.create_sheet("附件明细")
    repeated.append(headers)
    repeated.append(row)
    workbook.save(path)

    parsed = ExcelParser().parse(path, project_id="p", source_file_id="f")

    assert len(parsed["rows"]) == 1
    assert parsed["duplicate_row_count"] == 1
    assert parsed["selected_sheets"][0]["header_row"] == 16


def test_missing_balance_marker_keeps_transaction(tmp_path: Path):
    path = tmp_path / "missing-balance.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["交易时间", "本方账号", "借贷标志", "交易金额", "交易余额"])
    sheet.append(["20250102103000", "622201", "出", "50.00", "-"])
    workbook.save(path)

    parsed = ExcelParser().parse(path, project_id="p", source_file_id="f")
    transactions, errors = rows_to_transactions(parsed["rows"], project_id="p", source_file_id="f")

    assert errors == []
    assert len(transactions) == 1
    assert transactions[0].expense_amount == 50
    assert transactions[0].balance is None


def test_sheet_context_supplies_account_owner_and_number(tmp_path: Path):
    path = tmp_path / "context.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["客户名称", "永乐村村民委员会"])
    sheet.append(["客户账号", "20100001"])
    sheet.append(["交易时间", "借贷标志", "交易金额", "交易余额", "交易对方名称"])
    sheet.append(["2026/01/02 10:00:00", "进", "100.00", "100.00", "某财政所"])
    workbook.save(path)

    parsed = ExcelParser().parse(path, project_id="p", source_file_id="f")
    transactions, errors = rows_to_transactions(parsed["rows"], project_id="p", source_file_id="f")

    assert errors == []
    assert transactions[0].account_name == "永乐村村民委员会"
    assert transactions[0].account_number == "20100001"


def test_same_transaction_values_on_different_account_sheets_are_not_deduplicated(tmp_path: Path):
    path = tmp_path / "multi-account.xlsx"
    workbook = Workbook()
    first = workbook.active
    first.title = "账户一"
    first.append(["客户名称", "甲账户"])
    first.append(["客户账号", "60000001"])
    first.append(["交易时间", "借贷标志", "交易金额", "交易余额", "交易对方名称"])
    first.append(["2026-01-02 10:00:00", "进", "100.00", "100.00", "某财政所"])
    second = workbook.create_sheet("账户二")
    second.append(["客户名称", "乙账户"])
    second.append(["客户账号", "60000002"])
    second.append(["交易时间", "借贷标志", "交易金额", "交易余额", "交易对方名称"])
    second.append(["2026-01-02 10:00:00", "进", "100.00", "100.00", "某财政所"])
    workbook.save(path)

    parsed = ExcelParser().parse(path, project_id="p", source_file_id="f")
    transactions, errors = rows_to_transactions(parsed["rows"], project_id="p", source_file_id="f")

    assert errors == []
    assert parsed["duplicate_row_count"] == 0
    assert {item.account_number for item in transactions} == {"60000001", "60000002"}


def test_xlsx_content_with_xls_extension_uses_real_file_format(tmp_path: Path):
    xlsx_path = tmp_path / "source.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["交易日期", "本方账号", "借贷标志", "交易金额", "余额"])
    sheet.append(["2026-01-02", "20100001", "进", "88.00", "88.00"])
    workbook.save(xlsx_path)
    misnamed_path = tmp_path / "对公明细.xls"
    misnamed_path.write_bytes(xlsx_path.read_bytes())

    parsed = ExcelParser().parse(misnamed_path, project_id="p", source_file_id="f")
    transactions, errors = rows_to_transactions(parsed["rows"], project_id="p", source_file_id="f")

    assert errors == []
    assert len(transactions) == 1
    assert transactions[0].income_amount == 88
