"""AI report summary + risk explanation (new Codex feature)."""
def risk_level(confidence):
    if confidence >= 0.85: return "High"
    if confidence >= 0.60: return "Medium"
    return "Low"
def build_summary(prediction, confidence):
    risk = risk_level(confidence)
    pct = round(confidence * 100, 1)
    steps = {
        "High": "Consult a specialist promptly and review the heatmap region.",
        "Medium": "Review with a clinician and consider a repeat scan.",
        "Low": "No urgent action indicated; routine follow-up advised.",
    }[risk]
    return {
        "prediction": prediction,
        "confidence_percent": pct,
        "risk_level": risk,
        "summary": f"{prediction} detected with {pct}% confidence. Risk level: {risk}.",
        "next_steps": steps,
    }
