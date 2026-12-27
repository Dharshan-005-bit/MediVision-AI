"""Validated, privacy-preserving upload handling.

Uploaded images are:
1. checked by extension **and** by actually decoding them with Pillow,
2. re-encoded to PNG, which strips EXIF metadata (including GPS location),
3. stored outside the web root under a random name, one folder per user,
4. recorded with a SHA-256 digest for integrity checks.
"""

from __future__ import annotations

import hashlib
import io
import uuid
from pathlib import Path

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from .ml.modalities import is_valid_modality
from .utils import relative_path

Image.MAX_IMAGE_PIXELS = 60_000_000  # guard against decompression bombs


class UploadValidationError(ValueError):
    """Raised when an upload fails validation."""


def _human_mb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 * 1024):.1f} MB"


def validate_and_store(file: FileStorage, user_id: int, modality: str) -> dict:
    """Validate an uploaded medical image and persist it.

    Returns the dict of database columns for ``medical_images``.
    """
    cfg = current_app.config
    modality = (modality or "").lower()
    if not is_valid_modality(modality):
        raise UploadValidationError("Choose a valid imaging modality (CT, X-ray, MRI or skin).")

    if not file or not file.filename:
        raise UploadValidationError("Select an image file to analyse.")

    safe_name = secure_filename(file.filename)
    suffix = Path(safe_name).suffix.lower()
    if suffix not in cfg["ALLOWED_IMAGE_EXTENSIONS"]:
        allowed = ", ".join(sorted(cfg["ALLOWED_IMAGE_EXTENSIONS"]))
        raise UploadValidationError(f"Unsupported file type. Allowed extensions: {allowed}.")

    payload = file.read()
    max_bytes = int(cfg["IMAGE_MAX_BYTES"])
    if len(payload) == 0:
        raise UploadValidationError("The uploaded file is empty.")
    if len(payload) > max_bytes:
        raise UploadValidationError(
            f"Image is {_human_mb(len(payload))}; the maximum allowed size is "
            f"{cfg['MAX_UPLOAD_MB']} MB."
        )

    # Decode fully, not merely sniff the header.
    try:
        with Image.open(io.BytesIO(payload)) as probe:
            probe.verify()
        image = Image.open(io.BytesIO(payload))
        image.load()
        image = ImageOps.exif_transpose(image)
    except (UnidentifiedImageError, OSError, ValueError):
        raise UploadValidationError("That file is not a readable image.")
    except Image.DecompressionBombError:
        raise UploadValidationError("Image dimensions are too large to process safely.")

    if image.format and image.format.upper() not in cfg["ALLOWED_IMAGE_FORMATS"]:
        raise UploadValidationError(f"Image format {image.format} is not supported.")

    width, height = image.size
    if min(width, height) < cfg["MIN_IMAGE_SIDE"]:
        raise UploadValidationError(
            f"Image is too small ({width}×{height}px). Minimum side length is "
            f"{cfg['MIN_IMAGE_SIDE']}px."
        )
    if max(width, height) > cfg["MAX_IMAGE_SIDE"]:
        raise UploadValidationError(
            f"Image is too large ({width}×{height}px). Maximum side length is "
            f"{cfg['MAX_IMAGE_SIDE']}px."
        )

    # Normalise to RGB PNG: strips EXIF/GPS and unifies channels.
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    normalized = image.convert("RGB") if modality == "skin" else image.convert("L")

    folder = Path(cfg["UPLOAD_DIR"]) / str(user_id)
    folder.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.png"
    destination = folder / stored_name

    buffer = io.BytesIO()
    normalized.save(buffer, format="PNG", optimize=True)
    data = buffer.getvalue()
    destination.write_bytes(data)

    return {
        "original_filename": safe_name[:255] or "image.png",
        "stored_filename": stored_name,
        "file_path": relative_path(destination),
        "modality": modality,
        "mime_type": "image/png",
        "format": (image.format or "PNG").upper(),
        "file_size": len(data),
        "width": width,
        "height": height,
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def delete_stored_file(stored_path: str | None) -> None:
    """Remove a stored file, ignoring missing paths."""
    if not stored_path:
        return
    from .utils import resolve_path

    path = resolve_path(stored_path)
    try:
        if path and path.is_file():
            path.unlink()
    except OSError:  # pragma: no cover
        current_app.logger.warning("Could not remove file %s", stored_path)
