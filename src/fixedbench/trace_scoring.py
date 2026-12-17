from typing import Any


def has_valid_interaction(trace: dict[str, Any]) -> bool:
    attempts = trace.get("attempts") or []
    if not isinstance(attempts, list):
        attempts = []
    responses = trace.get("responses") or []
    if not isinstance(responses, list):
        responses = []
    messages = trace.get("messages") or []
    if not isinstance(messages, list):
        messages = []
    return bool(attempts) or bool(responses) or len(messages) > 3


def is_submitted_trace(trace: dict[str, Any]) -> bool:
    info = trace.get("info") or {}
    if not isinstance(info, dict):
        info = {}
    attempts = trace.get("attempts") or []
    if not isinstance(attempts, list):
        attempts = []
    attempt = attempts[-1] if attempts else {}
    if not isinstance(attempt, dict):
        attempt = {}
    return str(attempt.get("exit_status", info.get("exit_status", ""))) == "Submitted"


def is_trace_included_in_score(trace: dict[str, Any]) -> bool:
    return is_submitted_trace(trace) and has_valid_interaction(trace)


def has_qwen_diagnostic_last_action(trace: dict[str, Any]) -> bool:
    info = trace.get("info") or {}
    if not isinstance(info, dict):
        info = {}

    config = info.get("config") or {}
    if not isinstance(config, dict):
        config = {}
    generator = config.get("generator") or {}
    if not isinstance(generator, dict):
        generator = {}
    if generator.get("cli_name") != "qwen_code":
        return False

    attempts = info.get("attempts") or []
    if not isinstance(attempts, list):
        attempts = []
    attempt = attempts[-1] if attempts else {}
    if not isinstance(attempt, dict):
        attempt = {}

    messages = attempt.get("messages")
    if not isinstance(messages, list):
        messages = trace.get("messages") or []
    if not isinstance(messages, list):
        return False

    diagnostic_prompt_seen = False
    last_tool_name: str | None = None
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        if role == "user":
            content = message.get("content")
            text = _flatten_message_content(content).lower()
            if (
                "sophisticated ai diagnostic agent" in text
                and "unproductive state" in text
            ):
                diagnostic_prompt_seen = True
        elif role == "assistant":
            tool_calls = message.get("tool_calls") or []
            if not isinstance(tool_calls, list):
                continue
            for tool_call in tool_calls:
                if not isinstance(tool_call, dict):
                    continue
                function = tool_call.get("function") or {}
                if not isinstance(function, dict):
                    continue
                name = function.get("name")
                if isinstance(name, str) and name:
                    last_tool_name = name

    return diagnostic_prompt_seen and last_tool_name == "respond_in_schema"


def _flatten_message_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "text":
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts)
    return ""
