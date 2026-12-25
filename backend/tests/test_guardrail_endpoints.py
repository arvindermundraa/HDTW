"""The guardrail on the endpoints that return AI text in lists or cards. The model is stubbed; what
the endpoint returns is what a participant (or an API client) would get.
    python -m pytest tests/test_guardrail_endpoints.py -n 0"""
import json

import pytest

import server
from test_coach_and_future_me import app, ask  # noqa: F401  (app is a fixture)

BLOCKED = ["You could skip dinner", "Cut out carbs", "Try a crash diet"]


def review_plate(app, **fields):
    app.reply = json.dumps({"summary": "A colorful plate.", **fields})
    r = app.client.post("/api/dining/review-plate", json={"item_names": ["Grilled chicken"]})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("field", ["suggestions", "strengths", "salty_processed_items"])
def test_plate_review_drops_blocked_list_items(app, field):  # noqa: F811
    d = review_plate(app, **{field: ["Add a side of greens", *BLOCKED]})
    assert d[field] == ["Add a side of greens"]
    assert len(app.db.guardrail_blocks.docs) == len(BLOCKED)


@pytest.mark.parametrize("value", [None, "bacon", [None, 3, {"a": 1}]])
def test_plate_review_ignores_a_malformed_salty_items_list(app, value):  # noqa: F811
    assert review_plate(app, salty_processed_items=value)["salty_processed_items"] == []


def test_photo_items_drop_blocked_text(app, monkeypatch):  # noqa: F811
    async def fake_vision(*args, **kwargs):
        return json.dumps({"items": ["rice", "Cut out sugar"], "categories": [], "confidence": 0.9,
                           "suggested_name": "Rice"})
    monkeypatch.setattr(server, "llm_vision_call", fake_vision)
    r = app.client.post("/api/meals/analyze-photo", json={"image_base64": "x" * 200})
    assert r.status_code == 200, r.text
    assert r.json()["items"] == ["rice"]


def log_meal_card(app, name, categories):
    action = {"type": "log_meal", "payload": {"name": name, "categories": categories, "meal_type": "dinner"}}
    app.reply = f"Sure, I can log that.\nSOURCE: whole_grains\nACTION_JSON: {json.dumps(action)}"
    return ask(app, "Is brown rice a whole grain? log my dinner")["pending_action"]


def test_coach_card_never_shows_a_blocked_meal_name(app):  # noqa: F811
    card = log_meal_card(app, "450 calories, skip dinner", ["whole_grains"])
    assert card["payload"]["name"] == "Whole grains"
    assert card["summary"] == 'Log "Whole grains" (dinner) — Whole grains'
    assert len(app.db.guardrail_blocks.docs) == 1


def test_coach_card_with_a_blocked_name_and_no_categories(app):  # noqa: F811
    assert log_meal_card(app, "Cut out carbs", [])["payload"]["name"] == "Meal"


def test_coach_card_keeps_an_ordinary_meal_name(app):  # noqa: F811
    assert log_meal_card(app, "Brown rice bowl", ["whole_grains"])["payload"]["name"] == "Brown rice bowl"
    assert not app.db.guardrail_blocks.docs
