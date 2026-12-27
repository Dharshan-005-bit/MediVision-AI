"""Dataset indexing, splitting and augmentation."""

from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageOps

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}


class DatasetError(ValueError):
    """Raised when a dataset folder cannot be used for training."""


def list_image_files(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(
        p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def resolve_dataset_root(root: Path) -> Path:
    """Descend through single top-level wrappers (common in uploaded zips)."""
    current = Path(root)
    for _ in range(3):
        entries = [p for p in current.iterdir() if not p.name.startswith(".")]
        dirs = [p for p in entries if p.is_dir()]
        files = [p for p in entries if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS]
        if files or len(dirs) != 1:
            return current
        if list_image_files(dirs[0]):
            return dirs[0]
        current = dirs[0]
    return current


def build_index(root: Path) -> tuple[list[str], list[tuple[str, int]]]:
    """Return ``(class_names, [(path, label_index), ...])``.

    Class folders are the immediate subdirectories of ``root``. Images directly
    inside ``root`` are ignored (they cannot be labelled).
    """
    root = Path(root)
    if not root.exists():
        raise DatasetError(f"Dataset folder does not exist: {root}")

    class_dirs = sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith("."))
    class_names: list[str] = []
    samples: list[tuple[str, int]] = []
    for class_dir in class_dirs:
        files = list_image_files(class_dir)
        if not files:
            continue
        class_names.append(class_dir.name)
        index = len(class_names) - 1
        samples.extend((str(f), index) for f in files)

    if not class_names:
        raise DatasetError(
            "No class folders with images were found. Expected a structure such as "
            "dataset/normal/*.png and dataset/pneumonia/*.png."
        )
    if len(class_names) < 2:
        raise DatasetError("At least two class folders are required for classification.")
    return class_names, samples


def split_samples(
    samples: list[tuple[str, int]], train_split: float = 0.8, seed: int = 42
) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
    """Stratified split per class so both splits contain every class."""
    rng = random.Random(seed)
    by_class: dict[int, list[tuple[str, int]]] = {}
    for path, label in samples:
        by_class.setdefault(label, []).append((path, label))

    train, val = [], []
    for label, items in by_class.items():
        rng.shuffle(items)
        cut = int(len(items) * float(train_split))
        cut = min(max(cut, 1), max(1, len(items) - 1)) if len(items) > 1 else 1
        train.extend(items[:cut])
        val.extend(items[cut:] or items[-1:])
    rng.shuffle(train)
    rng.shuffle(val)
    return train, val


def augment_array(array: np.ndarray, rng: random.Random) -> np.ndarray:
    """Light, label-preserving augmentation for medical images."""
    image = Image.fromarray(np.uint8(np.clip(array, 0, 1) * 255))
    if rng.random() < 0.5:
        image = ImageOps.mirror(image)
    if rng.random() < 0.35:
        image = ImageEnhance.Brightness(image).enhance(rng.uniform(0.85, 1.15))
    if rng.random() < 0.25:
        image = ImageEnhance.Contrast(image).enhance(rng.uniform(0.9, 1.12))
    if rng.random() < 0.5:
        angle = rng.uniform(-12, 12)
        image = image.rotate(angle, resample=Image.BILINEAR, fillcolor=(0, 0, 0))

    if rng.random() < 0.3:
        width, height = image.size
        zoom = rng.uniform(0.86, 0.97)
        box_w, box_h = int(width * zoom), int(height * zoom)
        left = rng.randint(0, width - box_w)
        top = rng.randint(0, height - box_h)
        image = image.crop((left, top, left + box_w, top + box_h)).resize((width, height), Image.BILINEAR)

    return np.asarray(image, dtype=np.float32) / 255.0
