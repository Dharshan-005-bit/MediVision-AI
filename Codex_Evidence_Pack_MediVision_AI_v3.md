# Codex Evidence Pack — MediVision AI (updated 27 Dec 2026)

- Name: Dharshan K E
- Workshop: Build with Codex, 26 Dec 2026
- Repository: https://github.com/Dharshan-005-bit/MediVision-AI
- Release: https://github.com/Dharshan-005-bit/MediVision-AI/releases/tag/v1.1

Note: the submission form would not allow replacing the originally uploaded
evidence file in edit mode, so this updated pack is kept in the repository
alongside the code it describes. The form's Live/Runnable Release Link was
edited to the v1.1 release above and confirmed recorded on 27 Dec 2026.

## What was built in the challenge window
MediVision AI existed before the workshop. The new work done for the
one-month challenge is the **AI Report Summary + Risk Explanation** feature:
- `medivision/summary.py` — turns a prediction result into a plain-language
  summary with a risk level (High / Medium / Low) and next steps, without
  making a medical diagnosis; high risk advises consulting a doctor.
- `tests/test_summary.py` — unit tests covering the risk levels.
- Release v1.1 published with the feature and tests.

## Eight stages
1. Understand — prediction reports were hard for a non-expert to read; a
   plain-language summary with risk level was the gap.
2. Plan — add a small summary module, keep existing flows untouched, cover
   it with tests, ship as a release.
3. Build — `medivision/summary.py` added and committed to main.
4. Test — `tests/test_summary.py` added covering High/Medium/Low risk.
5. Review — checked wording makes no diagnosis claim and no accuracy or
   confidence figure is stated that did not come from a real run.
6. Document — this evidence pack, `AGENTS.md`, and release notes.
7. Ship — release v1.1 published; submission form edited to link it.
8. Automate — not yet done; no CI or scheduled task is claimed.

## Honest gaps
- The repository copy still needs `medivision/templates/` and
  `medivision/static/` pushed so a fresh clone runs the full app; the
  extracted project folder has them.
- No live hosted URL yet; the runnable release is the submission link.
- No demo accuracy/confidence number is claimed here.
