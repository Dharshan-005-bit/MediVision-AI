-- ============================================================================
--  MediVision AI - SQLite mirror of database/schema.sql
--  Used only when DB_ENGINE=sqlite (zero-configuration local demo / CI).
--  The production schema is database/schema.sql (MySQL 8).
-- ============================================================================

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  full_name     TEXT    NOT NULL,
  email         TEXT    NOT NULL UNIQUE,
  password_hash TEXT    NOT NULL,
  phone         TEXT,
  date_of_birth TEXT,
  gender        TEXT    CHECK (gender IN ('male','female','other','prefer_not_to_say')),
  role          TEXT    NOT NULL DEFAULT 'user',
  is_active     INTEGER NOT NULL DEFAULT 1,
  last_login_at TEXT,
  created_at    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS admins (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  full_name     TEXT    NOT NULL,
  username      TEXT    NOT NULL UNIQUE,
  email         TEXT    NOT NULL UNIQUE,
  password_hash TEXT    NOT NULL,
  phone         TEXT,
  is_active     INTEGER NOT NULL DEFAULT 1,
  last_login_at TEXT,
  created_at    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS datasets (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  name              TEXT    NOT NULL,
  modality          TEXT    NOT NULL CHECK (modality IN ('ct','xray','mri','skin')),
  description       TEXT,
  root_path         TEXT    NOT NULL,
  class_names_json  TEXT    NOT NULL,
  num_images        INTEGER NOT NULL DEFAULT 0,
  num_classes       INTEGER NOT NULL DEFAULT 0,
  train_split       REAL    NOT NULL DEFAULT 0.8,
  status            TEXT    NOT NULL DEFAULT 'ready',
  uploaded_by       INTEGER REFERENCES admins(id) ON DELETE SET NULL,
  created_at        TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ai_models (
  id                  INTEGER PRIMARY KEY AUTOINCREMENT,
  name                TEXT    NOT NULL,
  version             TEXT    NOT NULL,
  modality            TEXT    NOT NULL CHECK (modality IN ('ct','xray','mri','skin')),
  architecture        TEXT    NOT NULL DEFAULT 'cnn_small',
  description         TEXT,
  model_path          TEXT    NOT NULL,
  labels_json         TEXT    NOT NULL,
  normal_labels_json  TEXT    NOT NULL,
  input_size          INTEGER NOT NULL DEFAULT 128,
  num_classes         INTEGER NOT NULL DEFAULT 2,
  accuracy            REAL,
  precision_score     REAL,
  recall_score        REAL,
  f1_score            REAL,
  is_active           INTEGER NOT NULL DEFAULT 0,
  is_demo             INTEGER NOT NULL DEFAULT 0,
  created_by          INTEGER REFERENCES admins(id) ON DELETE SET NULL,
  created_at          TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (name, version)
);

CREATE TABLE IF NOT EXISTS training_runs (
  id                    INTEGER PRIMARY KEY AUTOINCREMENT,
  dataset_id            INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
  model_id              INTEGER REFERENCES ai_models(id) ON DELETE SET NULL,
  admin_id              INTEGER REFERENCES admins(id) ON DELETE SET NULL,
  model_name            TEXT    NOT NULL,
  version               TEXT    NOT NULL,
  architecture          TEXT    NOT NULL,
  epochs                INTEGER NOT NULL DEFAULT 8,
  batch_size            INTEGER NOT NULL DEFAULT 16,
  learning_rate         REAL    NOT NULL DEFAULT 0.001,
  image_size            INTEGER NOT NULL DEFAULT 128,
  status                TEXT    NOT NULL DEFAULT 'queued',
  progress              INTEGER NOT NULL DEFAULT 0,
  current_epoch         INTEGER NOT NULL DEFAULT 0,
  message               TEXT,
  accuracy              REAL,
  val_accuracy          REAL,
  precision_score       REAL,
  recall_score          REAL,
  f1_score              REAL,
  loss                  REAL,
  val_loss              REAL,
  history_json          TEXT,
  confusion_matrix_json TEXT,
  class_names_json      TEXT,
  log_text              TEXT,
  started_at            TEXT,
  finished_at           TEXT,
  created_at            TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS medical_images (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  original_filename TEXT    NOT NULL,
  stored_filename   TEXT    NOT NULL,
  file_path         TEXT    NOT NULL,
  modality          TEXT    NOT NULL CHECK (modality IN ('ct','xray','mri','skin')),
  mime_type         TEXT    NOT NULL,
  format            TEXT,
  file_size         INTEGER NOT NULL,
  width             INTEGER,
  height            INTEGER,
  sha256            TEXT    NOT NULL,
  is_deleted        INTEGER NOT NULL DEFAULT 0,
  uploaded_at       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS predictions (
  id                   INTEGER PRIMARY KEY AUTOINCREMENT,
  image_id             INTEGER NOT NULL REFERENCES medical_images(id) ON DELETE CASCADE,
  user_id              INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  model_id             INTEGER REFERENCES ai_models(id) ON DELETE SET NULL,
  modality             TEXT    NOT NULL,
  predicted_label      TEXT,
  predicted_index      INTEGER,
  confidence           REAL,
  is_abnormal          INTEGER,
  status               TEXT    NOT NULL DEFAULT 'completed',
  latency_ms           INTEGER,
  class_scores_json    TEXT,
  gradcam_heatmap_path TEXT,
  gradcam_overlay_path TEXT,
  error_message        TEXT,
  created_at           TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS reports (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  prediction_id INTEGER NOT NULL REFERENCES predictions(id) ON DELETE CASCADE,
  user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  file_path     TEXT    NOT NULL,
  file_size     INTEGER,
  generated_at  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS activity_logs (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  actor_type TEXT    NOT NULL DEFAULT 'user',
  actor_id   INTEGER,
  action     TEXT    NOT NULL,
  details    TEXT,
  ip_address TEXT,
  created_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS notifications (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    INTEGER REFERENCES users(id) ON DELETE CASCADE,
  admin_only INTEGER NOT NULL DEFAULT 0,
  title      TEXT    NOT NULL,
  message    TEXT    NOT NULL,
  type       TEXT    NOT NULL DEFAULT 'info',
  link       TEXT,
  is_read    INTEGER NOT NULL DEFAULT 0,
  created_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS admin_settings (
  id                       INTEGER PRIMARY KEY AUTOINCREMENT,
  admin_id                 INTEGER NOT NULL UNIQUE REFERENCES admins(id) ON DELETE CASCADE,
  email_notifications      INTEGER NOT NULL DEFAULT 1,
  prediction_alerts        INTEGER NOT NULL DEFAULT 1,
  low_confidence_threshold REAL    NOT NULL DEFAULT 0.6,
  maintenance_note         TEXT,
  updated_at               TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_active ON users(is_active);
CREATE INDEX IF NOT EXISTS idx_datasets_modality ON datasets(modality);
CREATE INDEX IF NOT EXISTS idx_models_active ON ai_models(modality, is_active);
CREATE INDEX IF NOT EXISTS idx_runs_status ON training_runs(status);
CREATE INDEX IF NOT EXISTS idx_images_user ON medical_images(user_id);
CREATE INDEX IF NOT EXISTS idx_pred_user ON predictions(user_id);
CREATE INDEX IF NOT EXISTS idx_pred_status ON predictions(status);
CREATE INDEX IF NOT EXISTS idx_pred_created ON predictions(created_at);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read);
CREATE INDEX IF NOT EXISTS idx_notif_admin ON notifications(admin_only, is_read);
CREATE INDEX IF NOT EXISTS idx_logs_created ON activity_logs(created_at);
