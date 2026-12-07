"""The SDK, HTTP and MCP expose the same bounded repeat report."""
import json

import pytest
from fastapi.testclient import TestClient

from optics_framework.common import expose_api, http_guard
from optics_framework.common.runner.flaky_input import analyze_repeat_trace
from optics_framework.optics import Optics


def _trace():
    rows = []
    for index, status in enumerate(("PASS", "FAIL"), 1):
        fields = {"schema_version": 1, "invocation": "run", "kind": "test",
                  "execution_id": str(index), "status": status, "code": None if index == 1 else "E0401"}
        rows.append({**fields, "record": "step", "position": 1,
                     "path": [{"module": "M", "occurrence": 1, "keyword": "Assert Presence", "index": 1}],
                     "before": None, "after": None, "elapsed": 0.1})
        rows.append({**fields, "record": "case", "case": "Probe", "case_key": "probe",
                     "repeat_index": index, "reported": True, "assigned_device": None})
    return "\n".join(map(json.dumps, rows))


def test_repeat_summary_matches_across_sdk_and_authenticated_http(monkeypatch):
    trace = _trace()
    expected = Optics().analyze_repeat_trace(trace)
    assert expected["repeat"] == 2
    case = expected["flaky"][0]
    assert (case["passing_runs"], case["failing_runs"], case["split"]["kind"]) == ([1], [2], "outcome")

    monkeypatch.delenv(http_guard.ENV_API_TOKENS, raising=False)
    monkeypatch.setenv(http_guard.ENV_API_TOKEN, "test-secret")
    client = TestClient(expose_api.app)
    url = "/v1/flake-analysis"
    assert client.post(url, json={"trace_jsonl": trace}).status_code == 401
    headers = {"Authorization": "Bearer test-secret"}
    assert client.post(url, headers=headers, json={"trace_jsonl": trace}).json() == expected
    invalid = client.post(url, headers=headers, json={"trace_jsonl": "sensitive-invalid-input"})
    assert invalid.status_code == 400
    assert "sensitive-invalid-input" not in invalid.text


@pytest.mark.parametrize("trace", ["", "{}", "x" * 1_000_001])
def test_rejects_invalid_trace(trace):
    with pytest.raises(ValueError):
        analyze_repeat_trace(trace)


def test_rejects_mixed_invocations():
    trace = _trace()
    last = json.loads(trace.splitlines()[-1])
    last["invocation"] = "unrelated"
    with pytest.raises(ValueError, match="line 5"):
        analyze_repeat_trace(trace + "\n" + json.dumps(last))


async def test_mcp_full_toolset_analyzes_without_a_session():
    fastmcp = pytest.importorskip("fastmcp")
    from optics_framework.helper.mcp_server import build_server

    async with fastmcp.Client(build_server("full")) as client:
        reply = await client.call_tool("analyze_repeat_trace", {"trace_jsonl": _trace()})
    result = reply.structured_content
    if result is None:
        result = json.loads(reply.content[0].text)
    assert result["flaky"][0]["case"] == "Probe"
