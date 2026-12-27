from medivision.summary import build_summary, risk_level
def test_high_risk():
    s = build_summary("Hemorrhage", 0.924)
    assert s["risk_level"] == "High" and s["confidence_percent"] == 92.4
def test_medium_low():
    assert risk_level(0.7) == "Medium"
    assert risk_level(0.4) == "Low"
