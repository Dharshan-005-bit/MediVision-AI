# MediVision AI — Intelligent Medical Image Diagnosis Assistant
![Python](https://img.shields.io/badge/Python-Flask-blue) ![AI](https://img.shields.io/badge/AI-MobileNetV2-green) ![Release](https://img.shields.io/badge/Release-v1.1-orange)

Advanced AI medical imaging platform: upload scan → CNN prediction → Grad-CAM heatmap → AI report summary + risk level → PDF report → history.

## Highlights
- MobileNetV2 / TensorFlow classification, Grad-CAM explainability
- New Codex feature: AI Report Summary + Risk Explanation (`medivision/summary.py`) with unit tests
- Admin + User dashboards, dataset/model/training management, prediction history, chatbot
- Flask + MySQL, secure auth, PDF reports (ReportLab)

## Architecture
User/Admin → Flask Views → ML Inference (MobileNetV2) → Grad-CAM → Summary/Risk → MySQL + PDF Report

## Run
```bash
pip install -r requirements.txt
python app.py
```
Release: https://github.com/Dharshan-005-bit/MediVision-AI/releases/tag/v1.1
Author: Dharshan K E
