from app.utils.text import repair_mojibake_filename


def test_repair_mojibake_filename_restores_chinese_name():
    original = "演示查询[2026]001号-测试人员-信用卡账户交易明细EXCEL.xls"
    corrupted = original.encode("gbk").decode("latin1").encode("utf-8").decode("gbk")

    repaired = repair_mojibake_filename(corrupted)

    assert repaired == original
