"""Bound and validate externally supplied repeat traces before statistical analysis."""
import json
from collections import Counter
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from optics_framework.common.runner.flaky_runs import summarize_flaky_runs

_MAX_CHARS = 1_000_000
_MAX_ROWS = 5000
_MAX_ATTEMPTS = 100
Name = Annotated[str, Field(min_length=1, max_length=512)]
Identifier = Annotated[str, Field(min_length=1, max_length=128)]
Elapsed = Annotated[float, Field(ge=0, le=86400 * 365, allow_inf_nan=False)]
Positive = Annotated[int, Field(ge=1, le=1_000_000)]
Status = Literal["PASS", "FAIL", "ERROR", "NOT_RUN", "SKIPPED", "RUNNING", "RETRYING"]


class _Row(BaseModel):
    model_config = ConfigDict(strict=True)
    schema_version: Literal[1]
    invocation: Identifier
    record: Literal["case", "step"]
    kind: Name
    execution_id: Identifier | None = None


class _Case(_Row):
    record: Literal["case"]
    execution_id: Identifier
    case: Name
    case_key: Identifier
    repeat_index: Positive | None
    reported: bool
    status: Status
    code: Identifier | None = None
    assigned_device: Name | None = None


class _Observation(BaseModel):
    model_config = ConfigDict(strict=True)
    source_kind: Identifier
    fingerprint: Identifier | None = None
    pending_requests: Annotated[dict[Identifier, Annotated[int, Field(ge=0, le=1_000_000)]], Field(max_length=32)] | None = None


class _Location(BaseModel):
    model_config = ConfigDict(strict=True)
    module: Name
    occurrence: Annotated[int, Field(ge=0, le=1_000_000)]
    keyword: Name
    index: Positive


class _Step(_Row):
    record: Literal["step"]
    execution_id: Identifier
    position: Positive
    path: Annotated[list[_Location], Field(min_length=1, max_length=64)]
    status: Status
    code: Identifier | None = None
    elapsed: Elapsed | None = None
    before: _Observation | None
    after: _Observation | None


def analyze_repeat_trace(trace_jsonl: str) -> dict:
    """Analyze one bounded invocation. Never read paths or retain the caller's raw trace."""
    if not isinstance(trace_jsonl, str) or len(trace_jsonl) > _MAX_CHARS:
        raise ValueError("Trace must be text of at most 1,000,000 characters.")
    lines = trace_jsonl.splitlines()
    if not lines or len(lines) > _MAX_ROWS:
        raise ValueError("Trace must contain between 1 and 5,000 JSONL records.")
    invocation = None
    rows = []
    attempts: Counter = Counter()
    case_ids: set[str] = set()
    positions: set[tuple] = set()
    for n, line in enumerate(lines, 1):
        try:
            raw = json.loads(line)
            header = _Row.model_validate(raw)
            if invocation is None:
                invocation = header.invocation
            if header.invocation != invocation:
                raise ValueError("multiple invocations")
            if header.kind != "test":
                continue
            if header.record == "case":
                case = _Case.model_validate(raw)
                if not case.reported:
                    continue
                if case.repeat_index is None:
                    raise ValueError("reported test must have a repeat index")
                if case.execution_id in case_ids:
                    raise ValueError("duplicate case")
                case_ids.add(case.execution_id)
                attempts[case.case_key] += 1
                if attempts[case.case_key] > _MAX_ATTEMPTS:
                    raise ValueError("too many attempts")
                rows.append(case.model_dump())
            else:
                step = _Step.model_validate(raw)
                position = (step.execution_id, step.position)
                if position in positions:
                    raise ValueError("duplicate step")
                positions.add(position)
                rows.append(step.model_dump())
        except (ValueError, TypeError, RecursionError):
            # Do not echo invalid rows: their labels may contain user data.
            raise ValueError(f"Invalid or unsupported trace record at line {n}.") from None
    return summarize_flaky_runs(rows)
