"""Keras model architectures.

Two architectures are exposed in the admin training interface:

``cnn_small``
    A compact convolutional network that trains quickly on small datasets and
    is a sensible baseline for research use.
``mobilenetv2``
    MobileNetV2 transfer learning. ImageNet weights are used when they can be
    downloaded; otherwise the backbone starts from random weights.

Nothing here claims clinical validity. Models are only as trustworthy as the
dataset they are trained and independently validated on.
"""

from __future__ import annotations

ARCHITECTURES = {
    "cnn_small": "Compact CNN baseline (fast, small datasets)",
    "mobilenetv2": "MobileNetV2 transfer learning (ImageNet backbone)",
}

DEFAULT_ARCHITECTURE = "cnn_small"


def build_model(architecture: str = DEFAULT_ARCHITECTURE, num_classes: int = 2, input_size: int = 128):
    """Build an uncompiled Keras model for the given architecture."""
    import tensorflow as tf

    keras = tf.keras
    layers = keras.layers
    architecture = (architecture or DEFAULT_ARCHITECTURE).lower()

    inputs = keras.Input(shape=(input_size, input_size, 3), name="image")

    if architecture == "mobilenetv2":
        try:
            base = keras.applications.MobileNetV2(
                include_top=False,
                weights="imagenet",
                input_shape=(input_size, input_size, 3),
            )
        except Exception:  # offline environment: random init backbone
            base = keras.applications.MobileNetV2(
                include_top=False,
                weights=None,
                input_shape=(input_size, input_size, 3),
            )
        base.trainable = False
        x = layers.Rescaling(2.0, offset=-1.0, name="mobilenet_scaling")(inputs)
        x = base(x, training=False)
        x = layers.GlobalAveragePooling2D(name="gap")(x)
        x = layers.Dropout(0.3)(x)
        x = layers.Dense(128, activation="relu")(x)
        outputs = layers.Dense(num_classes, activation="softmax", name="predictions")(x)
    else:
        # Momentum 0.9 lets the moving statistics converge within a short run;
        # the default 0.99 can leave validation inference badly calibrated when
        # a dataset only yields a few dozen optimisation steps.
        x = layers.Conv2D(32, 3, padding="same", activation="relu", name="conv_1")(inputs)
        x = layers.BatchNormalization(momentum=0.9)(x)
        x = layers.MaxPooling2D(name="pool_1")(x)

        x = layers.Conv2D(64, 3, padding="same", activation="relu", name="conv_2")(x)
        x = layers.BatchNormalization(momentum=0.9)(x)
        x = layers.MaxPooling2D(name="pool_2")(x)

        x = layers.Conv2D(128, 3, padding="same", activation="relu", name="conv_3")(x)
        x = layers.BatchNormalization(momentum=0.9)(x)
        x = layers.MaxPooling2D(name="pool_3")(x)

        x = layers.Conv2D(128, 3, padding="same", activation="relu", name="conv_4")(x)
        x = layers.GlobalAveragePooling2D(name="gap")(x)
        x = layers.Dense(128, activation="relu", name="dense_features")(x)
        x = layers.Dropout(0.35)(x)
        outputs = layers.Dense(num_classes, activation="softmax", name="predictions")(x)

    return keras.Model(inputs=inputs, outputs=outputs, name=f"medivision_{architecture}")


def compile_model(model, learning_rate: float = 1e-3):
    import tensorflow as tf

    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate=float(learning_rate)),
        loss="sparse_categorical_crossentropy",
        metrics=["accuracy"],
    )
    return model
