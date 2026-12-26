

CREATE DATABASE IF NOT EXISTS medivision
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE medivision;

CREATE TABLE IF NOT EXISTS users (
  id              INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  full_name       VARCHAR(120)        NOT NULL,
  email           VARCHAR(190)        NOT NULL,
  password_hash   VARCHAR(255)        NOT NULL,
  phone           VARCHAR(30)         NULL,
  date_of_birth   DATE                NULL,
  gender          ENUM('male','female','other','prefer_not_to_say') NULL,
  role            ENUM('user')        NOT NULL DEFAULT 'user',
  is_active       TINYINT(1)          NOT NULL DEFAULT 1,
  last_login_at   DATETIME            NULL,
  created_at      DATETIME            NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      DATETIME            NOT NULL DEFAULT CURRENT_TIMESTAMP
                                       ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_users_email (email),
  KEY idx_users_active (is_active),
  KEY idx_users_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


CREATE TABLE IF NOT EXISTS admins (
  id              INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  full_name       VARCHAR(120)        NOT NULL,
  username        VARCHAR(60)         NOT NULL,
  email           VARCHAR(190)        NOT NULL,
  password_hash   VARCHAR(255)        NOT NULL,
  phone           VARCHAR(30)         NULL,
  is_active       TINYINT(1)          NOT NULL DEFAULT 1,
  last_login_at   DATETIME            NULL,
  created_at      DATETIME            NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      DATETIME            NOT NULL DEFAULT CURRENT_TIMESTAMP
                                       ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_admins_username (username),
  UNIQUE KEY uq_admins_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


CREATE TABLE IF NOT EXISTS datasets (
  id              INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name            VARCHAR(150)        NOT NULL,
  modality        ENUM('ct','xray','mri','skin') NOT NULL,
  description     TEXT                NULL,
  root_path       VARCHAR(500)        NOT NULL,
  class_names_json TEXT               NOT NULL,
  num_images      INT UNSIGNED        NOT NULL DEFAULT 0,
  num_classes     INT UNSIGNED        NOT NULL DEFAULT 0,
  train_split     DECIMAL(4,3)        NOT NULL DEFAULT 0.800,
  status          ENUM('processing','ready','error') NOT NULL DEFAULT 'ready',
  uploaded_by     INT UNSIGNED        NULL,
  created_at      DATETIME            NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_datasets_modality (modality),
  KEY idx_datasets_status (status),
  CONSTRAINT fk_datasets_admin FOREIGN KEY (uploaded_by)
    REFERENCES admins (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


CREATE TABLE IF NOT EXISTS ai_models (
  id                INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name              VARCHAR(150)      NOT NULL,
  version           VARCHAR(40)       NOT NULL,
  modality          ENUM('ct','xray','mri','skin') NOT NULL,
  architecture      VARCHAR(60)       NOT NULL DEFAULT 'cnn_small',
  description       TEXT              NULL,
  model_path        VARCHAR(500)      NOT NULL,
  labels_json       TEXT              NOT NULL,
  normal_labels_json TEXT             NOT NULL,
  input_size        INT UNSIGNED      NOT NULL DEFAULT 128,
  num_classes       INT UNSIGNED      NOT NULL DEFAULT 2,
  accuracy          DECIMAL(7,5)      NULL,
  precision_score   DECIMAL(7,5)      NULL,
  recall_score      DECIMAL(7,5)      NULL,
  f1_score          DECIMAL(7,5)      NULL,
  is_active         TINYINT(1)        NOT NULL DEFAULT 0,
  is_demo           TINYINT(1)        NOT NULL DEFAULT 0,
  created_by        INT UNSIGNED      NULL,
  created_at        DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP
                                      ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_models_name_version (name, version),
  KEY idx_models_modality (modality),
  KEY idx_models_active (modality, is_active),
  CONSTRAINT fk_models_admin FOREIGN KEY (created_by)
    REFERENCES admins (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS training_runs (
  id              INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  dataset_id      INT UNSIGNED        NOT NULL,
  model_id        INT UNSIGNED        NULL,
  admin_id        INT UNSIGNED        NULL,
  model_name      VARCHAR(150)        NOT NULL,
  version         VARCHAR(40)         NOT NULL,
  architecture    VARCHAR(60)         NOT NULL,
  epochs          INT UNSIGNED        NOT NULL DEFAULT 8,
  batch_size      INT UNSIGNED        NOT NULL DEFAULT 16,
  learning_rate   DECIMAL(8,6)        NOT NULL DEFAULT 0.001000,
  image_size      INT UNSIGNED        NOT NULL DEFAULT 128,
  status          ENUM('queued','running','completed','failed') NOT NULL DEFAULT 'queued',
  progress        INT UNSIGNED        NOT NULL DEFAULT 0,
  current_epoch   INT UNSIGNED        NOT NULL DEFAULT 0,
  message         VARCHAR(255)        NULL,
  accuracy        DECIMAL(7,5)        NULL,
  val_accuracy    DECIMAL(7,5)        NULL,
  precision_score DECIMAL(7,5)        NULL,
  recall_score    DECIMAL(7,5)        NULL,
  f1_score        DECIMAL(7,5)        NULL,
  loss            DECIMAL(10,5)       NULL,
  val_loss        DECIMAL(10,5)       NULL,
  history_json    LONGTEXT            NULL,
  confusion_matrix_json TEXT          NULL,
  class_names_json TEXT              NULL,
  log_text        LONGTEXT            NULL,
  started_at      DATETIME            NULL,
  finished_at     DATETIME            NULL,
  created_at      DATETIME            NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_runs_status (status),
  KEY idx_runs_dataset (dataset_id),
  CONSTRAINT fk_runs_dataset FOREIGN KEY (dataset_id)
    REFERENCES datasets (id) ON DELETE CASCADE,
  CONSTRAINT fk_runs_model FOREIGN KEY (model_id)
    REFERENCES ai_models (id) ON DELETE SET NULL,
  CONSTRAINT fk_runs_admin FOREIGN KEY (admin_id)
    REFERENCES admins (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


CREATE TABLE IF NOT EXISTS medical_images (
  id                INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id           INT UNSIGNED      NOT NULL,
  original_filename VARCHAR(255)      NOT NULL,
  stored_filename   VARCHAR(120)      NOT NULL,
  file_path         VARCHAR(500)      NOT NULL,
  modality          ENUM('ct','xray','mri','skin') NOT NULL,
  mime_type         VARCHAR(100)      NOT NULL,
  format            VARCHAR(20)       NULL,
  file_size         INT UNSIGNED      NOT NULL,
  width             INT UNSIGNED      NULL,
  height            INT UNSIGNED      NULL,
  sha256            CHAR(64)          NOT NULL,
  is_deleted        TINYINT(1)        NOT NULL DEFAULT 0,
  uploaded_at       DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_images_user (user_id),
  KEY idx_images_modality (modality),
  KEY idx_images_uploaded (uploaded_at),
  KEY idx_images_hash (sha256),
  CONSTRAINT fk_images_user FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS predictions (
  id                  INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  image_id            INT UNSIGNED    NOT NULL,
  user_id             INT UNSIGNED    NOT NULL,
  model_id            INT UNSIGNED    NULL,
  modality            ENUM('ct','xray','mri','skin') NOT NULL,
  predicted_label     VARCHAR(120)    NULL,
  predicted_index     INT             NULL,
  confidence          DECIMAL(7,5)    NULL,
  is_abnormal         TINYINT(1)      NULL,
  status              ENUM('completed','failed') NOT NULL DEFAULT 'completed',
  latency_ms          INT UNSIGNED    NULL,
  class_scores_json   TEXT            NULL,
  gradcam_heatmap_path VARCHAR(500)   NULL,
  gradcam_overlay_path VARCHAR(500)   NULL,
  error_message       VARCHAR(500)    NULL,
  created_at          DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_pred_user (user_id),
  KEY idx_pred_image (image_id),
  KEY idx_pred_model (model_id),
  KEY idx_pred_status (status),
  KEY idx_pred_created (created_at),
  CONSTRAINT fk_pred_image FOREIGN KEY (image_id)
    REFERENCES medical_images (id) ON DELETE CASCADE,
  CONSTRAINT fk_pred_user FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE CASCADE,
  CONSTRAINT fk_pred_model FOREIGN KEY (model_id)
    REFERENCES ai_models (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


CREATE TABLE IF NOT EXISTS reports (
  id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  prediction_id INT UNSIGNED        NOT NULL,
  user_id       INT UNSIGNED        NOT NULL,
  file_path     VARCHAR(500)        NOT NULL,
  file_size     INT UNSIGNED        NULL,
  generated_at  DATETIME            NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_reports_prediction (prediction_id),
  KEY idx_reports_user (user_id),
  CONSTRAINT fk_reports_prediction FOREIGN KEY (prediction_id)
    REFERENCES predictions (id) ON DELETE CASCADE,
  CONSTRAINT fk_reports_user FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS activity_logs (
  id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  actor_type  ENUM('user','admin','system') NOT NULL DEFAULT 'user',
  actor_id    INT UNSIGNED  NULL,
  action      VARCHAR(80)   NOT NULL,
  details     VARCHAR(500)  NULL,
  ip_address  VARCHAR(45)   NULL,
  created_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_logs_actor (actor_type, actor_id),
  KEY idx_logs_created (created_at),
  KEY idx_logs_action (action)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS notifications (
  id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id     INT UNSIGNED  NULL,
  admin_only  TINYINT(1)    NOT NULL DEFAULT 0,
  title       VARCHAR(150)  NOT NULL,
  message     VARCHAR(500)  NOT NULL,
  type        ENUM('info','success','warning','danger') NOT NULL DEFAULT 'info',
  link        VARCHAR(255)  NULL,
  is_read     TINYINT(1)    NOT NULL DEFAULT 0,
  created_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_notif_user (user_id, is_read),
  KEY idx_notif_admin (admin_only, is_read),
  CONSTRAINT fk_notif_user FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS admin_settings (
  id                        INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  admin_id                  INT UNSIGNED  NOT NULL,
  email_notifications       TINYINT(1)    NOT NULL DEFAULT 1,
  prediction_alerts         TINYINT(1)    NOT NULL DEFAULT 1,
  low_confidence_threshold  DECIMAL(4,3)  NOT NULL DEFAULT 0.600,
  maintenance_note          TEXT          NULL,
  updated_at                DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP
                                          ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_settings_admin (admin_id),
  CONSTRAINT fk_settings_admin FOREIGN KEY (admin_id)
    REFERENCES admins (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
