"""Modality registry and preprocessing pipelines.

Each imaging modality has its own preprocessing pipeline because the source
characteristics differ: CT, X-ray and MRI are single-channel studies that benefit
from contrast normalisation (CLAHE), whereas dermatology photographs are colour
images where colour information matters and contrast enhancement can distort
pigment patterns.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageOps

try:  # OpenCV is used for CLAHE and colormaps when available
    import cv2
except Exception:  # pragma: no cover - Pillow fallback still works
    cv2 = None


MODALITIES: dict[str, dict] = {
    "ct": {
        "key": "ct",
        "label": "CT Scan",
        "short": "CT",
        "color": "#1E7F8C",
        "default_input_size": 128,
        "description": "Computed tomography slice (axial, coronal or sagittal).",
        "normal_labels": ["normal"],
        "demo_labels": ["normal", "hemorrhage", "tumor"],
        "preprocessing": "Grayscale conversion, CLAHE contrast normalisation, resize, rescale.",
    },
    "xray": {
        "key": "xray",
        "label": "Chest X-ray",
        "short": "X-ray",
        "color": "#63C9D6",
        "default_input_size": 128,
        "description": "Chest radiograph, PA or AP projection.",
        "normal_labels": ["normal"],
        "demo_labels": ["normal", "pneumonia", "tuberculosis", "covid19"],
        "preprocessing": "Grayscale conversion, CLAHE contrast normalisation, resize, rescale.",
    },
    "mri": {
        "key": "mri",
        "label": "Brain MRI",
        "short": "MRI",
        "color": "#4A9CC4",
        "default_input_size": 128,
        "description": "Brain magnetic resonance slice (T1/T2/FLAIR).",
        "normal_labels": ["normal"],
        "demo_labels": ["normal", "glioma", "meningioma", "pituitary"],
        "preprocessing": "Grayscale conversion, CLAHE contrast normalisation, resize, rescale.",
    },
    "skin": {
        "key": "skin",
        "label": "Skin Image",
        "short": "Skin",
        "color": "#7FB7A8",
        "default_input_size": 128,
        "description": "Dermoscopic or clinical photograph of a skin lesion.",
        "normal_labels": ["normal"],
        "demo_labels": ["normal", "benign_lesion", "malignant_lesion"],
        "preprocessing": "RGB conversion, gentle colour preservation, resize, rescale.",
    },
}


def modality_label(key: str) -> str:
    return MODALITIES.get((key or "").lower(), {}).get("label", key or "Unknown")


def modality_choices() -> list[dict]:
    return [MODALITIES[k] for k in ("ct", "xray", "mri", "skin")]


def is_valid_modality(key: str) -> bool:
    return (key or "").lower() in MODALITIES


def _clahe(gray: np.ndarray, clip: float = 2.0) -> np.ndarray:
    if cv2 is not None:
        clahe = cv2.createCLAHE(clipLimit=clip, tileGridSize=(8, 8))
        return clahe.apply(gray)
    # Pillow fallback: autocontrast is a reasonable equivalent
    return np.array(ImageOps.autocontrast(Image.fromarray(gray)))


def load_image(path: str | Path) -> Image.Image:
    """Load an image safely, honouring EXIF orientation."""
    image = Image.open(path)
    image.load()
    image = ImageOps.exif_transpose(image)
    return image


def to_display_rgb(image: Image.Image, size: int = 420) -> np.ndarray:
    """Return a uint8 RGB array for display / heatmap overlays."""
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    image = image.convert("RGB")
    image = ImageOps.fit(image, (size, size), method=Image.LANCZOS)
    return np.array(image, dtype=np.uint8)


def preprocess_image(image: Image.Image, modality: str, input_size: int = 128):
    """Apply the modality pipeline.

    Returns ``(model_array, display_rgb)`` where ``model_array`` is a float32
    array of shape ``(input_size, input_size, 3)`` scaled to ``[0, 1]`` and
    ``display_rgb`` is a uint8 RGB image used for overlays.
    """
    modality = (modality or "").lower()
    display = to_display_rgb(image, size=420)

    if modality == "skin":
        rgb = image.convert("RGB")
        rgb = ImageEnhance.Color(rgb).enhance(1.05)
    else:
        gray = np.array(image.convert("L"), dtype=np.uint8)
        # CT/MRI/X-ray: CLAHE improves local contrast for both training & inference
        enhanced = _clahe(gray, clip=2.0 if modality != "xray" else 2.5)
        rgb = Image.fromarray(enhanced).convert("RGB")

    resized = ImageOps.fit(rgb, (input_size, input_size), method=Image.LANCZOS)
    array = np.asarray(resized, dtype=np.float32) / 255.0
    return array, display


def preprocess_file(path: str | Path, modality: str, input_size: int = 128):
    return preprocess_image(load_image(path), modality, input_size)
