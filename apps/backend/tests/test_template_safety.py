import json

from app.services.import_service import ImportService
from app.services.template_service import TemplateService


def _cell(value: str) -> dict:
    return {"scope": "流水", "row": 1, "column": 1, "value": value}


def test_stale_template_conflicts_are_removed_before_parsing():
    safe, rejected = ImportService._sanitize_template_mapping({
        "transaction_date": _cell("入账日期"),
        "transaction_time": _cell("入账金额"),
        "transaction_amount": _cell("入账金额"),
        "income_amount": _cell("入账金额"),
        "expense_amount": _cell("入账金额"),
        "account_name": _cell("姓名"),
    })

    assert set(safe) == {"transaction_date", "transaction_amount", "account_name"}
    assert set(rejected) == {"transaction_time", "income_amount", "expense_amount"}


def test_confirmed_bank_template_is_not_forced_without_bank_identity():
    template = {
        "id": "template-1",
        "template_name": "中国农业银行流水模板",
        "bank_name": "中国农业银行",
        "field_mapping_json": json.dumps({
            "transaction_date": _cell("入账日期"),
            "transaction_amount": _cell("入账金额"),
        }, ensure_ascii=False),
        "header_features_json": "{}",
        "structure_features_json": json.dumps({"confirmed_by_user": True}, ensure_ascii=False),
        "text_features_json": "{}",
    }
    fingerprint = {
        "standard_fields": ["transaction_date", "transaction_amount"],
        "headers": ["入账日期", "入账金额"],
        "titles": [],
        "sheets": ["流水"],
        "detected_banks": [],
    }

    scored = TemplateService()._score_template(template, fingerprint)

    assert scored["score"] < 90


def test_reference_template_uses_column_order_without_inventing_bank(monkeypatch):
    service = TemplateService()
    headers = ["交易日期", "收入金额", "支出金额", "账号"]
    signature = [list(cell) for cell in service.reference_header_signature(headers)]
    field_mapping = {field: {"value": header} for field, _, header in signature}
    template = {
        "id": "reference-template",
        "template_name": "通用交易流水",
        "file_type": "xls",
        "bank_name": "未识别银行",
        "field_mapping_json": json.dumps(field_mapping),
        "layout_features_json": json.dumps({"reference_headers": signature}),
    }
    monkeypatch.setattr(service, "list_templates", lambda: [template])
    monkeypatch.setattr(service, "get_template", lambda _: {"field_mapping": field_mapping})

    def fingerprint(_, __, *, include_reference_headers):
        assert include_reference_headers
        layout = [list(cell) for cell in service.reference_header_signature(headers)]
        return {"headers": headers, "standard_fields": list(field_mapping), "titles": [], "sheets": [],
                "reference_headers": [layout]}

    monkeypatch.setattr(service, "_fingerprint", fingerprint)
    source = {"stored_path": "sample.xls", "original_filename": "sample.xls", "file_type": "xls"}
    match = service.match_file(source)
    assert match["action"] == "auto_apply"
    assert match["best_match"]["bank_name"] == "未识别银行"

    headers[1], headers[2] = headers[2], headers[1]
    assert service.match_file(source)["action"] == "generic_recognition"
