# MediVision AI — Agent Instructions

## Project
MediVision AI is a medical-image analysis web app by Dharshan K E.
New feature (27 Dec 2026, Build with Codex): AI Report Summary + Risk
Explanation in `medivision/summary.py`, with tests in `tests/test_summary.py`.

## Rules for agents working in this repo
- Do not break existing prediction, report, or auth flows.
- Summary wording must not make a medical diagnosis. For high risk, advise
  consulting a doctor.
- Never commit credentials, `.env` files, patient data, datasets, or model
  weights. Use `.env.example` for configuration shape only.
- Never invent accuracy, confidence, or test results. Report only numbers
  from a real run, and label sample output as illustrative.
- Add or update tests for every behaviour change, and run them before
  claiming a change works.

## Layout
- `app.py` — entry point
- `medivision/` — application package (views, reports, summary, templates, static)
- `tests/` — unit tests
- `database/` — schema files
- `scripts/` — setup and demo-data scripts

## Release
v1.1: https://github.com/Dharshan-005-bit/MediVision-AI/releases/tag/v1.1
