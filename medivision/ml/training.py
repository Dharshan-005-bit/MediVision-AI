"""Background model training.

Training is deliberately a separate workflow from inference:

* an administrator creates a run (dataset + architecture + hyper-parameters),
* the run is executed in a daemon thread with its own database connections,
* progress, metrics, history and logs are written back to ``training_runs``,
* the trained artefact is registered in ``ai_models`` as **inactive**; it only
  becomes the live model when an administrator activates it.
"""

from __future__ import annotations

import math
import random
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from flask import current_app

from .. import db
from ..utils import dumps_json, log_activity, notify, relative_path, resolve_path, sanitize_folder_name
from .dataset import augment_array, build_index, split_samples
from .models import build_model, compile_model
from .modalities import preprocess_file

NORMAL_CLASS_HINTS = {
    "normal",
    "normal_case",
    "healthy",
    "no_tumor",
    "notumor",
    "no_finding",
    "negative",
    "benign_normal",
}


def start_training_thread(app, run_id: int) -> None:
    thread = threading.Thread(
        target=run_training_job,
        args=(app, run_id),
        name=f"medivision-train-{run_id}",
        daemon=True,
    )
    thread.start()


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _set_run(run_id: int, **values) -> None:
    db.update("training_runs", values, "id = %s", (run_id,))


def run_training_job(app, run_id: int) -> None:
    with app.app_context():
        try:
            _train(run_id)
        except Exception as exc:  # pragma: no cover - depends on data/model
            current_app.logger.exception("Training run %s failed", run_id)
            _set_run(
                run_id,
                status="failed",
                message=str(exc)[:250],
                finished_at=_now(),
            )
            notify(
                "Training failed",
                f"Training run #{run_id} failed: {str(exc)[:180]}",
                admin_only=True,
                type_="danger",
            )
            log_activity("system", None, "training_failed", f"Run #{run_id}: {exc}")


def _train(run_id: int) -> None:
    run = db.query_one("SELECT * FROM training_runs WHERE id = %s", (run_id,))
    if not run:
        return
    dataset = db.query_one("SELECT * FROM datasets WHERE id = %s", (run["dataset_id"],))
    if not dataset:
        raise RuntimeError("The dataset linked to this run no longer exists.")

    root = resolve_path(dataset["root_path"])
    class_names, samples = build_index(root)
    train_samples, val_samples = split_samples(samples, float(dataset["train_split"]))
    if not train_samples or not val_samples:
        raise RuntimeError("The dataset needs at least two images per class to split into train/validation sets.")

    epochs = int(run["epochs"])
    batch_size = int(run["batch_size"])
    image_size = int(run["image_size"])
    learning_rate = float(run["learning_rate"])
    modality = dataset["modality"]

    _set_run(
        run_id,
        status="running",
        started_at=_now(),
        progress=5,
        current_epoch=0,
        message="Loading TensorFlow and indexing images…",
        class_names_json=dumps_json(class_names),
        log_text=(
            f"[{_now()}] Run #{run_id} started\n"
            f"dataset: {dataset['name']} ({len(samples)} images, {len(class_names)} classes)\n"
            f"train/val: {len(train_samples)}/{len(val_samples)}  architecture: {run['architecture']}\n"
        ),
    )
    log_lines = [
        f"[{_now()}] Run #{run_id} started",
        f"Classes: {', '.join(class_names)}",
        f"Train/val images: {len(train_samples)}/{len(val_samples)}",
    ]

    import tensorflow as tf

    keras = tf.keras

    class _ImageSequence(keras.utils.PyDataset):
        def __init__(self, items, augment=False, shuffle=False, **kwargs):
            super().__init__(**kwargs)
            self.items = list(items)
            self.augment = augment
            self.should_shuffle = shuffle
            self.indices = list(range(len(self.items)))

        def __len__(self):
            return max(1, math.ceil(len(self.items) / batch_size))

        def __getitem__(self, index):
            batch = [self.items[i] for i in self.indices[index * batch_size:(index + 1) * batch_size]]
            images, labels = [], []
            for path, label in batch:
                array, _ = preprocess_file(path, modality, image_size)
                if self.augment:
                    array = augment_array(array, random.Random())
                images.append(array)
                labels.append(label)
            if not images:  # pragma: no cover - PyDataset should not request empty batches
                images = [np.zeros((image_size, image_size, 3), dtype=np.float32)]
                labels = [0]
            return np.stack(images).astype(np.float32), np.array(labels, dtype=np.int32)

        def on_epoch_end(self):
            if self.should_shuffle:
                random.shuffle(self.items)

    train_seq = _ImageSequence(train_samples, augment=True, shuffle=True)
    val_seq = _ImageSequence(val_samples, augment=False)

    history = {"accuracy": [], "val_accuracy": [], "loss": [], "val_loss": []}

    class _DbProgress(keras.callbacks.Callback):
        def on_epoch_begin(self, epoch, logs=None):
            _set_run(run_id, current_epoch=epoch + 1, message=f"Training epoch {epoch + 1}/{epochs}…")

        def on_epoch_end(self, epoch, logs=None):
            logs = logs or {}
            for key in history:
                if key in logs:
                    history[key].append(float(logs[key]))
            progress = int(10 + ((epoch + 1) / max(1, epochs)) * 75)
            line = (
                f"epoch {epoch + 1}/{epochs} - loss {logs.get('loss', 0):.4f} - "
                f"accuracy {logs.get('accuracy', 0):.4f} - val_loss {logs.get('val_loss', 0):.4f} - "
                f"val_accuracy {logs.get('val_accuracy', 0):.4f}"
            )
            log_lines.append(f"[{_now()}] {line}")
            _set_run(
                run_id,
                progress=min(progress, 88),
                history_json=dumps_json(history),
                log_text="\n".join(log_lines[-400:]),
                accuracy=float(logs.get("accuracy", 0) or 0),
                val_accuracy=float(logs.get("val_accuracy", 0) or 0),
                loss=float(logs.get("loss", 0) or 0),
                val_loss=float(logs.get("val_loss", 0) or 0),
                message=f"Epoch {epoch + 1}/{epochs} complete",
            )

    model = build_model(run["architecture"], len(class_names), image_size)
    compile_model(model, learning_rate)

    # Keep the epoch with the best validation accuracy so a late fluctuation does
    # not leave the registered model in a worse state than an earlier epoch.
    model_dir = Path(current_app.config["MODEL_DIR"])
    model_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = model_dir / f"weights_run_{run_id}.weights.h5"

    _set_run(run_id, progress=10, message=f"Training {len(class_names)}-class model…")

    model.fit(
        train_seq,
        validation_data=val_seq,
        epochs=epochs,
        verbose=0,
        callbacks=[
            _DbProgress(),
            keras.callbacks.ModelCheckpoint(
                filepath=str(checkpoint_path),
                monitor="val_accuracy",
                save_best_only=True,
                save_weights_only=True,
                verbose=0,
            ),
        ],
    )

    if checkpoint_path.exists():
        try:
            model.load_weights(str(checkpoint_path))
        finally:
            checkpoint_path.unlink(missing_ok=True)

    _set_run(run_id, progress=90, message="Evaluating on the validation split…")
    val_seq_eval = _ImageSequence(val_samples, augment=False)
    probabilities = model.predict(val_seq_eval, verbose=0)
    y_pred = np.argmax(probabilities, axis=1)
    y_true = np.array([label for _, label in val_seq_eval.items], dtype=np.int32)

    from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support

    accuracy = float(accuracy_score(y_true, y_pred)) if len(y_true) else 0.0
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="macro", zero_division=0
    )
    matrix = confusion_matrix(y_true, y_pred, labels=list(range(len(class_names)))).tolist()

    # Validation loss of the final (best-checkpoint) model, computed from the
    # probabilities already in memory.
    eps = 1e-9
    if len(y_true):
        true_probs = np.clip(probabilities[np.arange(len(y_true)), y_true], eps, 1.0)
        evaluated_val_loss = float(-np.mean(np.log(true_probs)))
    else:
        evaluated_val_loss = 0.0

    filename = (
        f"{sanitize_folder_name(modality)}_{sanitize_folder_name(run['model_name'])}"
        f"_v{sanitize_folder_name(run['version'])}_{int(time.time())}.keras"
    )
    model_path = model_dir / filename
    model.save(str(model_path))

    detail = (
        f"Validation accuracy {accuracy:.3f}, macro F1 {float(f1):.3f} "
        f"on {len(y_true)} held-out images."
    )

    _set_run(
        run_id,
        progress=97,
        message="Registering trained model…",
        accuracy=float(accuracy),
        val_accuracy=float(accuracy),
        precision_score=float(precision),
        recall_score=float(recall),
        f1_score=float(f1),
        confusion_matrix_json=dumps_json(matrix),
        class_names_json=dumps_json(class_names),
        history_json=dumps_json(history),
        loss=float(history["loss"][-1]) if history["loss"] else None,
        val_loss=evaluated_val_loss,
    )

    normal_labels = [c for c in class_names if c.strip().lower() in NORMAL_CLASS_HINTS]
    existing = db.query_one(
        "SELECT id FROM ai_models WHERE name = %s AND version = %s",
        (run["model_name"], run["version"]),
    )
    if existing:
        db.update(
            "ai_models",
            {
                "modality": modality,
                "architecture": run["architecture"],
                "model_path": relative_path(model_path),
                "labels_json": dumps_json(class_names),
                "normal_labels_json": dumps_json(normal_labels),
                "input_size": image_size,
                "num_classes": len(class_names),
                "accuracy": float(accuracy),
                "precision_score": float(precision),
                "recall_score": float(recall),
                "f1_score": float(f1),
                "updated_at": _now(),
            },
            "id = %s",
            (existing["id"],),
        )
        model_id = existing["id"]
    else:
        model_id = db.insert(
            "ai_models",
            {
                "name": run["model_name"],
                "version": run["version"],
                "modality": modality,
                "architecture": run["architecture"],
                "description": f"Trained from dataset “{dataset['name']}”. {detail}",
                "model_path": relative_path(model_path),
                "labels_json": dumps_json(class_names),
                "normal_labels_json": dumps_json(normal_labels),
                "input_size": image_size,
                "num_classes": len(class_names),
                "accuracy": float(accuracy),
                "precision_score": float(precision),
                "recall_score": float(recall),
                "f1_score": float(f1),
                "is_active": 0,
                "is_demo": 0,
                "created_by": run["admin_id"],
            },
        )

    log_lines.append(f"[{_now()}] Completed. {detail}")
    _set_run(
        run_id,
        status="completed",
        progress=100,
        message="Training complete — activate the model to use it.",
        model_id=model_id,
        finished_at=_now(),
        log_text="\n".join(log_lines[-400:]),
    )

    log_activity("system", run["admin_id"], "training_completed", f"Run #{run_id}: {detail}")
    notify(
        "Training completed",
        f"“{run['model_name']}” {run['version']} reached {accuracy * 100:.1f}% validation accuracy. "
        "Activate it from AI Models when you are satisfied.",
        admin_only=True,
        type_="success",
        link="/admin/models",
    )
