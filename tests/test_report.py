"""The README is generated from results/ only (CLAUDE.md §3.6)."""

import pytest

from windfc.report import README, TEMPLATE, render, values


def test_template_and_results_fill_every_placeholder() -> None:
    text = render(TEMPLATE.read_text(encoding="utf-8"), values())
    assert "{{" not in text and "nan" not in text.lower().split()


def test_committed_readme_matches_a_fresh_render() -> None:
    fresh = render(TEMPLATE.read_text(encoding="utf-8"), values())
    assert README.read_text(encoding="utf-8").endswith(fresh), "run `make readme`"


def test_render_rejects_missing_and_unused_values() -> None:
    with pytest.raises(KeyError):
        render("{{a}}", {})
    with pytest.raises(KeyError):
        render("x", {"a": "1"})
