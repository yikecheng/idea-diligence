from pathlib import Path

from streamlit.testing.v1 import AppTest

from idea_diligence.engine import load_demo_brief, run_analysis
from idea_diligence.storage import recent_runs, save_run


ENTRYPOINT = Path(__file__).resolve().parents[1] / "streamlit_app.py"


def test_public_demo_separates_browser_sessions(monkeypatch, tmp_path):
    private_db = tmp_path / "private.sqlite3"
    monkeypatch.setenv("IDEA_DILIGENCE_DB", str(private_db))
    report = run_analysis(load_demo_brief(), "demo")
    report["brief"]["title"] = "Private research"
    save_run(report, private_db)

    first = AppTest.from_file(str(ENTRYPOINT)).run()
    assert not first.exception
    assert all("Private research" not in item.value for item in first.caption)
    next(button for button in first.button if button.label == "Open Catch Me Up on Anything demo").click().run()
    [history] = [item for item in first.selectbox if item.label == "Saved analysis"]
    assert history.value is None and history.options == ["Catch Me Up on Anything"]

    second = AppTest.from_file(str(ENTRYPOINT)).run()
    assert not second.exception
    assert not any(item.label == "Saved analysis" for item in second.selectbox)
    next(button for button in second.button if button.label == "New idea").click().run()
    assert all("AI research" not in item.options for item in second.radio)
    assert [row[2] for row in recent_runs(private_db)] == ["Private research"]


def test_public_case_link_opens_read_only_archive(monkeypatch, tmp_path):
    private_db = tmp_path / "private.sqlite3"
    monkeypatch.setenv("IDEA_DILIGENCE_DB", str(private_db))
    direct = AppTest.from_file(str(ENTRYPOINT))
    direct.query_params["case"] = "binder"
    direct.run()
    assert not direct.exception
    assert any("Read-only" in caption.value for caption in direct.caption)
    assert any(button.proto.label == "Download published case (JSON)" for button in direct.get("download_button"))
    home = next(button for button in direct.button if button.label == "Workspace home")
    home.click().run()
    assert "case" not in direct.query_params
    next(button for button in direct.button if button.label == "View published case").click().run()
    assert direct.query_params["case"] == ["binder"]
    assert not direct.exception
    assert not any(item.label == "Saved analysis" for item in direct.selectbox)
    assert not private_db.exists()
