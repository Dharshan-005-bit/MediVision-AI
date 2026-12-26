"""PDF report generation.

Reports are produced on demand with ReportLab, stored outside the web root, and
served only through an authenticated route. Each report embeds the original
image, the Grad-CAM heatmap and overlay (when available), the class score table,
inference latency, model version and the medical safety disclaimer.
"""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from flask import current_app
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from . import db
from .ml.modalities import MODALITIES, modality_label
from .utils import format_datetime, loads_json, relative_path, resolve_path

PRIMARY = colors.HexColor("#1E7F8C")
HIGHLIGHT = colors.HexColor("#63C9D6")
SECONDARY_BG = colors.HexColor("#BFEAF2")
BACKGROUND = colors.HexColor("#EAF7FB")
DARK_TEXT = colors.HexColor("#20343A")
MUTED = colors.HexColor("#5A7079")
DANGER = colors.HexColor("#B4453F")
SUCCESS = colors.HexColor("#2F7D64")


class ReportError(RuntimeError):
    pass


def load_report_context(prediction_id: int) -> dict:
    prediction = db.query_one(
        "SELECT p.*, m.name AS model_name, m.version AS model_version, "
        "m.architecture, m.is_demo, i.original_filename, i.width, i.height, "
        "i.file_size, i.mime_type, i.uploaded_at AS image_uploaded_at, "
        "i.file_path AS image_file_path, u.full_name, u.email, u.id AS patient_id "
        "FROM predictions p "
        "JOIN medical_images i ON i.id = p.image_id "
        "JOIN users u ON u.id = p.user_id "
        "LEFT JOIN ai_models m ON m.id = p.model_id "
        "WHERE p.id = %s",
        (prediction_id,),
    )
    if not prediction:
        raise ReportError("Prediction not found.")
    return prediction


def _image_flowable(path: str | None, max_width: float, max_height: float):
    resolved = resolve_path(path)
    if not resolved or not Path(resolved).exists():
        return None
    try:
        with PILImage.open(resolved) as probe:
            width, height = probe.size
    except OSError:
        return None
    scale = min(max_width / width, max_height / height)
    return Image(str(resolved), width=width * scale, height=height * scale)


def _styles():
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="MvTitle", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=20, leading=24, textColor=colors.white, alignment=TA_LEFT,
    ))
    styles.add(ParagraphStyle(
        name="MvSubtitle", parent=styles["Normal"], fontSize=9.5, leading=13,
        textColor=colors.HexColor("#D8F2F6"),
    ))
    styles.add(ParagraphStyle(
        name="MvH2", parent=styles["Heading2"], fontSize=12.5, leading=16,
        textColor=PRIMARY, spaceBefore=10, spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name="MvBody", parent=styles["Normal"], fontSize=9.5, leading=13.5,
        textColor=DARK_TEXT,
    ))
    styles.add(ParagraphStyle(
        name="MvSmall", parent=styles["Normal"], fontSize=8, leading=11, textColor=MUTED,
    ))
    styles.add(ParagraphStyle(
        name="MvCaption", parent=styles["Normal"], fontSize=8, leading=11,
        textColor=MUTED, alignment=TA_CENTER,
    ))
    return styles


def _kv_table(rows, styles, label_width=42 * mm, total_width=170 * mm):
    data = [
        [
            Paragraph(f"<b>{xml_escape(str(label))}</b>", styles["MvBody"]),
            Paragraph(xml_escape(str(value)), styles["MvBody"]),
        ]
        for label, value in rows
    ]
    table = Table(data, colWidths=[label_width, total_width - label_width])
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("TEXTCOLOR", (0, 0), (0, -1), MUTED),
    ]))
    return table


def build_report_pdf(prediction: dict) -> bytes:
    styles = _styles()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title=f"MediVision AI Report #{prediction['id']}",
        author="MediVision AI",
        subject="AI-assisted medical image analysis report",
    )

    story = []

    header = Table(
        [[
            Paragraph("MediVision AI", styles["MvTitle"]),
            Paragraph(
                f"Analysis report #{prediction['id']:05d}<br/>"
                f"Generated {datetime.now().strftime('%d %b %Y, %H:%M')}",
                ParagraphStyle("right", parent=styles["MvSubtitle"], alignment=2),
            ),
        ]],
        colWidths=[95 * mm, 75 * mm],
    )
    header.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PRIMARY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
    ]))
    story.append(header)
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        "Intelligent Medical Image Diagnosis Assistant — decision-support report",
        ParagraphStyle("sub", parent=styles["MvSmall"], textColor=PRIMARY),
    ))

    # --- Safety notice -----------------------------------------------------
    notice = Paragraph(
        "<b>Medical safety notice.</b> This report is generated by an artificial-intelligence "
        "research and decision-support tool. It is <b>not a medical diagnosis</b>, has not been "
        "validated as a medical device, and must not be used to make treatment decisions. "
        "Every result must be reviewed by a qualified clinician alongside the patient's history, "
        "examination and other investigations.",
        styles["MvBody"],
    )
    notice_box = Table([[notice]], colWidths=[170 * mm])
    notice_box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FDF3E7")),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#D8A657")),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(Spacer(1, 10))
    story.append(notice_box)
    story.append(Spacer(1, 10))

    # --- Patient / reference ----------------------------------------------
    story.append(Paragraph("Patient reference", styles["MvH2"]))
    story.append(_kv_table([
        ("Name", prediction.get("full_name") or "—"),
        ("Patient reference", f"USR-{int(prediction['patient_id']):05d}"),
        ("Email", prediction.get("email") or "—"),
        ("Analysis date", format_datetime(prediction.get("created_at"))),
    ], styles))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", color=SECONDARY_BG, thickness=1))
    story.append(Spacer(1, 6))

    # --- Image information ------------------------------------------------
    story.append(Paragraph("Image information", styles["MvH2"]))
    story.append(_kv_table([
        ("File name", prediction.get("original_filename") or "—"),
        ("Image reference", f"IMG-{int(prediction['image_id']):05d}"),
        ("Modality", modality_label(prediction.get("modality"))),
        ("Dimensions", f"{prediction.get('width') or '?'} × {prediction.get('height') or '?'} px"),
        ("File size", f"{(prediction.get('file_size') or 0) / 1024:.0f} KB"),
        ("Uploaded", format_datetime(prediction.get("image_uploaded_at"))),
    ], styles))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", color=SECONDARY_BG, thickness=1))
    story.append(Spacer(1, 6))

    # --- Result -----------------------------------------------------------
    story.append(Paragraph("AI analysis result", styles["MvH2"]))
    failed = prediction.get("status") != "completed"
    if failed:
        story.append(Paragraph(
            "<b>Analysis failed.</b> "
            + xml_escape(prediction.get("error_message") or "No prediction was produced."),
            ParagraphStyle("fail", parent=styles["MvBody"], textColor=DANGER),
        ))
    else:
        is_abnormal = prediction.get("is_abnormal")
        classification = (
            "Abnormal" if is_abnormal == 1 else "Normal" if is_abnormal == 0 else "Not summarised"
        )
        summary = Table(
            [[
                Paragraph("<b>Predicted class</b>", styles["MvSmall"]),
                Paragraph("<b>Classification</b>", styles["MvSmall"]),
                Paragraph("<b>Confidence</b>", styles["MvSmall"]),
                Paragraph("<b>Inference latency</b>", styles["MvSmall"]),
            ], [
                Paragraph(
                    f"<b>{xml_escape(str(prediction.get('predicted_label') or '—'))}</b>",
                    styles["MvBody"],
                ),
                Paragraph(classification, styles["MvBody"]),
                Paragraph(f"{(float(prediction.get('confidence') or 0)) * 100:.1f}%", styles["MvBody"]),
                Paragraph(f"{prediction.get('latency_ms') or 0} ms", styles["MvBody"]),
            ]],
            colWidths=[52 * mm, 42 * mm, 34 * mm, 42 * mm],
        )
        summary.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), BACKGROUND),
            ("BOX", (0, 0), (-1, -1), 0.6, SECONDARY_BG),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, SECONDARY_BG),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(summary)
        story.append(Spacer(1, 5))
        story.append(Paragraph(
            "Class scores are softmax outputs from this single model version and do not represent "
            "calibrated diagnostic probabilities.",
            styles["MvSmall"],
        ))

    # --- Model ------------------------------------------------------------
    story.append(Paragraph("Model information", styles["MvH2"]))
    model_name = prediction.get("model_name") or "Unavailable"
    story.append(_kv_table([
        ("Model", model_name),
        ("Version", prediction.get("model_version") or "—"),
        ("Architecture", prediction.get("architecture") or "—"),
        ("Model type", "Demonstration model (not clinically validated)"
         if prediction.get("is_demo") else "Trained model"),
    ], styles))

    # --- Visuals ----------------------------------------------------------
    visuals = []
    original = _image_flowable(prediction.get("image_file_path"), 50 * mm, 50 * mm)
    heatmap = _image_flowable(prediction.get("gradcam_heatmap_path"), 50 * mm, 50 * mm)
    overlay = _image_flowable(prediction.get("gradcam_overlay_path"), 50 * mm, 50 * mm)
    for flowable, caption in (
        (original, "Original image"),
        (heatmap, "Grad-CAM heatmap"),
        (overlay, "Heatmap overlay"),
    ):
        if flowable:
            visuals.append([flowable, Paragraph(caption, styles["MvCaption"])])

    if visuals:
        story.append(Paragraph("Visual explainability", styles["MvH2"]))
        row = [[v[0] for v in visuals], [v[1] for v in visuals]]
        widths = [170 * mm / len(visuals)] * len(visuals)
        table = Table(row, colWidths=widths)
        table.setStyle(TableStyle([
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        story.append(table)
        story.append(Paragraph(
            "Grad-CAM highlights regions that influenced this model's score. Highlighted areas are "
            "model attention, <b>not</b> confirmed disease locations.",
            styles["MvSmall"],
        ))

    # --- Class scores -----------------------------------------------------
    scores_payload = loads_json(prediction.get("class_scores_json"), {}) or {}
    labels = scores_payload.get("labels") or []
    scores = scores_payload.get("scores") or []
    if labels and scores and len(labels) == len(scores):
        story.append(Paragraph("Individual class scores", styles["MvH2"]))
        rows = [["Class", "Score"]]
        for label, score in sorted(zip(labels, scores), key=lambda pair: pair[1], reverse=True):
            rows.append([xml_escape(str(label)), f"{float(score) * 100:.2f}%"])
        table = Table(rows, colWidths=[80 * mm, 40 * mm], hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), PRIMARY),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BACKGROUND]),
            ("GRID", (0, 0), (-1, -1), 0.4, SECONDARY_BG),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(table)

    story.append(Spacer(1, 12))
    story.append(HRFlowable(width="100%", color=SECONDARY_BG, thickness=1))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "MediVision AI is intended for research, education and decision support. It does not "
        "provide a diagnosis and is not a substitute for professional medical evaluation. "
        "If this analysis relates to a real patient, discuss it with a qualified clinician and "
        "correlate it with the full clinical picture.",
        styles["MvSmall"],
    ))
    story.append(Paragraph(
        f"Report generated by MediVision AI on {datetime.now().strftime('%d %b %Y at %H:%M')} · "
        f"Prediction #{prediction['id']} · {modality_label(prediction.get('modality'))}",
        styles["MvSmall"],
    ))

    doc.build(story)
    return buffer.getvalue()


def generate_and_store_report(prediction_id: int, user_id: int) -> tuple[Path, int]:
    """Create (or reuse) the PDF for a prediction. Returns ``(path, report_id)``."""
    existing = db.query_one(
        "SELECT * FROM reports WHERE prediction_id = %s ORDER BY id DESC LIMIT 1",
        (prediction_id,),
    )
    if existing:
        path = resolve_path(existing["file_path"])
        if path and path.exists():
            return path, int(existing["id"])

    prediction = load_report_context(prediction_id)
    if int(prediction["user_id"]) != int(user_id):
        raise ReportError("You do not have access to this prediction.")

    pdf_bytes = build_report_pdf(prediction)

    folder = Path(current_app.config["REPORT_DIR"]) / str(prediction["user_id"])
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"medivision_report_{prediction_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.pdf"
    path = folder / filename
    path.write_bytes(pdf_bytes)

    report_id = db.insert(
        "reports",
        {
            "prediction_id": prediction_id,
            "user_id": prediction["user_id"],
            "file_path": relative_path(path),
            "file_size": len(pdf_bytes),
        },
    )
    return path, report_id
