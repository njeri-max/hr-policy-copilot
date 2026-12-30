"""The AI engine, driven through both real SDKs against a local fake transport.

Every behaviour is tested once per API format, so no vendor gets a weaker check.
"""

import json
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import anthropic
import httpx2
import openai
import pytest

from app.assistant import AIEngine, Assistant
from app.gaps import GapLog
from app.models import AnthropicModel, OpenAICompatibleModel
from app.rag import LexicalRetriever


def call(name, arguments):
    return SimpleNamespace(name=name, arguments=arguments)


def submit(answer, citations, status="answered"):
    return call("submit_answer", {"status": status, "answer": answer, "citations": citations})


NOT_COVERED = submit("", [], "not_covered")
SEARCH = call("search_policy", {"query": "carry over leave"})


class FakeOpenAI:
    def model(self):
        client = openai.DefaultHttpxClient(transport=httpx2.MockTransport(self))
        return OpenAICompatibleModel("m", "https://llm.test/v1", "test", client)

    def body(self, reply, stop):
        message = {"role": "assistant", "content": reply if isinstance(reply, str) else None}
        if not isinstance(reply, str):
            arguments = reply.arguments
            if not isinstance(arguments, str):
                arguments = json.dumps(arguments)
            function = {"name": reply.name, "arguments": arguments}
            message["tool_calls"] = [{"id": "c1", "type": "function", "function": function}]
        choice = {"index": 0, "message": message, "finish_reason": stop or "stop"}
        return {"id": "1", "object": "chat.completion", "created": 1, "model": "m"} | {
            "choices": [choice]
        }

    @staticmethod
    def last_result(request):
        message = request["messages"][-1]
        return message.get("tool_call_id"), message["content"]

    @staticmethod
    def prompt(request):
        return request["messages"][1]["content"]


class FakeAnthropic:
    def model(self):
        client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(self))
        return AnthropicModel("claude-opus-5-6", "test", client)

    def body(self, reply, stop):
        if isinstance(reply, str):
            content = [{"type": "text", "text": reply}]
        else:
            block = {"type": "tool_use", "id": "c1", "name": reply.name, "input": reply.arguments}
            content = [block]
        done = "end_turn" if isinstance(reply, str) else "tool_use"
        return {
            "id": "1",
            "type": "message",
            "role": "assistant",
            "model": "m",
            "content": content,
            "stop_reason": stop or done,
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }

    @staticmethod
    def last_result(request):
        content = request["messages"][-1]["content"]
        if isinstance(content, str):
            return None, content
        return content[0]["tool_use_id"], content[0]["content"]

    @staticmethod
    def prompt(request):
        return request["messages"][0]["content"]


class Script:
    """Plays scripted replies: a call, plain text, an HTTP status, or an early stop."""

    def __init__(self, vendor, replies):
        self.vendor, self.replies, self.requests = vendor, list(replies), []
        vendor.__class__.__call__ = lambda _, request: self.reply(request)

    def reply(self, request):
        self.requests.append(json.loads(request.content))
        reply = self.replies.pop(0)
        if isinstance(reply, int):
            return httpx2.Response(reply, json={"error": {"message": "no"}})
        reply, stop = reply if isinstance(reply, tuple) else (reply, None)
        return httpx2.Response(200, json=self.vendor.body(reply, stop))


@pytest.fixture(params=[FakeOpenAI, FakeAnthropic], ids=["openai", "anthropic"])
def vendor(request):
    return request.param()


@pytest.fixture
def run(policies, settings, vendor):
    def _run(question, *replies, earlier=None, **changes):
        script = Script(vendor, replies)
        retriever = LexicalRetriever(policies.clauses.values())
        engine = AIEngine(policies, retriever, vendor.model(), today=lambda: date(2026, 6, 30))
        gaps = GapLog(settings.gap_db)
        chosen = replace(settings, **changes)
        answer = Assistant(chosen, policies, gaps, retriever, engine).ask(question, earlier)
        assert not script.replies, "not every scripted reply was used"
        return answer, script.requests, gaps.report()

    return _run


GOOD = submit("You can carry over up to 5 days.", ["LV-2.3"])


def test_answers_from_the_clauses_given(run, vendor):
    answer, requests, gaps = run("Can I carry over unused leave?", GOOD)
    assert (answer.status, answer.engine) == ("answered", "ai")
    assert answer.citations[0].text.startswith("Up to 5 unused days")
    assert gaps == []
    assert "LV-2.3" in vendor.prompt(requests[0])
    assert "2026-06-30" in vendor.prompt(requests[0])


def test_searches_again(run, vendor):
    question = "What about December's days?"
    answer, requests, _ = run(question, SEARCH, GOOD)
    assert "LV-2.3" not in vendor.prompt(requests[0])
    id, content = vendor.last_result(requests[1])
    assert id == "c1"
    assert "LV-2.3" in content
    assert answer.engine == "ai"


def test_uses_a_calculator(run):
    arguments = {"start_date": "2020-01-01", "as_of": "2026-06-30", "days_taken": 4}
    answer, _, _ = run(
        "I have taken 4 days, what is left?",
        call("annual_leave_balance", arguments),
        submit("You have 6.5 days left.", ["LV-2.2"]),
    )
    assert answer.calculations[0].tool == "annual_leave_balance"


@pytest.mark.parametrize(
    "bad", [call("mileage_claim", {"kilometres": -3}), call("fly_to_moon", {})]
)
def test_tool_errors_go_back_to_the_model(run, vendor, bad):
    answer, requests, _ = run("Mileage?", bad, NOT_COVERED)
    assert answer.calculations == []
    assert "LV-" not in vendor.last_result(requests[1])[1]


@pytest.mark.parametrize(
    "bad",
    [
        submit("You can carry over up to 9 days.", ["LV-2.3"]),  # invented number
        submit("You can carry over up to 5 days.", ["LV-9.9"]),  # invented clause
        submit("You can carry over up to 5 days.", ["CC-4.1"]),  # real clause, never looked up
        submit("You can carry over up to 5 days.", []),
        call("submit_answer", {"answer": "5 days"}),  # wrong shape
        "You can carry over up to 5 days.",  # did not use the tool
    ],
)
def test_unusable_draft_is_corrected_or_dropped(run, vendor, bad):
    answer, requests, _ = run("Can I carry over unused leave?", bad, GOOD)
    assert answer.engine == "ai"
    assert len(vendor.last_result(requests[1])[1]) > 10

    answer, _, gaps = run("Can I carry over unused leave?", bad, bad, bad)
    assert answer.engine == "offline"
    assert gaps == []


def test_prose_is_asked_for_again_as_json(run, vendor):
    draft = GOOD.arguments
    answer, requests, _ = run(
        "Can I carry over leave?", "It is 5 days (LV-2.3).", json.dumps(draft)
    )
    assert (answer.engine, answer.text) == ("ai", draft["answer"])
    assert "json_schema" not in json.dumps(requests[0])
    assert "json_schema" in json.dumps(requests[1])

    invented = json.dumps(draft | {"answer": "You can carry over up to 9 days."})
    answer, _, _ = run("Can I carry over leave?", "It is 9 days.", invented, invented)
    assert answer.engine == "offline"


def test_not_covered_is_handed_over_and_logged(run):
    answer, _, gaps = run("Do we have a pension?", NOT_COVERED)
    assert (answer.status, answer.engine) == ("handed_over", "ai")
    assert gaps[0]["question"] == "Do we have a pension?"


@pytest.mark.parametrize("failure", [401, 429, 503])
def test_outage_falls_back_to_quoting_and_is_not_a_gap(run, failure):
    answer, _, _ = run("How long is maternity leave?", failure)
    assert (answer.status, answer.engine) == ("answered", "offline")
    assert run("Is there a pension?", failure)[2] == []


def test_early_stop_never_runs_its_tool_calls(run, vendor):
    stop = "length" if isinstance(vendor, FakeOpenAI) else "max_tokens"
    answer, requests, _ = run("How long is maternity leave?", (GOOD, stop))
    assert (answer.engine, len(requests)) == ("offline", 1)


def test_stops_after_too_many_calls(run):
    answer, requests, _ = run("How long is maternity leave?", *[SEARCH] * 6)
    assert len(requests) == 6
    assert answer.engine == "offline"


def test_daily_limit_switches_to_quoting(run):
    answer, requests, gaps = run("How long is maternity leave?", daily_ai_limit=0)
    assert (answer.engine, requests, gaps) == ("offline", [], [])


def test_sensitive_text_never_reaches_the_model(run, vendor):
    answer, requests, gaps = run("My manager is harassing me")
    assert (answer.engine, requests, gaps) == ("rules", [], [])

    earlier = ["My manager is harassing me", "How much leave do I get?"]
    _, requests, _ = run("And carry over?", NOT_COVERED, earlier=earlier)
    assert "How much leave" in vendor.prompt(requests[0])
    assert "harassing" not in vendor.prompt(requests[0])


def test_invalid_json_arguments_are_reported(policies, settings):
    vendor = FakeOpenAI()
    script = Script(vendor, [call("search_policy", '{"query": '), NOT_COVERED])
    retriever = LexicalRetriever(policies.clauses.values())
    AIEngine(policies, retriever, vendor.model()).answer("Pension?", [])
    assert "not a valid JSON" in vendor.last_result(script.requests[1])[1]
