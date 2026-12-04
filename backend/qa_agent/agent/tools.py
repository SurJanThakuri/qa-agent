"""Tool definitions the LLM uses to act and report."""

from __future__ import annotations

from typing import Any

from qa_agent.drivers.base import ACTION_TYPES
from qa_agent.reporting.findings import CATEGORIES

PERFORM_ACTION: dict[str, Any] = {
    "name": "perform_action",
    "description": (
        "Perform exactly one UI action. Fields used per type: tap(element_id | x,y, repeat), "
        "type(element_id, text, submit), clear(element_id), scroll/swipe(direction, element_id?), "
        "long_press(element_id), back, wait(ms | until_stable), navigate(url) [web], refresh [web], "
        "rotate(orientation) [mobile], background_app(seconds) [mobile], set_network(mode), done(reason)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": ACTION_TYPES},
                    "element_id": {"type": "string"},
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "repeat": {"type": "integer", "minimum": 1, "maximum": 10},
                    "text": {"type": "string"},
                    "submit": {"type": "boolean"},
                    "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
                    "url": {"type": "string"},
                    "ms": {"type": "integer"},
                    "until_stable": {"type": "boolean"},
                    "orientation": {"type": "string", "enum": ["portrait", "landscape", "toggle"]},
                    "seconds": {"type": "number"},
                    "mode": {"type": "string", "enum": ["offline", "slow", "online"]},
                    "reason": {"type": "string"},
                },
                "required": ["type"],
            },
            "reasoning": {"type": "string", "description": "One short sentence: why this action."},
        },
        "required": ["action", "reasoning"],
    },
}

REPORT_FINDING: dict[str, Any] = {
    "name": "report_finding",
    "description": "Report a bug you observed on the current screen (with concrete evidence).",
    "input_schema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Short, specific bug title."},
            "severity": {"type": "string", "enum": ["critical", "major", "minor", "trivial"]},
            "category": {"type": "string", "enum": list(CATEGORIES)},
            "description": {"type": "string"},
            "expected": {"type": "string"},
            "actual": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "element_id": {"type": "string", "description": "Element the bug is about, if any."},
        },
        "required": ["title", "severity", "category", "description", "expected", "actual", "confidence"],
    },
}

MARK_STEP_RESULT: dict[str, Any] = {
    "name": "mark_step_result",
    "description": "Scripted mode: record the result of checklist item N (a step or an expectation).",
    "input_schema": {
        "type": "object",
        "properties": {
            "step_index": {"type": "integer", "description": "1-based checklist number."},
            "status": {"type": "string", "enum": ["passed", "failed", "blocked", "error"]},
            "evidence": {"type": "string"},
        },
        "required": ["step_index", "status", "evidence"],
    },
}

FINISH: dict[str, Any] = {
    "name": "finish",
    "description": "End the session with a short summary of what was covered and found.",
    "input_schema": {
        "type": "object",
        "properties": {"summary": {"type": "string"}},
        "required": ["summary"],
    },
}


def tools_for(mode: str) -> list[dict[str, Any]]:
    if mode == "scripted":
        return [PERFORM_ACTION, MARK_STEP_RESULT, REPORT_FINDING, FINISH]
    return [PERFORM_ACTION, REPORT_FINDING, FINISH]
