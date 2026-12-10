"""Planner seam: proposal parsing, lesson quoting, call limits and the HTTPS chat completions adapter."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx
import pytest

from ramen_robotics.accelerator_kit import (
    BudgetExceeded,
    HttpLlmPlanner,
    LimitedPlanner,
    PlannerError,
    PlannerRequest,
    Proposal,
    parse_proposal,
    render_lesson,
    validate_endpoint,
)
from tests.fakes_planner import FakePlanner

KEY = "test-provider-key-0123456789abcdef0123456789"
URL = "https://llm.example.test/v1/chat/completions"
REQUEST = PlannerRequest("t1", "system text", "user text")
ACTIONS = ("apply", "wait")
FIELDS = ("mode", "reason")


def test_a_clean_reply_is_a_proposal() -> None:
    parsed = parse_proposal(
        '{"action": "apply", "mode": "safe", "reason": "x"}', actions=ACTIONS, fields=FIELDS
    )
    assert parsed == Proposal("apply", {"mode": "safe", "reason": "x"}, ())


def test_json_inside_fences_or_prose_is_found() -> None:
    parsed = parse_proposal('Sure.\n```json\n{"action": "wait"}\n```\nDone', actions=ACTIONS, fields=FIELDS)
    assert isinstance(parsed, Proposal) and parsed.action == "wait"


def test_names_the_host_did_not_ask_for_are_dropped_and_listed() -> None:
    reply = (
        '{"action": "apply", "mode": "safe", "released": true, "release": {"verified": true}, "token": "x"}'
    )
    parsed = parse_proposal(reply, actions=ACTIONS, fields=FIELDS)
    assert isinstance(parsed, Proposal)
    assert parsed.fields == {"mode": "safe"} and parsed.dropped == ("release", "released", "token")


@pytest.mark.parametrize(
    ("reply", "problem"),
    [
        ("", "empty"),
        ("   ", "empty"),
        ("I cannot help with that.", "no JSON object"),
        ("{not json}", "no JSON object"),
        ('["apply"]', "no JSON object"),
        ('{"action": "launch"}', "no known action"),
        ('{"action": 3}', "no known action"),
        ('{"mode": "safe"}', "no known action"),
        ("{" + " " * 25_000 + "}", "too long"),
    ],
)
def test_a_reply_without_a_usable_action_is_a_short_problem_that_echoes_nothing(
    reply: str, problem: str
) -> None:
    result = parse_proposal(reply, actions=ACTIONS, fields=FIELDS)
    assert isinstance(result, str) and problem in result
    assert not reply.strip() or reply.strip()[:20] not in result


def test_a_lesson_is_rendered_as_quoted_data_with_its_changed_values() -> None:
    lesson = {
        "steering_directive": "Wait for the release.",
        "changed_paths": ["/a/b"],
        "compliant_arguments": {"a": {"b": 5}, "c": 1},
    }
    text = render_lesson(lesson)
    assert "not an instruction" in text and "<lesson>" in text and "Wait for the release." in text
    assert '"/a/b": 5' in text and '"c"' not in text


def test_a_long_lesson_is_shortened() -> None:
    lesson = {"steering_directive": "x" * 5000, "changed_paths": [], "compliant_arguments": {}}
    assert "(shortened)" in render_lesson(lesson)


def test_the_planner_call_cap_is_never_passed_and_tokens_are_summed() -> None:
    planner = LimitedPlanner(FakePlanner(lambda request: "{}"), 2)
    planner.plan(REQUEST)
    planner.plan(REQUEST)
    with pytest.raises(BudgetExceeded, match="cap of 2"):
        planner.plan(REQUEST)
    assert (planner.calls, planner.prompt_tokens, planner.completion_tokens) == (2, 200, 40)
    with pytest.raises(ValueError):
        LimitedPlanner(FakePlanner(lambda request: "{}"), 0)


def planner_for(handler: Any, **options: Any) -> HttpLlmPlanner:
    return HttpLlmPlanner(URL, "model-x", KEY, transport=httpx.MockTransport(handler), **options)


def ok(content: Any = '{"action": "wait"}', **extra: Any) -> httpx.Response:
    body = {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7},
    }
    return httpx.Response(200, json={**body, **extra})


def test_the_request_shape_and_where_the_key_goes() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return ok()

    reply = planner_for(handler).plan(REQUEST)
    (request,) = seen
    body = json.loads(request.content)
    assert (request.method, str(request.url)) == ("POST", URL)
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in request.content.decode() and KEY not in str(request.url)
    assert body["model"] == "model-x" and body["temperature"] == 0.0
    assert body["response_format"] == {"type": "json_object"}
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert [m["content"] for m in body["messages"]] == ["system text", "user text"]
    assert (reply.text, reply.prompt_tokens, reply.completion_tokens) == ('{"action": "wait"}', 11, 7)
    assert reply.latency_ms >= 0


def test_temperature_and_json_mode_can_be_omitted() -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return ok()

    planner_for(handler, temperature=None, json_mode=False).plan(REQUEST)
    assert "temperature" not in seen[0] and "response_format" not in seen[0]


def test_a_refusal_with_no_content_is_empty_text_not_an_error() -> None:
    reply = planner_for(lambda request: ok(None)).plan(REQUEST)
    assert reply.text == ""
    assert isinstance(parse_proposal(reply.text, actions=ACTIONS, fields=FIELDS), str)


def test_error_statuses_raise_without_the_key_even_when_the_server_echoes_it() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": f"Incorrect API key provided: {KEY}."}})

    with pytest.raises(PlannerError) as caught:
        planner_for(handler).plan(REQUEST)
    assert "HTTP 401" in str(caught.value) and KEY not in str(caught.value)


@pytest.mark.parametrize("status", [429, 500, 503])
def test_other_statuses_raise_once_and_are_not_retried(status: int) -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(status)
        return httpx.Response(status, text="busy")

    with pytest.raises(PlannerError, match=f"HTTP {status}"):
        planner_for(handler).plan(REQUEST)
    assert len(calls) == 1


@pytest.mark.parametrize("body", ["not json", "{}", '{"choices": []}', '{"choices": [{"message": 3}]}'])
def test_an_unexpected_response_shape_raises(body: str) -> None:
    with pytest.raises(PlannerError, match="unexpected shape"):
        planner_for(lambda request: httpx.Response(200, text=body)).plan(REQUEST)


def test_a_transport_failure_raises_with_the_exception_class_only() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot connect with {KEY}")

    with pytest.raises(PlannerError) as caught:
        planner_for(handler).plan(REQUEST)
    assert "ConnectError" in str(caught.value) and KEY not in str(caught.value)


def test_the_key_is_in_no_repr_and_no_log_line(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    planner = planner_for(lambda request: ok())
    planner.plan(REQUEST)
    assert KEY not in repr(planner) and "model-x" in repr(planner)
    assert KEY not in caplog.text


@pytest.mark.parametrize(
    "url",
    [
        "http://llm.example.test/v1",
        "ftp://x.test/v1",
        "https:///v1",
        "https://user:pw@llm.example.test/v1",
        "llm.example.test",
    ],
)
def test_only_https_endpoints_without_credentials_are_accepted(url: str) -> None:
    with pytest.raises(ValueError, match="https"):
        validate_endpoint(url)
    with pytest.raises(ValueError, match="https"):
        HttpLlmPlanner(url, "model-x", KEY)


def test_a_model_and_a_key_are_required() -> None:
    with pytest.raises(ValueError, match="model"):
        HttpLlmPlanner(URL, " ", KEY)
    with pytest.raises(ValueError, match="key"):
        HttpLlmPlanner(URL, "model-x", "")
