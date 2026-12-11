from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_two_runs_render_all_tabs_and_diff(monkeypatch):
    for var in ("OPENAI_API_KEY", "GITHUB_TOKEN"):
        monkeypatch.setenv(var, "")  # empty beats any value load_dotenv might add
    at = AppTest.from_file(APP, default_timeout=60).run()
    run_btn = next(b for b in at.button if "Run Architecture Simulation" in b.label)

    run_btn.click().run()
    assert not at.exception
    availability = next(r for r in at.radio if r.label == "Availability Target")
    availability.set_value("Critical (Multi-Region)").run()
    next(b for b in at.button if "Run Architecture Simulation" in b.label).click().run()

    assert not at.exception
    assert len(at.session_state.history) == 2
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["🛑 New blockers"] == "2"
    assert any("FIN-03" in e.value for e in at.error)
