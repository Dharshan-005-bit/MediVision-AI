"""Grad-CAM implementation.

Grad-CAM (Selvaraju et al., 2017) weights the feature maps of the last
convolutional layer by the gradient of the predicted class score. The result is
a coarse localisation map showing which pixels contributed most to the model's
decision. It is an *explanation of model attention*, not evidence of disease and
not a segmentation of a lesion.
"""

from __future__ import annotations

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None


def find_last_conv_layer(model):
    """Return the deepest convolutional layer of a Keras model."""
    import tensorflow as tf

    keras = tf.keras
    conv_types = tuple(
        t for t in (
            getattr(keras.layers, "Conv2D", None),
            getattr(keras.layers, "DepthwiseConv2D", None),
            getattr(keras.layers, "SeparableConv2D", None),
        ) if t is not None
    )

    for layer in reversed(model.layers):
        if conv_types and isinstance(layer, conv_types):
            return layer

    # Walk into nested models (e.g. a frozen MobileNetV2 backbone)
    for layer in reversed(model.layers):
        if hasattr(layer, "layers"):
            try:
                found = find_last_conv_layer(layer)
            except Exception:
                found = None
            if found is not None:
                return found
    return None


def _resize(array: np.ndarray, size: int) -> np.ndarray:
    if cv2 is not None:
        return cv2.resize(array, (size, size), interpolation=cv2.INTER_LINEAR)
    from PIL import Image

    img = Image.fromarray(array.astype(np.float32), mode="F")
    img = img.resize((size, size), Image.BILINEAR)
    return np.array(img)


def _colorize(heatmap: np.ndarray) -> np.ndarray:
    """Convert a [0,1] heatmap into an RGB uint8 JET-coloured image."""
    heat_u8 = np.uint8(np.clip(heatmap, 0, 1) * 255)
    if cv2 is not None:
        colored = cv2.applyColorMap(heat_u8, cv2.COLORMAP_JET)  # BGR
        return cv2.cvtColor(colored, cv2.COLOR_BGR2RGB)
    # Minimal fallback: blue -> red gradient
    r = heat_u8
    g = np.uint8(np.clip(255 - np.abs(heat_u8.astype(np.int16) - 128) * 2, 0, 255))
    b = np.uint8(255 - heat_u8)
    return np.dstack([r, g, b])


def compute_gradcam(model, image_array: np.ndarray, class_index: int, output_size: int = 420):
    """Compute a Grad-CAM heatmap for ``class_index``.

    Parameters
    ----------
    model : keras.Model
    image_array : np.ndarray
        Preprocessed image of shape ``(H, W, 3)`` scaled to ``[0, 1]``.
    class_index : int
        Index of the class whose score is explained.
    output_size : int
        Side length of the returned RGB heatmap.

    Returns
    -------
    tuple[np.ndarray | None, str | None]
        ``(heatmap_rgb, layer_name)`` or ``(None, reason)`` when Grad-CAM is
        unavailable for the model.
    """
    import tensorflow as tf

    keras = tf.keras

    layer = find_last_conv_layer(model)
    if layer is None:
        return None, "No convolutional layer available for Grad-CAM."

    try:
        grad_model = keras.Model(inputs=model.inputs, outputs=[layer.output, model.output])
    except Exception as exc:  # pragma: no cover - architecture dependent
        return None, f"Could not build Grad-CAM graph: {exc}"

    batch = tf.convert_to_tensor(image_array[np.newaxis, ...], dtype=tf.float32)
    try:
        with tf.GradientTape() as tape:
            conv_outputs, predictions = grad_model(batch, training=False)
            loss = predictions[:, int(class_index)]
        grads = tape.gradient(loss, conv_outputs)
        if grads is None:
            return None, "Gradients unavailable for the selected layer."
        pooled_grads = tf.reduce_mean(grads, axis=(0, 1, 2))
        conv = conv_outputs[0]
        heatmap = tf.reduce_sum(conv * pooled_grads, axis=-1)
        heatmap = tf.maximum(heatmap, 0)
        max_value = tf.reduce_max(heatmap)
        if float(max_value) > 0:
            heatmap = heatmap / max_value
        heatmap = heatmap.numpy()
    except Exception as exc:  # pragma: no cover - defensive
        return None, f"Grad-CAM failed: {exc}"

    resized = _resize(np.asarray(heatmap, dtype=np.float32), output_size)
    return _colorize(resized), layer.name


def blend_overlay(display_rgb: np.ndarray, heatmap_rgb: np.ndarray, alpha: float = 0.42) -> np.ndarray:
    """Blend a heatmap over the original image."""
    base = display_rgb.astype(np.float32)
    heat = heatmap_rgb.astype(np.float32)
    if base.shape[:2] != heat.shape[:2]:
        heat = _resize(heat, base.shape[0])
    return np.uint8(np.clip(base * (1 - alpha) + heat * alpha, 0, 255))
