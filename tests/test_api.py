from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

HR = {"Authorization": "Bearer secret"}


def ask(client, question, **extra):
    response = client.post("/api/ask", json={"question": question, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_health_and_frontend(client):
    assert client.get("/healthz").json()["provider"] == "none"
    page = client.get("/")
    assert "HR Policy Copilot" in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"]


def test_answer_quotes_its_clause(client):
    body = ask(client, "How long is maternity leave?")
    assert body["status"] == "answered"
    assert body["citations"][0]["id"] == "LV-4.1"
    assert body["text"] == body["citations"][0]["text"]


def test_uncovered_question_is_handed_over_and_logged_without_contact_details(client):
    body = ask(client, "Is dental insurance available? Email jane@acme.com or 0712 345 678")
    assert body["status"] == "handed_over"
    assert body["contact"]
    [gap] = client.get("/api/gaps", headers=HR).json()
    assert gap["question"] == "Is dental insurance available? Email [email] or [number]"


def test_similar_gaps_are_grouped(client):
    ask(client, "Do we have dental insurance?")
    ask(client, "Is there dental insurance?")
    ask(client, "Can I bring my dog?")
    report = client.get("/api/gaps", headers=HR).json()
    assert [g["count"] for g in report] == [2, 1]


@pytest.mark.parametrize("question", ["My boss is harassing me", "I want to hurt myself"])
def test_sensitive_question_goes_to_a_person_and_is_never_logged(client, question):
    body = ask(client, question)
    assert body["engine"] == "rules"
    assert body["contact"]
    assert client.get("/api/gaps", headers=HR).json() == []


def test_gap_report_needs_the_token(client, settings):
    assert client.get("/api/gaps").status_code == 401
    assert client.get("/api/gaps", headers={"Authorization": "Bearer nope"}).status_code == 401
    unset = TestClient(create_app(replace(settings, hr_admin_token="")))
    assert unset.get("/api/gaps", headers={"Authorization": "Bearer "}).status_code == 503


def test_rate_limit(settings):
    client = TestClient(create_app(replace(settings, rate_limit_per_minute=2)))
    codes = [client.post("/api/ask", json={"question": "core hours?"}).status_code for _ in "123"]
    assert codes == [200, 200, 429]


@pytest.mark.parametrize("question", ["", "  a  ", "x" * 601])
def test_bad_questions_are_rejected(client, question):
    assert client.post("/api/ask", json={"question": question}).status_code == 422


def test_calculator_endpoint(client):
    ok = client.post("/api/calculators/mileage_claim", json={"kilometres": 120})
    assert ok.json()["values"] == {"claim_kes": 4200}
    assert ok.json()["citations"][0]["id"] == "TE-4.1"
    assert client.post("/api/calculators/nope", json={}).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        '{"kilometres": -1}',
        '{"kilometres": NaN}',
        '{"kilometres": 1, "rate": 99}',
        "{}",
    ],
)
def test_calculator_rejects_bad_input(client, body):
    response = client.post(
        "/api/calculators/mileage_claim",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422


def test_calculator_rejects_dates_out_of_range(client):
    body = {"first_day": "9999-12-31", "last_day": "9999-12-31"}
    assert client.post("/api/calculators/count_working_days", json=body).status_code == 422


def test_policies_and_calculators_are_listed(client):
    assert len(client.get("/api/policies").json()) == 5
    assert len(client.get("/api/calculators").json()) == 5


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"llm_provider": "opnai"}, "must be none or one of"),
        ({"llm_provider": "openai", "llm_api_key": "x"}, "Set LLM_MODEL"),
        ({"llm_provider": "openai", "llm_model": "m"}, "needs LLM_API_KEY"),
        ({"llm_provider": "anthropic", "llm_model": "m"}, "needs LLM_API_KEY"),
        ({"llm_provider": "custom", "llm_model": "m"}, "needs LLM_BASE_URL"),
    ],
)
def test_bad_model_settings_fail_at_startup(settings, monkeypatch, tmp_path, changes, message):
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(ValueError, match=message):
        create_app(replace(settings, **changes))


@pytest.mark.parametrize("provider", ["openai", "gemini", "ollama", "anthropic"])
def test_health_names_the_model_but_not_the_key(settings, monkeypatch, provider):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc1234def")
    chosen = replace(settings, llm_provider=provider, llm_model="m", llm_api_key="sk-x")
    body = TestClient(create_app(chosen)).get("/healthz").json()
    assert body == {"status": "ok", "provider": provider, "model": "m", "version": "abc1234"}
    assert "sk-x" not in repr(chosen)
