"""Multi-format session report exporter: PDF, Word (.docx), Excel (.xlsx), CSV."""
import csv
import io

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor
from flask import Response, send_file
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

EXPORT_HEADERS = [
    "Analysis ID",
    "Analysis Date & Time",
    "Bug ID",
    "Bug Title",
    "Bug Description",
    "Predicted Severity",
]


def _safe_filename(analysis_uid, ext):
    return f"bug_severity_{analysis_uid}.{ext}"


def export_session_response(session_row, reports, fmt):
    """Build a Flask download response for a single analysis session."""
    fmt = fmt.lower()
    if fmt == "csv":
        return _export_csv(session_row, reports)
    if fmt == "xlsx":
        return _export_xlsx(session_row, reports)
    if fmt == "pdf":
        return _export_pdf(session_row, reports)
    if fmt == "docx":
        return _export_docx(session_row, reports)
    raise ValueError(f"Unsupported export format: {fmt}")


def _export_csv(session_row, reports):
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(EXPORT_HEADERS)
    dt_str = f"{session_row['created_at']} UTC"
    for r in reports:
        writer.writerow(
            [
                session_row["analysis_uid"],
                dt_str,
                r["id"],
                r["title"],
                r["description"],
                r["predicted_severity"],
            ]
        )
    filename = _safe_filename(session_row["analysis_uid"], "csv")
    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


def _export_xlsx(session_row, reports):
    wb = Workbook()
    ws = wb.active
    ws.title = "Analysis Report"

    header_fill = PatternFill(start_color="0B1437", end_color="0B1437", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    ws.append(EXPORT_HEADERS)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 24
    ws.freeze_panes = "A2"

    sev_styles = {
        "Critical": (
            PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
            Font(bold=True, color="B91C1C"),
        ),
        "Major": (
            PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid"),
            Font(bold=True, color="B45309"),
        ),
        "Minor": (
            PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),
            Font(bold=True, color="15803D"),
        ),
    }

    dt_str = f"{session_row['created_at']} UTC"
    for r in reports:
        ws.append(
            [
                session_row["analysis_uid"],
                dt_str,
                r["id"],
                r["title"],
                r["description"],
                r["predicted_severity"],
            ]
        )
        row_idx = ws.max_row
        for col_idx in range(1, 6):
            ws.cell(row=row_idx, column=col_idx).alignment = Alignment(
                wrap_text=(col_idx in (4, 5)), vertical="top"
            )
        sev_cell = ws.cell(row=row_idx, column=6)
        sev_cell.alignment = Alignment(horizontal="center", vertical="top")
        style = sev_styles.get(r["predicted_severity"])
        if style:
            sev_cell.fill, sev_cell.font = style

    widths = {1: 24, 2: 22, 3: 10, 4: 30, 5: 54, 6: 18}
    for col_idx, width in widths.items():
        ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = width

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return send_file(
        out,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=_safe_filename(session_row["analysis_uid"], "xlsx"),
    )


def _export_pdf(session_row, reports):
    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=letter,
        leftMargin=0.55 * inch,
        rightMargin=0.55 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=17,
        textColor=colors.HexColor("#0B1437"),
        spaceAfter=6,
    )
    sub_style = ParagraphStyle(
        "ReportSub",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=12,
    )
    cell_style = ParagraphStyle(
        "CellText",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#0F172A"),
    )
    hdr_style = ParagraphStyle(
        "HdrText",
        parent=styles["Normal"],
        fontSize=9,
        leading=11,
        textColor=colors.white,
        fontName="Helvetica-Bold",
    )

    story = [
        Paragraph("BugSeverity AI — Bug Severity Analysis Report", title_style),
        Paragraph(
            f"Analysis ID: <b>{session_row['analysis_uid']}</b> &nbsp;|&nbsp; "
            f"Date &amp; Time: <b>{session_row['created_at']} UTC</b> &nbsp;|&nbsp; "
            f"Method: <b>{session_row['submission_method']}</b>",
            sub_style,
        ),
    ]

    summary_data = [
        [
            Paragraph("Total Analysed", hdr_style),
            Paragraph("Critical Bugs", hdr_style),
            Paragraph("Major Bugs", hdr_style),
            Paragraph("Minor Bugs", hdr_style),
        ],
        [
            str(session_row["total_reports"]),
            str(session_row["critical_count"]),
            str(session_row["major_count"]),
            str(session_row["minor_count"]),
        ],
    ]
    summary_table = Table(summary_data, colWidths=[1.8 * inch] * 4)
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B1437")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 1), (-1, 1), 12),
                ("BACKGROUND", (1, 1), (1, 1), colors.HexColor("#FEE2E2")),
                ("TEXTCOLOR", (1, 1), (1, 1), colors.HexColor("#B91C1C")),
                ("BACKGROUND", (2, 1), (2, 1), colors.HexColor("#FEF3C7")),
                ("TEXTCOLOR", (2, 1), (2, 1), colors.HexColor("#B45309")),
                ("BACKGROUND", (3, 1), (3, 1), colors.HexColor("#DCFCE7")),
                ("TEXTCOLOR", (3, 1), (3, 1), colors.HexColor("#15803D")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.extend([summary_table, Spacer(1, 14)])

    table_data = [
        [
            Paragraph("Bug ID", hdr_style),
            Paragraph("Bug Title", hdr_style),
            Paragraph("Bug Description", hdr_style),
            Paragraph("Severity", hdr_style),
        ]
    ]
    for r in reports:
        table_data.append(
            [
                Paragraph(f"#{r['id']}", cell_style),
                Paragraph(_xml_escape(r["title"]), cell_style),
                Paragraph(_xml_escape(r["description"]), cell_style),
                Paragraph(f"<b>{_xml_escape(r['predicted_severity'])}</b>", cell_style),
            ]
        )

    rep_table = Table(
        table_data,
        colWidths=[0.7 * inch, 2.0 * inch, 3.6 * inch, 1.0 * inch],
        repeatRows=1,
        splitInRow=1,  # a very long description may continue on the next page instead of failing
    )
    rep_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4F46E5")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    sev_bg = {
        "Critical": colors.HexColor("#FEF2F2"),
        "Major": colors.HexColor("#FFFBEB"),
        "Minor": colors.HexColor("#F0FDF4"),
    }
    for idx, r in enumerate(reports, start=1):
        bg = sev_bg.get(r["predicted_severity"])
        if bg:
            rep_style.append(("BACKGROUND", (3, idx), (3, idx), bg))

    rep_table.setStyle(TableStyle(rep_style))
    story.append(rep_table)

    doc.build(story)
    out.seek(0)
    return send_file(
        out,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=_safe_filename(session_row["analysis_uid"], "pdf"),
    )


def _xml_escape(text):
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _set_cell_bg(cell, hex_color):
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _export_docx(session_row, reports):
    doc = Document()
    title = doc.add_heading("BugSeverity AI — Bug Severity Analysis Report", level=1)
    title.runs[0].font.color.rgb = RGBColor(0x0B, 0x14, 0x37)

    meta = doc.add_paragraph()
    meta.add_run("Analysis ID: ").bold = True
    meta.add_run(f"{session_row['analysis_uid']}   |   ")
    meta.add_run("Date & Time: ").bold = True
    meta.add_run(f"{session_row['created_at']} UTC   |   ")
    meta.add_run("Submission Method: ").bold = True
    meta.add_run(session_row["submission_method"])
    if session_row["source_filename"]:
        meta.add_run(f" ({session_row['source_filename']})")

    doc.add_heading("Severity Summary", level=2)
    sum_tbl = doc.add_table(rows=2, cols=4)
    sum_tbl.style = "Table Grid"
    headers = ["Total Analysed", "Critical", "Major", "Minor"]
    vals = [
        str(session_row["total_reports"]),
        str(session_row["critical_count"]),
        str(session_row["major_count"]),
        str(session_row["minor_count"]),
    ]
    for idx, text in enumerate(headers):
        c = sum_tbl.rows[0].cells[idx]
        c.text = text
        _set_cell_bg(c, "0B1437")
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.runs[0].bold = True
        p.runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    sum_colors = [None, "FEE2E2", "FEF3C7", "DCFCE7"]
    for idx, val in enumerate(vals):
        c = sum_tbl.rows[1].cells[idx]
        c.text = val
        if sum_colors[idx]:
            _set_cell_bg(c, sum_colors[idx])
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.runs[0].bold = True

    doc.add_paragraph()
    doc.add_heading("Analysed Bug Reports", level=2)

    tbl = doc.add_table(rows=1, cols=6)
    tbl.style = "Table Grid"
    for idx, text in enumerate(EXPORT_HEADERS):
        c = tbl.rows[0].cells[idx]
        c.text = text
        _set_cell_bg(c, "4F46E5")
        run = c.paragraphs[0].runs[0]
        run.bold = True
        run.font.size = Pt(9.5)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    dt_str = f"{session_row['created_at']} UTC"
    sev_bg = {"Critical": "FEE2E2", "Major": "FEF3C7", "Minor": "DCFCE7"}
    for r in reports:
        row_cells = tbl.add_row().cells
        values = [
            session_row["analysis_uid"],
            dt_str,
            f"#{r['id']}",
            r["title"],
            r["description"],
            r["predicted_severity"],
        ]
        for idx, val in enumerate(values):
            row_cells[idx].text = str(val)
            for run in row_cells[idx].paragraphs[0].runs:
                run.font.size = Pt(9)
        if r["predicted_severity"] in sev_bg:
            _set_cell_bg(row_cells[5], sev_bg[r["predicted_severity"]])
            row_cells[5].paragraphs[0].runs[0].bold = True

    widths = [Inches(1.2), Inches(1.1), Inches(0.6), Inches(1.4), Inches(2.1), Inches(0.9)]
    for row in tbl.rows:
        for idx, w in enumerate(widths):
            row.cells[idx].width = w

    out = io.BytesIO()
    doc.save(out)
    out.seek(0)
    return send_file(
        out,
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        as_attachment=True,
        download_name=_safe_filename(session_row["analysis_uid"], "docx"),
    )
