from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib import colors

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.services.analysis_scope_service import ANALYSIS_STATUSES
from app.services.analysis_service import analysis_service
from app.services.log_service import write_operation_log
from app.services.project_service import project_service
from app.services.risk_service import risk_service
from app.services.statistics_service import statistics_service
from app.services.extended_field_service import extended_field_service
from app.services.clue_merge_service import clue_merge_service
from app.services.legacy_special_fund_adapter import legacy_special_fund_adapter
from app.utils.export import export_path, preserve_excel_text


class ReportService:
    def export_docx(self, project_id: str, report_type: str = "综合报告") -> Path:
        extended_field_service.enrich_project(project_id)
        project = project_service.get_project(project_id)
        if not project: raise ValueError("项目不存在")
        report_context = self._build_report_context(project_id)
        document = Document()
        document.add_heading("银行流水智能分析报告", 0)
        document.add_paragraph(f"项目名称：{project['project_name']}\n项目编号：{project['project_code']}\n生成时间：{datetime.now():%Y-%m-%d %H:%M:%S}\n数据范围：仅包含已通过自动校验或人工复核的流水。\n{self._report_scope_text(report_context)}")
        document.add_heading("账户画像", level=1)
        table = document.add_table(rows=1, cols=6)
        for cell, label in zip(table.rows[0].cells, ["账号", "户名", "总收入", "总支出", "交易笔数", "活跃天数"]): cell.text = label
        for item in analysis_service.account_summaries(project_id):
            cells = table.add_row().cells
            for cell, key in zip(cells, ("account_number", "account_name", "total_income", "total_expense", "transaction_count", "active_days")): cell.text = str(item.get(key) or "")
        document.add_heading("人员资金画像", level=1)
        for item in analysis_service.person_summaries(project_id):
            document.add_paragraph(
                f"{item['person_name']}｜关联账户 {item['account_count']} 个｜对外流入 {item['external_income']} 元｜"
                f"对外流出 {item['external_expense']} 元｜内部划转支出 {item['internal_expense']} 元。"
            )
        catalog = statistics_service.catalog(project_id)
        low_fields = [item["label"] for item in catalog["fields"] if 0 < item["coverage"] < 0.8]
        document.add_heading("数据完整率", level=1)
        document.add_paragraph(f"本报告纳入 {catalog['transaction_count']} 笔已确认流水。完整率低于80%的字段：{'、'.join(low_fields) or '无'}。缺失字段不用于形成确定性结论。")
        document.add_heading("风险线索", level=1)
        for risk in report_context["risks"]:
            document.add_paragraph(f"{risk['rule_name']}｜等级：{risk['risk_level']}｜系统判断把握：{risk['confidence']}\n依据：{risk.get('calculation_detail')}")
        if report_type == "主体增强综合报告":
            self._add_special_fund_docx_section(document, report_context["special_fund_anomalies"])
            self._add_enhanced_docx_section(document, report_context["enhanced_clues"])
        document.add_heading("重点交易明细与证据定位", level=1)
        for item in self._transactions(project_id, limit=200):
            document.add_paragraph(f"{item['transaction_date']} 收入{item['income_amount']} 支出{item['expense_amount']} 对手方{item['counterparty_name'] or ''}；原始文件{item['source_file_id']}，第{item['source_page'] or '-'}页，第{item['source_row'] or '-'}行。")
        path = self._report_path(project, report_type, "docx")
        document.save(path)
        self._log_export(project_id, report_type, path, report_context)
        return path

    def export_pdf(self, project_id: str, report_type: str = "综合报告") -> Path:
        extended_field_service.enrich_project(project_id)
        project = project_service.get_project(project_id)
        if not project: raise ValueError("项目不存在")
        report_context = self._build_report_context(project_id)
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        path = self._report_path(project, report_type, "pdf")
        styles = getSampleStyleSheet(); styles["Normal"].fontName = "STSong-Light"; styles["Title"].fontName = "STSong-Light"; styles["Heading2"].fontName = "STSong-Light"
        story = [Paragraph("银行流水智能分析报告", styles["Title"]), Spacer(1, .3*cm), self._paragraph(f"项目名称：{project['project_name']}\n项目编号：{project['project_code']}\n生成时间：{datetime.now():%Y-%m-%d %H:%M:%S}\n数据范围：仅包含已通过自动校验或人工复核的流水。\n{self._report_scope_text(report_context)}", styles["Normal"]), Spacer(1, .3*cm), Paragraph("账户画像", styles["Heading2"])]
        account_rows = [["账号", "户名", "总收入", "总支出", "笔数"]] + [[str(item.get(key) or "") for key in ("account_number", "account_name", "total_income", "total_expense", "transaction_count")] for item in analysis_service.account_summaries(project_id)]
        table = Table(account_rows, repeatRows=1, colWidths=[3.1*cm, 3*cm, 3*cm, 3*cm, 1.4*cm]); table.setStyle(TableStyle([("FONTNAME", (0,0), (-1,-1), "STSong-Light"), ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#E8F1FD")), ("GRID", (0,0), (-1,-1), .25, colors.HexColor("#C7D5E8")), ("FONTSIZE", (0,0), (-1,-1), 8)])); story.append(table)
        if report_type == "主体增强综合报告":
            story += [Spacer(1, .3*cm), Paragraph("专项资金异常事实", styles["Heading2"])]
            anomalies = report_context["special_fund_anomalies"]
            if not anomalies:
                story.append(Paragraph("当前项目尚未形成专项资金异常事实。", styles["Normal"]))
            for anomaly in anomalies:
                story.append(self._paragraph(self._special_fund_text(anomaly), styles["Normal"]))
            story += [Spacer(1, .3*cm), Paragraph("主体身份与职权增强线索", styles["Heading2"])]
            clues = report_context["enhanced_clues"]
            if not clues:
                story.append(Paragraph("当前项目尚未形成主体增强线索。", styles["Normal"]))
            for clue in clues:
                story.append(self._paragraph(self._enhanced_clue_text(clue), styles["Normal"]))
        story += [Spacer(1, .3*cm), Paragraph("重点交易证据定位（前200笔）", styles["Heading2"])]
        for item in self._transactions(project_id, limit=200): story.append(self._paragraph(f"{item['transaction_date']}｜收入 {item['income_amount']}｜支出 {item['expense_amount']}｜对手方 {item['counterparty_name'] or ''}｜原始文件 {item['source_file_id']} 第{item['source_page'] or '-'}页 第{item['source_row'] or '-'}行", styles["Normal"]))
        SimpleDocTemplate(str(path), pagesize=A4, rightMargin=1.5*cm, leftMargin=1.5*cm, topMargin=1.5*cm, bottomMargin=1.5*cm).build(story)
        self._log_export(project_id, report_type, path, report_context)
        return path

    def _build_report_context(self, project_id: str) -> dict:
        with get_sqlite_connection() as conn:
            state = conn.execute(
                """SELECT data_version, analyzed_version, status
                   FROM project_analysis_state WHERE project_id = ?""",
                (project_id,),
            ).fetchone()
            snapshot = conn.execute(
                """SELECT id, analysis_mode, main_subject_id, completed_at
                   FROM analysis_config_snapshots
                   WHERE project_id = ? AND run_status = 'COMPLETED'
                   ORDER BY completed_at DESC, created_at DESC, id DESC LIMIT 1""",
                (project_id,),
            ).fetchone()
        data_version = int(state["data_version"] if state else 0)
        analyzed_version = int(state["analyzed_version"] if state else 0)
        status = str(state["status"] if state else "current")
        snapshot_id = snapshot["id"] if snapshot else None
        risks = risk_service.list_risks(project_id)
        anomalies = legacy_special_fund_adapter.list_anomalies(project_id, snapshot_id)
        clues = clue_merge_service.list(project_id, snapshot_id)
        stale = status != "current" or data_version != analyzed_version
        labels = {
            "current": "已更新",
            "queued": "等待更新",
            "running": "正在更新",
            "stale": "有新流水尚未分析",
            "failed": "最近一次更新失败",
        }
        warning = ""
        if stale:
            warning = (
                f"警告：当前项目数据版本为{data_version}，风险分析完成到版本{analyzed_version}；"
                "本报告中的账户和流水统计可能包含新数据，但风险、专项资金和主体增强结果可能仍来自较早分析。"
            )
        return {
            "data_version": data_version,
            "analyzed_version": analyzed_version,
            "analysis_status": status,
            "analysis_status_label": labels.get(status, status),
            "analysis_is_stale": stale,
            "scope_warning": warning,
            "latest_completed_snapshot_id": snapshot_id,
            "latest_completed_snapshot_at": snapshot["completed_at"] if snapshot else None,
            "latest_analysis_mode": snapshot["analysis_mode"] if snapshot else None,
            "latest_main_subject_id": snapshot["main_subject_id"] if snapshot else None,
            "special_fund_snapshot_id": anomalies[0].get("analysis_config_snapshot_id") if anomalies else None,
            "enhanced_snapshot_id": clues[0].get("analysis_config_snapshot_id") if clues else None,
            "risks": risks,
            "special_fund_anomalies": anomalies,
            "enhanced_clues": clues,
        }

    @staticmethod
    def _report_context_log_fields(report_context: dict) -> dict:
        return {
            "data_version": report_context["data_version"],
            "analyzed_version": report_context["analyzed_version"],
            "analysis_status": report_context["analysis_status"],
            "analysis_is_stale": report_context["analysis_is_stale"],
            "latest_completed_snapshot_id": report_context.get("latest_completed_snapshot_id"),
            "special_fund_snapshot_id": report_context.get("special_fund_snapshot_id"),
            "enhanced_snapshot_id": report_context.get("enhanced_snapshot_id"),
            "risk_count": len(report_context["risks"]),
            "special_fund_anomaly_count": len(report_context["special_fund_anomalies"]),
            "enhanced_clue_count": len(report_context["enhanced_clues"]),
        }

    @staticmethod
    def _report_scope_text(report_context: dict) -> str:
        summary = (
            f"分析更新状态：{report_context['analysis_status_label']}；"
            f"项目数据版本：{report_context['data_version']}；"
            f"已分析版本：{report_context['analyzed_version']}；"
            f"最近成功分析快照：{report_context.get('latest_completed_snapshot_id') or '尚无'}。"
        )
        return f"{summary}\n{report_context['scope_warning']}" if report_context["scope_warning"] else summary

    def _report_path(self, project: dict, report_type: str, extension: str) -> Path:
        return export_path(project["project_code"], report_type, extension)

    @staticmethod
    def _paragraph(text: str, style):
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    def _log_export(self, project_id: str, report_type: str, path: Path, report_context: dict) -> None:
        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="EXPORT_REPORT",
            target_type="project_report",
            target_id=project_id,
            detail={
                "report_type": report_type,
                "format": path.suffix[1:],
                "filename": path.name,
                **self._report_context_log_fields(report_context),
            },
        )

    def _transactions(self, project_id: str, limit: int | None = None) -> list[dict]:
        limit_sql = f" LIMIT {int(limit)}" if limit else ""
        with get_duckdb_connection() as conn:
            rows = conn.execute(f"""SELECT transaction_date, income_amount, expense_amount, counterparty_name, source_file_id, source_page, source_row FROM transactions WHERE project_id = ? AND verification_status IN (?, ?) ORDER BY transaction_date ASC NULLS LAST, source_row ASC{limit_sql}""", [project_id, *ANALYSIS_STATUSES]).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    def export_excel(self, project_id: str, report_type: str = "综合报告") -> Path:
        extended_field_service.enrich_project(project_id)
        project = project_service.get_project(project_id)
        if not project:
            raise ValueError("项目不存在")
        report_context = self._build_report_context(project_id)

        workbook = Workbook()
        workbook.remove(workbook.active)
        self._add_overview(workbook, project, report_context)
        if report_type in {"综合报告", "主体增强综合报告", "账户画像", "人员资金画像"}:
            self._add_people_sheet(workbook, project_id)
            self._add_account_sheet(workbook, project_id)
        if report_type in {"综合报告", "主体增强综合报告", "交易对手"}:
            self._add_counterparty_sheet(workbook, project_id)
        if report_type in {"综合报告", "主体增强综合报告", "风险线索"}:
            self._add_risk_sheet(workbook, report_context["risks"])
        if report_type == "主体增强综合报告":
            self._add_special_fund_sheet(workbook, report_context["special_fund_anomalies"])
            self._add_enhanced_clue_sheet(workbook, project_id, report_context["enhanced_clues"])
        if report_type in {"综合报告", "主体增强综合报告", "重点交易明细"}:
            self._add_transaction_sheet(workbook, project_id)
        if report_type in {"综合报告", "主体增强综合报告", "数据完整率"}:
            self._add_quality_sheet(workbook, project_id)
        if report_type in {"综合报告", "主体增强综合报告", "时间分析"}:
            self._add_time_sheet(workbook, project_id)

        file_path = self._report_path(project, report_type, "xlsx")
        preserve_excel_text(workbook)
        workbook.save(file_path)
        self._log_export(project_id, report_type, file_path, report_context)
        return file_path

    def _new_sheet(self, workbook: Workbook, title: str, headers: list[str]):
        sheet = workbook.create_sheet(title)
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="0B63CE")
        sheet.freeze_panes = "A2"
        return sheet

    def _finish_sheet(self, sheet) -> None:
        for column_cells in sheet.columns:
            length = max(len(str(cell.value or "")) for cell in column_cells[:100])
            sheet.column_dimensions[get_column_letter(column_cells[0].column)].width = min(max(length + 2, 12), 36)
        sheet.auto_filter.ref = sheet.dimensions

    def _add_overview(self, workbook: Workbook, project: dict, report_context: dict) -> None:
        sheet = workbook.create_sheet("项目概览")
        sheet.append(["银行流水智能分析报告"])
        sheet["A1"].font = Font(bold=True, size=16, color="0B63CE")
        for label, value in (
            ("项目名称", project.get("project_name")),
            ("项目编号", project.get("project_code")),
            ("调查开始日期", project.get("investigation_start_date") or ""),
            ("调查结束日期", project.get("investigation_end_date") or ""),
            ("生成时间", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            ("数据范围", "仅包含已通过自动校验或人工复核的流水"),
            ("分析更新状态", report_context["analysis_status_label"]),
            ("项目数据版本", report_context["data_version"]),
            ("已分析数据版本", report_context["analyzed_version"]),
            ("最近成功分析快照", report_context.get("latest_completed_snapshot_id") or "尚无"),
            ("专项资金事实快照", report_context.get("special_fund_snapshot_id") or "尚无"),
            ("主体增强线索快照", report_context.get("enhanced_snapshot_id") or "尚无"),
            ("报告结果数量", f"默认线索{len(report_context['risks'])}条；专项资金事实{len(report_context['special_fund_anomalies'])}条；主体增强线索{len(report_context['enhanced_clues'])}条"),
            ("口径提示", report_context["scope_warning"] or "分析结果与当前项目数据版本一致"),
        ):
            sheet.append([label, value])
        sheet.column_dimensions["A"].width = 20
        sheet.column_dimensions["B"].width = 48

    def _add_account_sheet(self, workbook: Workbook, project_id: str) -> None:
        sheet = self._new_sheet(workbook, "账户画像", ["账号", "账户名称", "银行", "账户类型", "类型依据", "起始日期", "结束日期", "总收入", "总支出", "净流入", "交易笔数", "活跃天数", "最大收入", "最大支出"])
        for item in analysis_service.account_summaries(project_id):
            sheet.append([item.get(key) for key in ("account_number", "account_name", "bank_name", "account_type_label", "account_type_basis", "start_date", "end_date", "total_income", "total_expense", "net_income", "transaction_count", "active_days", "max_income", "max_expense")])
        self._finish_sheet(sheet)

    def _add_people_sheet(self, workbook: Workbook, project_id: str) -> None:
        sheet = self._new_sheet(workbook, "人员资金画像", ["账户所有人", "账户数", "已确认账户", "起始日期", "结束日期", "交易笔数", "对外流入", "对外流出", "对外净流入", "内部划转收入", "内部划转支出"])
        for item in analysis_service.person_summaries(project_id):
            sheet.append([item.get(key) for key in ("person_name", "account_count", "verified_account_count", "start_date", "end_date", "transaction_count", "external_income", "external_expense", "net_external", "internal_income", "internal_expense")])
        self._finish_sheet(sheet)

    def _add_counterparty_sheet(self, workbook: Workbook, project_id: str) -> None:
        sheet = self._new_sheet(workbook, "交易对手", ["本方账号", "本方户名", "交易对手", "对方账号", "对方开户行", "对象类型", "交易次数", "收入金额", "支出金额", "净额", "首次交易", "最后交易", "最大单笔", "常见摘要"])
        for account in analysis_service.account_summaries(project_id):
            for item in analysis_service.counterparty_rankings(project_id, account["account_number"]):
                sheet.append([account["account_number"], account.get("account_name"), *[item.get(key) for key in ("counterparty_name", "counterparty_account", "counterparty_bank", "object_type", "transaction_count", "income_amount", "expense_amount", "net_amount", "first_transaction_date", "last_transaction_date", "max_transaction_amount", "common_summary")]])
        self._finish_sheet(sheet)

    def _add_risk_sheet(self, workbook: Workbook, risks: list[dict]) -> None:
        sheet = self._new_sheet(workbook, "风险线索", ["规则", "风险等级", "系统判断把握", "涉及账户", "涉及交易对手", "涉及交易", "规则参数", "计算过程", "核查状态", "创建时间"])
        for item in risks:
            sheet.append([
                item.get("rule_name"), item.get("risk_level"), item.get("confidence"),
                "、".join(item.get("involved_accounts") or []), "、".join(item.get("involved_counterparties") or []),
                "、".join(item.get("involved_transactions") or []), str(item.get("rule_params") or {}),
                str(item.get("calculation_detail") or {}), item.get("review_status"), item.get("created_at"),
            ])
        self._finish_sheet(sheet)

    def _add_enhanced_clue_sheet(self, workbook: Workbook, project_id: str, clues: list[dict]) -> None:
        sheet = self._new_sheet(workbook, "主体增强重点线索", [
            "线索名称", "主要对象", "增强场景", "场景版本", "主体画像版本", "分析记录", "检测来源", "流转异常程度", "资金性质判断把握", "材料覆盖程度", "原始流水质量", "使用限制",
            "当前核查优先级", "系统原始优先级", "原规则分", "身份背景加分",
            "增强原因", "关联职权", "专项资金背景", "支持依据", "已核实正常解释或反向依据", "待核对正常解释",
            "尚缺材料", "涉及交易ID", "来源规则", "旧专项规则结果", "核查状态", "核查结论", "生成时间",
        ])
        for item in clues:
            sheet.append([
                item.get("output_label") or item.get("title"), self._subject_name(project_id, item.get("main_subject_id")), item.get("scenario_id"),
                item.get("scenario_version"), item.get("subject_profile_version"), item.get("analysis_config_snapshot_id"),
                self._join_text(item.get("source_engines"), separator="、"),
                item.get("flow_anomaly_score"), item.get("fund_nature_confidence"),
                item.get("evidence_completeness_score"), item.get("data_quality_score"),
                self._enhanced_quality_warning(item) or "现有材料可用于继续核查，仍不得替代人工认定",
                item.get("adjusted_priority_score", item.get("priority_score")), item.get("priority_score"),
                item.get("existing_base_score"), item.get("enhanced_score"),
                self._join_text(item.get("enhancement_reasons")),
                self._join_text(item.get("authority_context"), formatter=self._authority_text),
                str(item.get("fund_nature_context") or {}),
                self._join_text(item.get("supporting_facts"), formatter=self._fact_text),
                self._join_text(item.get("counterevidence"), formatter=self._fact_text),
                self._join_text(item.get("normal_explanations")),
                self._join_text(item.get("missing_elements")), self._join_text(item.get("transactions"), separator="、"),
                self._join_text(item.get("source_rule_ids"), separator="、"),
                self._join_text(item.get("legacy_result_ids"), separator="、"),
                item.get("review_status"), item.get("review_conclusion"), item.get("created_at"),
            ])
        self._finish_sheet(sheet)

    def _add_special_fund_sheet(self, workbook: Workbook, anomalies: list[dict]) -> None:
        sheet = self._new_sheet(workbook, "专项资金异常事实", [
            "事实名称", "事实类型", "核查等级", "判断把握", "当前核查优先级", "涉及金额", "涉及交易笔数",
            "涉及账户", "涉及交易对手", "发生了什么", "支持依据", "来源算法", "来源规则",
            "旧算法版本", "对应专项资金项目", "项目匹配把握", "项目匹配依据",
            "专项资金背景状态", "背景资料完整度", "已记录正常解释", "建议核对正常解释",
            "尚缺材料", "核查状态", "人工说明", "涉及交易ID", "生成时间",
        ])
        for item in anomalies:
            sheet.append([
                item.get("title"), item.get("anomaly_type"), item.get("risk_level"), item.get("confidence"),
                item.get("review_priority_score", self._as_float(item.get("confidence")) * 100),
                item.get("total_amount"), item.get("transaction_count"),
                self._join_text(item.get("involved_accounts"), separator="、"),
                self._join_text(item.get("involved_counterparties"), separator="、"), item.get("description"),
                self._join_text(item.get("supporting_facts"), formatter=self._fact_text),
                item.get("source_engine"), item.get("legacy_rule_id"), item.get("legacy_algorithm_version"),
                item.get("special_fund_program_name") or "项目待核对", item.get("fund_context_confidence") or 0,
                self._join_text(item.get("fund_context_reasons")),
                item.get("context_status"), item.get("evidence_completeness_score"),
                self._join_text(item.get("counterevidence"), formatter=self._fact_text),
                self._join_text(item.get("normal_explanation_candidates")),
                self._join_text(item.get("missing_elements")),
                item.get("review_status"), item.get("review_conclusion"),
                self._join_text(item.get("involved_transactions"), separator="、"), item.get("created_at"),
            ])
        self._finish_sheet(sheet)

    def _add_special_fund_docx_section(self, document: Document, anomalies: list[dict]) -> None:
        document.add_heading("专项资金异常事实", level=1)
        if not anomalies:
            document.add_paragraph("当前项目尚未形成专项资金异常事实。")
            return
        for item in anomalies:
            document.add_heading(item.get("title") or "专项资金异常事实", level=2)
            document.add_paragraph(self._special_fund_text(item))

    @staticmethod
    def _special_fund_text(item: dict) -> str:
        confidence = ReportService._as_float(item.get("fund_context_confidence"))
        counter = ReportService._join_text(item.get("counterevidence"), formatter=ReportService._fact_text) or "暂无"
        missing = ReportService._join_text(item.get("missing_elements")) or "暂无"
        return (
            f"{item.get('title')}｜涉及金额：{item.get('total_amount')}元｜涉及交易：{item.get('transaction_count')}笔｜"
            f"对应专项资金项目：{item.get('special_fund_program_name') or '待核对'}｜"
            f"项目匹配把握：{round(confidence * 100)}%｜"
            f"检测来源：{item.get('source_engine')}｜来源规则：{item.get('legacy_rule_id')}｜"
            f"系统发现：{item.get('description')}｜核查状态：{item.get('review_status') or 'pending'}｜"
            f"人工说明：{item.get('review_conclusion') or '暂无'}｜"
            f"已记录正常解释：{counter}｜尚缺材料：{missing}｜"
            "说明：该结果只用于确定核查范围，不代表已经认定资金用途违法或异常。"
        )

    def _add_enhanced_docx_section(self, document: Document, clues: list[dict]) -> None:
        document.add_heading("主体身份与职权增强线索", level=1)
        if not clues:
            document.add_paragraph("当前项目尚未形成主体增强线索。")
            return
        for clue in clues:
            document.add_heading(clue.get("output_label") or clue.get("title") or "增强线索", level=2)
            document.add_paragraph(self._enhanced_clue_text(clue))

    def _enhanced_clue_text(self, clue: dict) -> str:
        support = self._join_text(clue.get("supporting_facts"), formatter=self._fact_text) or "暂无"
        counter = self._join_text(clue.get("counterevidence"), formatter=self._fact_text) or "暂无"
        normal_candidates = self._join_text(clue.get("normal_explanations")) or "暂无"
        missing = self._join_text(clue.get("missing_elements")) or "暂无"
        engines = self._join_text(clue.get("source_engines"), separator="、") or "主体增强分析"
        rules = self._join_text(clue.get("source_rule_ids"), separator="、") or "无单独规则编号"
        transactions = self._join_text(clue.get("transactions"), separator="、") or "暂无"
        quality_warning = self._enhanced_quality_warning(clue) or "现有材料可用于继续核查，仍不得替代人工认定"
        return (
            f"{clue.get('output_label') or clue.get('title')}｜当前核查优先级：{clue.get('adjusted_priority_score', clue.get('priority_score'))}｜"
            f"系统原始优先级：{clue.get('priority_score')}｜"
            f"原规则分：{clue.get('existing_base_score')}｜身份背景加分：{clue.get('enhanced_score')}｜"
            f"分析场景：{clue.get('scenario_id') or '待记录'}（版本{clue.get('scenario_version') or '1.0.0'}）｜"
            f"主体画像版本：{clue.get('subject_profile_version') or '待记录'}｜检测来源：{engines}｜来源规则：{rules}｜"
            f"分析记录：{clue.get('analysis_config_snapshot_id') or '待记录'}｜涉及交易：{transactions}｜"
            f"流转异常程度：{clue.get('flow_anomaly_score', 0)}｜资金性质判断把握：{clue.get('fund_nature_confidence', 0)}｜"
            f"材料覆盖程度：{clue.get('evidence_completeness_score', 0)}｜原始流水质量：{clue.get('data_quality_score', 0)}｜"
            f"使用限制：{quality_warning}｜"
            f"支持依据：{support}｜已核实正常解释或反向依据：{counter}｜待核对正常解释：{normal_candidates}｜尚缺材料：{missing}｜"
            f"核查状态：{clue.get('review_status')}。"
        )

    @staticmethod
    def _enhanced_quality_warning(clue: dict) -> str:
        raw_missing = clue.get("missing_elements")
        missing_items = raw_missing if isinstance(raw_missing, (list, tuple, set)) else ([raw_missing] if raw_missing else [])
        saved_warnings = [
            str(item) for item in missing_items
            if any(marker in str(item) for marker in (
                "原始流水质量", "材料覆盖不足", "只能作为待核线索", "不能作为确定性结论",
            ))
        ]
        if saved_warnings:
            return "；".join(dict.fromkeys(saved_warnings))
        warnings = []
        data_quality = float(clue.get("data_quality_score") or 0)
        evidence = float(clue.get("evidence_completeness_score") or 0)
        if data_quality < 70:
            warnings.append("原始流水质量不足，只能作为待核线索，需先核对原始文件和关键字段")
        if evidence < 60:
            warnings.append("材料覆盖不足，不能作为确定性结论，需先补齐关键依据")
        return "；".join(warnings)

    @staticmethod
    def _fact_text(item) -> str:
        if not isinstance(item, dict):
            return str(item)
        if item.get("fact_type") == "SUBJECT_RELATIONSHIP":
            base = str(item.get("description") or "主体关系依据")
            period = (
                f"{item.get('valid_from') or '起始待核对'}至{item.get('valid_to') or '结束待核对'}"
                if item.get("valid_from") or item.get("valid_to") else "有效时间待核对"
            )
            source = f"；依据：{item.get('source_text')}" if item.get("source_text") else ""
            return f"{base}；{period}{source}"
        if item.get("fact_type") == "ACCOUNT_OWNERSHIP":
            base = str(item.get("description") or "账户归属依据")
            details = []
            evidence = item.get("ownership_evidence")
            for entry in evidence if isinstance(evidence, list) else []:
                if not isinstance(entry, dict):
                    continue
                period = (
                    f"{entry.get('valid_from') or '起始待核对'}至{entry.get('valid_to') or '结束待核对'}"
                    if entry.get("valid_from") or entry.get("valid_to") else "有效时间待核对"
                )
                source = f"，依据：{entry.get('source_text')}" if entry.get("source_text") else ""
                details.append(f"{period}{source}")
            return f"{base}；{'；'.join(details[:3])}" if details else base
        if item.get("fact_type") == "SUBJECT_AUTHORITY":
            base = str(item.get("description") or "主体职权依据")
            authority_items = item.get("authority_evidence") if isinstance(item.get("authority_evidence"), list) else []
            resource_items = item.get("resource_evidence") if isinstance(item.get("resource_evidence"), list) else []
            details = [ReportService._authority_text(entry) for entry in [*authority_items, *resource_items] if isinstance(entry, dict)]
            return f"{base}；{'；'.join(details)}" if details else base
        if item.get("fact_type") == "DUTY_EVENT":
            base = str(item.get("description") or "履职事项依据")
            events = item.get("event_evidence") if isinstance(item.get("event_evidence"), list) else []
            details = [ReportService._duty_event_text(event) for event in events if isinstance(event, dict)]
            return f"{base}；{'；'.join(details)}" if details else base
        for key in ("description", "fact", "text", "reason", "source_text"):
            if item.get(key):
                return str(item[key])
        return str(item)

    @staticmethod
    def _authority_text(item) -> str:
        if not isinstance(item, dict):
            return str(item)
        label = str(item.get("authority_tag") or item.get("resource_tag") or item.get("name") or "职权或管理资源")
        period = (
            f"{item.get('valid_from') or '起始待核对'}至{item.get('valid_to') or '结束待核对'}"
            if item.get("valid_from") or item.get("valid_to") else "有效时间待核对"
        )
        status = {"verified": "已核实", "pending": "待核实", "system_inference": "系统提示", "excluded": "已排除"}.get(
            str(item.get("verification_status") or "pending"), str(item.get("verification_status") or "待核实")
        )
        confidence = item.get("confidence")
        confidence_text = f"，可信度{round(float(confidence) * 100)}%" if isinstance(confidence, (int, float)) else ""
        source = item.get("source_text") or item.get("source_id")
        source_text = f"，依据：{source}" if source else "，依据待补充"
        return f"{label}（{period}，{status}{confidence_text}{source_text}）"

    @staticmethod
    def _duty_event_text(item) -> str:
        if not isinstance(item, dict):
            return str(item)
        name = str(item.get("event_name") or item.get("event_type") or "履职事项")
        period = (
            f"{item.get('event_date') or '开始待核对'}至{item.get('event_end_date') or item.get('event_date') or '结束待核对'}"
            if item.get("event_date") or item.get("event_end_date") else "时间待核对"
        )
        details = [period]
        if item.get("project_name"):
            details.append(f"项目：{item['project_name']}")
        if item.get("contract_id"):
            details.append(f"合同：{item['contract_id']}")
        if item.get("acceptance_reference"):
            details.append(f"验收或拨付依据：{item['acceptance_reference']}")
        nature = {
            "objective_record": "客观材料", "case_assessment": "办案判断",
            "statement": "人员陈述", "system_inference": "系统提示",
        }.get(str(item.get("information_nature") or ""))
        if nature:
            details.append(f"信息来源：{nature}")
        if item.get("source_text"):
            details.append(f"依据说明：{item['source_text']}")
        documents = item.get("source_document_ids")
        if isinstance(documents, list) and documents:
            details.append(f"来源材料：{'、'.join(str(value) for value in documents)}")
        reasons = item.get("correlation_reasons")
        if isinstance(reasons, list) and reasons:
            details.append(f"关联理由：{'、'.join(str(value) for value in reasons)}")
        if item.get("correlation_score") is not None:
            details.append(f"关联程度：{round(float(item['correlation_score']))}%")
        return f"{name}（{'，'.join(details)}）"

    @staticmethod
    def _join_text(values, *, separator: str = "；", formatter=None) -> str:
        if values is None or values == "":
            return ""
        items = values if isinstance(values, (list, tuple, set)) else [values]
        render = formatter or str
        return separator.join(render(item) for item in items)

    @staticmethod
    def _as_float(value) -> float:
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _subject_name(project_id: str, person_id: str | None) -> str:
        if not person_id:
            return ""
        with get_sqlite_connection() as conn:
            row = conn.execute(
                "SELECT person_name FROM project_people WHERE project_id = ? AND id = ?",
                (project_id, person_id),
            ).fetchone()
        return str(row["person_name"] if row else person_id)

    def _add_transaction_sheet(self, workbook: Workbook, project_id: str) -> None:
        sheet = self._new_sheet(workbook, "重点交易明细", ["交易日期", "交易时间", "星期", "工作日类型", "收入", "支出", "余额", "本方账号", "本方卡号", "本方名称", "标准交易对手", "原始对方户名", "交易对手账号", "对方开户行", "摘要", "交易分类", "渠道分类", "资金来源", "资金性质", "资金去向", "资金用途", "内部划转状态", "内部划转依据", "识别把握", "审核状态", "原始文件ID", "原始页码", "原始行号"])
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                SELECT transaction_date, transaction_time, weekday_name, day_type, income_amount, expense_amount, balance,
                       account_number, card_number, account_name, counterparty_name, original_counterparty_name, counterparty_account, counterparty_bank,
                       transaction_summary, transaction_category, channel_category,
                       COALESCE(NULLIF(source_manual_type, ''), direct_source_type), fund_nature,
                       direct_destination_type, fund_use_nature, internal_transfer_status, internal_transfer_reason,
                       extraction_confidence, verification_status,
                       source_file_id, source_page, source_row
                FROM transactions
                WHERE project_id = ? AND verification_status IN (?, ?)
                ORDER BY transaction_date ASC NULLS LAST, source_row ASC NULLS LAST
                """,
                [project_id, *ANALYSIS_STATUSES],
            ).fetchall()
        for row in rows:
            sheet.append(list(row))
        self._finish_sheet(sheet)

    def _add_quality_sheet(self, workbook: Workbook, project_id: str) -> None:
        catalog = statistics_service.catalog(project_id)
        sheet = self._new_sheet(workbook, "数据完整率", ["分类", "字段", "用途", "有数据笔数", "缺失笔数", "完整率", "是否可用"])
        for item in catalog["fields"]:
            sheet.append([item["category"], item["label"], item["description"], item["filled_count"], item["missing_count"], item["coverage"], "是" if item["available"] else "否"])
        self._finish_sheet(sheet)

    def _add_time_sheet(self, workbook: Workbook, project_id: str) -> None:
        sheet = self._new_sheet(workbook, "月度时间分析", ["月份", "交易笔数", "收入", "支出", "收支差额", "最大单笔", "首次交易", "最后交易"])
        for item in statistics_service.time_statistics(project_id, "month")["items"]:
            sheet.append([item.get(key) for key in ("value", "transaction_count", "income_amount", "expense_amount", "net_amount", "max_amount", "first_date", "last_date")])
        self._finish_sheet(sheet)


report_service = ReportService()
