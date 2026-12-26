"""Rule-based medical *information* assistant.

The assistant explains how MediVision AI works, what the imaging modalities are
and what a prediction does and does not mean. It deliberately does **not**
diagnose, prescribe or interpret an individual patient's scan, and every
clinical question is redirected to a qualified professional. It runs entirely
on local rules, so no medical data leaves the server.
"""

from __future__ import annotations

import re

EMERGENCY_PATTERN = re.compile(
    r"\b(emergency|urgent|severe pain|bleeding|unconscious|stroke|heart attack|"
    r"can't breathe|cannot breathe|suicid|overdose|chest pain)\b",
    re.IGNORECASE,
)

CLINICAL_PATTERN = re.compile(
    r"\b(do i have|is my|diagnose|diagnosis for me|treat|cure|prescribe|medicine|"
    r"dose|dosage|should i worry|is it cancer|malignant or benign)\b",
    re.IGNORECASE,
)

SAFETY_LINE = (
    "This is general information about the tool, not medical advice. "
    "Only a qualified clinician can interpret a scan for you."
)

INTENTS: list[dict] = [
    {
        "id": "emergency",
        "keywords": ["emergency", "chest pain", "can't breathe", "stroke", "unconscious"],
        "answer": (
            "If this is a medical emergency, contact your local emergency number or go to the "
            "nearest emergency department now. MediVision AI cannot assess an emergency and is "
            "not monitored by clinicians."
        ),
    },
    {
        "id": "clinical",
        "keywords": ["do i have", "is my scan", "diagnose", "should i worry", "is it cancer", "treatment"],
        "answer": (
            "I can't interpret your scan or tell you whether you have a condition. MediVision AI "
            "produces a statistical prediction that a clinician must review alongside your history, "
            "examination and other tests. Please share the report with your doctor or radiologist, "
            "who can confirm or exclude any finding."
        ),
    },
    {
        "id": "how_upload",
        "keywords": ["upload", "how do i analyse", "how to analyse", "how does it work", "analyse image", "start"],
        "answer": (
            "Open **New Analysis**, choose the correct imaging modality (CT, chest X-ray, brain MRI "
            "or skin), then drag an image into the upload area or browse for it. Preview it, confirm "
            "the modality, and select *Run AI analysis*. You will see the predicted class, per-class "
            "confidence scores, inference latency and a Grad-CAM heatmap, and the result is saved in "
            "your history."
        ),
    },
    {
        "id": "modalities",
        "keywords": ["modality", "modalities", "what images", "ct", "x-ray", "xray", "mri", "skin"],
        "answer": (
            "MediVision AI supports four modalities, each with its own preprocessing pipeline and "
            "model: **CT scans**, **chest X-rays**, **brain MRI** and **skin images**. The modality "
            "must match the model — a chest X-ray analysed with the brain-MRI model would produce "
            "meaningless output, which is why the upload form asks you to select it explicitly."
        ),
    },
    {
        "id": "gradcam",
        "keywords": ["grad-cam", "gradcam", "heatmap", "explain", "attention", "highlight"],
        "answer": (
            "Grad-CAM highlights the image regions that most influenced the model's score. Warmer "
            "colours mean a larger influence. It is a coarse explanation of model attention — not a "
            "confirmed lesion, not a segmentation, and not proof that the highlighted tissue is "
            "diseased. Only a clinician can interpret imaging findings."
        ),
    },
    {
        "id": "abnormal",
        "keywords": ["abnormal", "normal result", "what does normal mean", "classification"],
        "answer": (
            "Each model predicts one class from its training labels. When a model includes a normal "
            "class, the result is additionally summarised as *normal* or *abnormal* by checking "
            "whether the predicted class belongs to the model's normal class list. For models trained "
            "only on disease classes, this summary can be unavailable — the per-class scores still "
            "show what the model prefers."
        ),
    },
    {
        "id": "confidence",
        "keywords": ["confidence", "score", "probability", "accuracy", "reliable", "trust"],
        "answer": (
            "Confidence is the model's softmax score for the winning class, not a probability that "
            "the diagnosis is correct. A high score can still be wrong, especially on images unlike "
            "the training data. Accuracy, precision, recall and F1 for each model are shown under AI "
            "Models in the admin area, measured on a held-out validation split only."
        ),
    },
    {
        "id": "report",
        "keywords": ["report", "pdf", "download"],
        "answer": (
            "Every completed analysis has a downloadable PDF report containing the image metadata, "
            "modality, predicted class, per-class scores, inference latency, model name and version, "
            "the Grad-CAM overlay when available, and the medical safety disclaimer. Use *Download "
            "PDF report* on the result page."
        ),
    },
    {
        "id": "privacy",
        "keywords": ["privacy", "secure", "stored", "storage", "who can see", "data", "delete"],
        "answer": (
            "Images are stored outside the public web root under randomised filenames, re-encoded so "
            "that EXIF metadata such as GPS is removed, and only served to the owner or an "
            "administrator through authenticated routes. You can delete an analysis from your "
            "history at any time, which removes its files, prediction and reports."
        ),
    },
    {
        "id": "history",
        "keywords": ["history", "past", "previous results", "records"],
        "answer": (
            "**History** lists every analysis you have run with its status, modality, predicted "
            "class, confidence and date. Filter by modality or status, open any result to see the "
            "heatmap, or download its PDF report."
        ),
    },
    {
        "id": "account",
        "keywords": ["profile", "password", "account", "email change", "login"],
        "answer": (
            "You can update your name, phone number, date of birth and gender, and change your "
            "password, from **Profile**. Email addresses are fixed to your account for security; ask "
            "an administrator if it must be changed."
        ),
    },
    {
        "id": "training",
        "keywords": ["train", "training", "dataset", "retrain", "model management"],
        "answer": (
            "Administrators manage training separately from inference: upload a dataset of class "
            "folders, create a training run with an architecture and hyper-parameters, then review "
            "validation metrics and the confusion matrix. Trained models are registered inactive and "
            "only go live when activated for their modality."
        ),
    },
    {
        "id": "disclaimer",
        "keywords": ["safe", "disclaimer", "medical advice", "doctor", "clinician"],
        "answer": (
            "MediVision AI is an AI decision-support and research tool. It has not been validated as "
            "a medical device, does not provide a diagnosis, and must not be used to make treatment "
            "decisions. Always consult a qualified clinician about medical images and symptoms."
        ),
    },
    {
        "id": "greeting",
        "keywords": ["hello", "hi", "hey", "good morning", "good evening"],
        "answer": (
            "Hello — I'm the MediVision assistant. I can explain the supported imaging modalities, "
            "how analysis and Grad-CAM work, what confidence scores mean, or how to download a PDF "
            "report. What would you like to know?"
        ),
    },
    {
        "id": "thanks",
        "keywords": ["thank", "thanks", "helpful"],
        "answer": "You're welcome. Remember that any analysis must be reviewed by a qualified clinician.",
    },
]

SUGGESTIONS = [
    "How does the analysis work?",
    "What is Grad-CAM?",
    "Which modalities are supported?",
    "How is my data stored?",
]


def _match(message: str):
    text = (message or "").lower()
    best = None
    best_score = 0
    for intent in INTENTS:
        score = sum(1 for kw in intent["keywords"] if kw in text)
        if score > best_score:
            best, best_score = intent, score
    return best


def reply(message: str) -> dict:
    """Return the assistant answer plus follow-up suggestions."""
    text = (message or "").strip()
    if not text:
        return {
            "answer": "Ask me anything about how MediVision AI analyses images, or about the supported modalities.",
            "suggestions": SUGGESTIONS[:3],
            "intent": "empty",
        }

    if EMERGENCY_PATTERN.search(text):
        intent = INTENTS[0]
        return {"answer": intent["answer"], "suggestions": SUGGESTIONS[:2], "intent": intent["id"]}

    if CLINICAL_PATTERN.search(text):
        intent = INTENTS[1]
        return {"answer": intent["answer"], "suggestions": SUGGESTIONS[:3], "intent": intent["id"]}

    intent = _match(text)
    if intent is None:
        return {
            "answer": (
                "I don't have a specific answer for that. I can help with uploading and analysing "
                "images, supported modalities, Grad-CAM explanations, confidence scores, PDF reports, "
                "privacy, or admin model training. " + SAFETY_LINE
            ),
            "suggestions": SUGGESTIONS,
            "intent": "fallback",
        }

    answer = intent["answer"]
    if intent["id"] in {"confidence", "abnormal", "training"}:
        answer = f"{answer}\n\n{SAFETY_LINE}"
    return {"answer": answer, "suggestions": [s for s in SUGGESTIONS if s.lower() not in text.lower()][:3], "intent": intent["id"]}
