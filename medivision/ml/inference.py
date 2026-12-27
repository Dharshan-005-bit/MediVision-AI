"""Inference service: load the active model and analyse an uploaded image."""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path

import numpy as np
from PIL import Image

from flask import current_app

from .. import db
from ..utils import loads_json, relative_path, resolve_path
from .gradcam import blend_overlay, compute_gradcam
from .modalities import load_image, preprocess_image
from .models import DEFAULT_ARCHITECTURE


class InferenceError(RuntimeError):
    """Raised when a prediction cannot be produced."""


_CACHE: dict[int, tuple[float, object]] = {}
_CACHE_LOCK = threading.Lock()


def get_active_model(modality: str) -> dict | None:
    return db.query_one(
        "SELECT * FROM ai_models WHERE modality = %s AND is_active = 1 "
        "ORDER BY updated_at DESC, id DESC LIMIT 1",
        ((modality or "").lower(),),
    )


def _load_keras_model(model_row: dict):
    import tensorflow as tf  # imported lazily: the web process starts fast

    path = resolve_path(model_row.get("model_path"))
    if not path or not Path(path).exists():
        raise InferenceError(
            "The model weights are missing on the server. An administrator must "
            "re-upload or retrain this model."
        )
    key = int(model_row["id"])
    mtime = Path(path).stat().st_mtime
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
    try:
        model = tf.keras.models.load_model(str(path), compile=False)
    except Exception as exc:
        raise InferenceError(f"Model could not be loaded: {exc}") from exc
    with _CACHE_LOCK:
        _CACHE[key] = (mtime, model)
    return model


def clear_model_cache(model_id: int | None = None) -> None:
    with _CACHE_LOCK:
        if model_id is None:
            _CACHE.clear()
        else:
            _CACHE.pop(int(model_id), None)


def _model_input_size(model, fallback: int) -> int:
    try:
        shape = model.input_shape
        if isinstance(shape, list):
            shape = shape[0]
        if len(shape) == 4 and shape[1]:
            return int(shape[1])
    except Exception:
        pass
    return int(fallback or 128)


def _softmax_like(scores: np.ndarray, num_labels: int) -> np.ndarray:
    scores = np.asarray(scores, dtype=np.float64).reshape(-1)
    if scores.size == 1 and num_labels == 2:
        p = float(scores[0])
        return np.array([1.0 - p, p])
    if scores.size != num_labels:
        raise InferenceError(
            f"Model returned {scores.size} scores but {num_labels} labels are configured."
        )
    total = scores.sum()
    if total > 0 and (total < 0.99 or total > 1.01):
        scores = scores / total
    return scores


def _save_visuals(display_rgb: np.ndarray, heatmap_rgb: np.ndarray, stem: str) -> tuple[str, str]:
    cfg = current_app.config
    root = Path(cfg["GENERATED_DIR"])
    root.mkdir(parents=True, exist_ok=True)
    heatmap_path = root / f"{stem}_heatmap.png"
    overlay_path = root / f"{stem}_overlay.png"
    Image.fromarray(heatmap_rgb).save(heatmap_path, format="PNG")
    Image.fromarray(blend_overlay(display_rgb, heatmap_rgb)).save(overlay_path, format="PNG")
    return relative_path(heatmap_path), relative_path(overlay_path)


def predict(model_row: dict, image_path: str | Path) -> dict:
    """Run the full analysis pipeline for one image.

    Returns a dict with ``label``, ``index``, ``confidence``, ``scores``,
    ``is_abnormal``, ``latency_ms``, ``gradcam`` paths and ``layer`` name.
    Raises :class:`InferenceError` on failure.
    """
    labels = loads_json(model_row.get("labels_json"), []) or []
    if not labels:
        raise InferenceError("The active model has no class labels configured.")

    model = _load_keras_model(model_row)
    input_size = _model_input_size(model, model_row.get("input_size"))

    try:
        image = load_image(image_path)
        model_input, display_rgb = preprocess_image(image, model_row["modality"], input_size)
    except Exception as exc:
        raise InferenceError(f"Image preprocessing failed: {exc}") from exc

    started = time.perf_counter()
    try:
        raw = model.predict(model_input[np.newaxis, ...], verbose=0)
    except Exception as exc:
        raise InferenceError(f"Model inference failed: {exc}") from exc

    scores = _softmax_like(np.asarray(raw)[0], len(labels))
    index = int(np.argmax(scores))
    confidence = float(scores[index])
    label = str(labels[index])

    normal_labels = [str(x).strip().lower() for x in (loads_json(model_row.get("normal_labels_json"), []) or [])]
    is_abnormal = None if not normal_labels else (label.strip().lower() not in normal_labels)

    heatmap_path = overlay_path = None
    layer_name = None
    gradcam_error = None
    try:
        heatmap_rgb, layer_name = compute_gradcam(model, model_input, index, output_size=display_rgb.shape[0])
        if heatmap_rgb is not None:
            heatmap_path, overlay_path = _save_visuals(display_rgb, heatmap_rgb, uuid.uuid4().hex)
        else:
            gradcam_error = layer_name
            layer_name = None
    except Exception as exc:  # Grad-CAM must never block a prediction
        gradcam_error = str(exc)

    latency_ms = int(round((time.perf_counter() - started) * 1000))

    return {
        "label": label,
        "index": index,
        "confidence": round(confidence, 6),
        "scores": [round(float(s), 6) for s in scores],
        "labels": [str(l) for l in labels],
        "is_abnormal": is_abnormal,
        "latency_ms": latency_ms,
        "gradcam_heatmap_path": heatmap_path,
        "gradcam_overlay_path": overlay_path,
        "gradcam_layer": layer_name,
        "gradcam_error": gradcam_error,
        "input_size": input_size,
        "architecture": model_row.get("architecture") or DEFAULT_ARCHITECTURE,
    }


def analyze_and_store(image_row: dict, user_id: int) -> int:
    """Analyse an image and persist a prediction row. Returns the prediction id."""
    modality = image_row["modality"]
    model_row = get_active_model(modality)
    started = time.perf_counter()

    if not model_row:
        db.insert(
            "predictions",
            {
                "image_id": image_row["id"],
                "user_id": user_id,
                "modality": modality,
                "status": "failed",
                "error_message": f"No active {modality.upper()} model is available. "
                "An administrator must activate a trained model.",
            },
        )
        raise InferenceError(
            f"No active model is configured for {modality.upper()}. "
            "Ask an administrator to activate a trained model."
        )

    try:
        result = predict(model_row, resolve_path(image_row["file_path"]))
    except InferenceError as exc:
        db.insert(
            "predictions",
            {
                "image_id": image_row["id"],
                "user_id": user_id,
                "model_id": model_row["id"],
                "modality": modality,
                "status": "failed",
                "latency_ms": int(round((time.perf_counter() - started) * 1000)),
                "error_message": str(exc)[:500],
            },
        )
        raise

    from ..utils import dumps_json

    prediction_id = db.insert(
        "predictions",
        {
            "image_id": image_row["id"],
            "user_id": user_id,
            "model_id": model_row["id"],
            "modality": modality,
            "predicted_label": result["label"],
            "predicted_index": result["index"],
            "confidence": result["confidence"],
            "is_abnormal": None if result["is_abnormal"] is None else int(result["is_abnormal"]),
            "status": "completed",
            "latency_ms": result["latency_ms"],
            "class_scores_json": dumps_json(
                {
                    "labels": result["labels"],
                    "scores": result["scores"],
                    "gradcam_layer": result["gradcam_layer"],
                }
            ),
            "gradcam_heatmap_path": result["gradcam_heatmap_path"],
            "gradcam_overlay_path": result["gradcam_overlay_path"],
        },
    )
    return prediction_id
