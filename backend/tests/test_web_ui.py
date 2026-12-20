from pathlib import Path

HTML = Path(__file__).resolve().parents[1] / "app" / "judgment_agent" / "web" / "index.html"


def test_page_is_backend_driven_and_has_required_labels():
    text = HTML.read_text(encoding="utf-8")
    for label in ("run_id", "handoff_status", "candidate", "branch_reason", "attempts",
                  "readback_diff", "dry_run_diff", "error"):
        assert label in text
    assert "fetch(" in text
    assert "setInterval" not in text  # 不用定时动画推进状态
