# MediVision AI – Installation and Setup Guide

## 1. Project Overview

MediVision AI is an AI-powered medical image analysis web application developed using Python, Flask, MySQL, and TensorFlow.

The application provides separate interfaces for administrators and users. Administrators can manage datasets, AI models, training activities, users, predictions, and system analytics. Users can upload medical images, perform AI-assisted analysis, view prediction history, and generate reports.

## 2. Technologies Used

- **Frontend:** HTML, CSS, JavaScript, Bootstrap
- **Backend:** Python, Flask
- **Database:** MySQL 8
- **Machine Learning:** TensorFlow, CNN, MobileNetV2
- **Image Processing:** OpenCV, Pillow
- **Report Generation:** ReportLab
- **Database Connectivity:** MySQL Connector for Python

## 3. System Requirements

Before running the project, install the following software:

- Python 3.12
- MySQL Server 8.0 or later
- MySQL Workbench (recommended)
- Visual Studio Code or another Python IDE
- Git (optional)

## 4. Project Installation

### Step 1: Extract the Project

Extract the downloaded project ZIP file.

Open the extracted `Medivision_AI` folder in Visual Studio Code.

### Step 2: Open the Terminal

Open the terminal inside the project directory.

```bash
cd Medivision_AI
```

### Step 3: Create a Python Virtual Environment

```bash
python -m venv venv
```

Activate the virtual environment.

**Windows:**

```bash
venv\Scripts\activate
```

**Linux / macOS:**

```bash
source venv/bin/activate
```

### Step 4: Install Required Dependencies

Upgrade pip:

```bash
python -m pip install --upgrade pip
```

Install the project dependencies:

```bash
pip install -r requirements.txt
```

This installs Flask, TensorFlow, MySQL Connector, OpenCV, NumPy, Pillow, ReportLab, and other required libraries.

## 5. Database Integration – MySQL

MediVision AI uses MySQL 8 as its primary database.

### Step 1: Start MySQL Server

1. Open MySQL Workbench.
2. Connect to your local MySQL Server.
3. Make sure the MySQL service is running.

### Step 2: Configure Database Connection

In the project root directory, locate the `.env.example` file.

Create a copy and rename it to:

```text
.env
```

Open the `.env` file and configure the MySQL connection settings.

```env
SECRET_KEY=replace-with-a-long-random-string

FLASK_ENV=development
HOST=0.0.0.0
PORT=3000

DB_ENGINE=mysql

MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=your-mysql-password
MYSQL_DATABASE=medivision

DATA_DIR=instance
MAX_UPLOAD_MB=12
SESSION_COOKIE_SECURE=0
```

**Important:** Change `MYSQL_USER` and `MYSQL_PASSWORD` according to your MySQL installation. The above credentials are the example defaults provided in the project configuration.

Change `SECRET_KEY` to a secure random value before deployment.

### Step 3: Initialize the Database

The project includes an automated database initialization script.

Run:

```bash
python scripts/init_db.py
```

This script automatically:

1. Connects to the MySQL server.
2. Creates the `medivision` database if it does not exist.
3. Creates all required database tables.
4. Configures primary keys and foreign key relationships.
5. Applies the MySQL database schema.

The database schema is available at:

```text
database/schema.sql
```

### Step 4: Verify Database Creation

Open MySQL Workbench and execute:

```sql
USE medivision;

SHOW TABLES;
```

The database contains the following main tables:

- users
- admins
- datasets
- ai_models
- training_runs
- medical_images
- predictions
- reports
- activity_logs
- notifications
- admin_settings

## 6. Administrator Account Creation

The project provides an automated administrator account creation script.

After initializing the database, execute:

```bash
python scripts/seed.py
```

This script automatically:

1. Creates the default administrator account.
2. Creates the administrator settings.
3. Inserts an initial administrator notification.
4. Creates a demo patient account.
5. Inserts a welcome notification for the demo patient.

## 7. Run the Application

After completing the dependency installation, database configuration, and administrator creation, start the Flask application.

Execute:

```bash
python app.py
```

The application will start on port 3000.

## 8. Alternative Database Integration – SQLite

For local testing without configuring MySQL, the project also supports SQLite.

Open the `.env` file and change:

```env
DB_ENGINE=sqlite
SQLITE_PATH=database/medivision.sqlite3
```

Initialize the SQLite database:

```bash
python scripts/init_db.py
```

Create the administrator and demo user accounts:

```bash
python scripts/seed.py
```

Start the application:

```bash
python app.py
```

The SQLite database is automatically created at:

```text
database/medivision.sqlite3
```

**Note:** SQLite is provided for local demonstrations and testing. MySQL 8 is the primary database configuration.

## 9. AI Model and Dataset Setup

After logging in as an administrator:

1. Open the administrator dashboard.
2. Navigate to the Dataset Management section.
3. Upload or configure the required medical image datasets.
4. Navigate to the Model Management section.
5. Register or train the required AI models.
6. Activate a validated model for the corresponding medical imaging modality.
7. Monitor model training and prediction activities through the administrator dashboard.

The project includes scripts for demo dataset creation, model registration, model checking, and demo model training.

Refer to the following scripts:

```text
scripts/
    bootstrap_demo.py
    check_models.py
    init_db.py
    make_demo_dataset.py
    register_demo_models.py
    seed.py
```

Use validated datasets and model artifacts for actual medical image analysis.

## 10. Troubleshooting

### Problem 1: MySQL Connection Error

**Solution:**

- Check whether MySQL Server is running.
- Verify the MySQL username and password in `.env`.
- Verify the database port.
- Ensure `DB_ENGINE=mysql`.

### Problem 2: Module Not Found Error

**Solution:**

Activate the virtual environment and execute:

```bash
pip install -r requirements.txt
```

### Problem 3: Database Tables Not Found

**Solution:**

Execute:

```bash
python scripts/init_db.py
```

Then create the default accounts:

```bash
python scripts/seed.py
```

### Problem 4: Administrator Login Not Working

**Solution:**

Execute:

```bash
python scripts/seed.py
```

Check the administrator credentials and verify that the administrator account is active in the `admins` table.

### Problem 5: TensorFlow Installation Error on Windows

**Solution:**

Make sure you are using the Python version specified by the project requirements (Python 3.12).

Refer to:

```text
scripts/fix_tensorflow_windows.bat
```

for the project's Windows TensorFlow troubleshooting script.

## 11. Execution Summary

For a fresh installation using MySQL, execute the following commands in order:

```bash

python -m venv venv

venv\Scripts\activate

pip install -r requirements.txt

python scripts/init_db.py

python scripts/seed.py

python app.py
```

Open the browser:

```text
http://127.0.0.1:3000/
```

Administrator login:

```text
http://127.0.0.1:3000/admin/login
```

## 12. Important Notes

- Ensure that MySQL Server is running before starting the application when using MySQL.
- Do not commit the `.env` file to the public repository.
- Do not share default administrator credentials.
- The `init_db.py` script supports database initialization and reset operations.
- Avoid using the `--reset` option on a database containing important data because it deletes existing application tables and their data.
- Uploaded images, generated reports, datasets, and model files are stored under the configured `instance` directory.
- AI predictions are intended for research and clinical decision support and must not replace professional medical evaluation.

---

**End of Installation and Setup Guide**

## Project Submission
See PROJECT_DESCRIPTION.md for problem, features, tech stack and future improvements.
