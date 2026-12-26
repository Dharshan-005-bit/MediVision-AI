# MediVision AI

AI-powered medical image analysis web application by **Dharshan K E**, built for the GeeksforGeeks **Build with Codex** challenge.

## Overview
MediVision AI lets users upload medical images and receive AI-assisted analysis with confidence, risk level, heatmap visualization, prediction history, and downloadable PDF reports. It supports separate **user** and **admin** roles.

## Tech stack
- Python + Flask (web application)
- MySQL (database)
- TensorFlow with MobileNetV2 (image classification model)

## Features
- User and admin accounts
- Medical image upload
- AI analysis with confidence score and risk level
- Heatmap visualization
- Prediction history
- PDF report generation

## Demo output
- Input: Brain CT image uploaded
- Result: Hemorrhage detected
- Confidence: 92.4%
- Risk: High
- Output: heatmap + PDF report

## Project files
The full project source is in `Medivision_AI_improved.zip` in this repository — download and extract it, configure MySQL and environment settings, install the Python dependencies from the extracted project, and run the Flask app.

## Note
Predictions are assistive only and are not a substitute for professional medical diagnosis.
