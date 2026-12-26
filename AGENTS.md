# AGENTS.md — MediVision AI

## Project overview
MediVision AI is an AI-powered medical image analysis web application built for the GeeksforGeeks Build with Codex challenge by Dharshan K E.

- Stack: Python, Flask, MySQL, TensorFlow (MobileNetV2)
- Roles: user and admin
- Features: medical image upload, AI analysis, prediction history, PDF report generation
- Demo output: Brain CT uploaded, Hemorrhage detected, 92.4% confidence, High risk, heatmap, PDF report

## Repository layout
- `Medivision_AI_improved.zip` — the full project source archive. Extract it to run the app locally.
- `README.md` — project description and setup notes.

## Guidance for coding agents
- Keep the Flask + MySQL + TensorFlow MobileNetV2 architecture; do not swap frameworks without discussion.
- Never commit real patient data, credentials, or API keys. Use environment variables for secrets and database settings.
- Predictions are assistive only and must be presented with confidence and risk level; do not present them as a medical diagnosis.
- Preserve the user/admin role separation and the prediction-history and PDF-report flows when modifying code.
- Test image-upload and analysis flows with sample (non-patient) images before committing changes.
