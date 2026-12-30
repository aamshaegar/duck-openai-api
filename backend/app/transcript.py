from typing import Any, List, Optional
from .agent_tools import format_tool_call
from .models import ChatMessage
from .errors import UnsupportedFeatureError, BridgeError

def flatten_text_content(content: Any) -> Any:
    """Join OpenAI-style text parts into one string; anything else is returned as is."""
    if isinstance(content, list) and all(
        isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str)
        for part in content
    ):
        return "".join(part["text"] for part in content)
    return content

# How much of an old tool result to keep when a conversation gets too long
SHORTENED_RESULT_CHARS = 300

def describe_message(msg: ChatMessage, tool_names: dict) -> str:
    """One history entry, including any tool calls or tool result."""
    content = msg.content.strip()
    if msg.role == "tool":
        name = tool_names.get(msg.tool_call_id) or msg.name or "tool"
        return f"Output of {name}:\n{content or '(empty)'}"

    label = "User" if msg.role == "user" else "Assistant"
    if msg.name:
        label = f"{label} ({msg.name})"
    calls = [
        format_tool_call(call["function"].get("name", ""), call["function"].get("arguments", ""))
        for call in msg.tool_calls or [] if isinstance(call.get("function"), dict)
    ]
    return f"{label}: " + "\n\n".join(part for part in [content, *calls] if part)

def convert_messages_to_prompt(
    messages: List[ChatMessage],
    max_chars: int = 32000,
    tool_instructions: Optional[str] = None,
    must_call: bool = False
) -> str:
    """
    Serialize a conversation, shortening the oldest tool results if it is too long.
    The result the model has not seen yet (the last one) is always kept whole.
    """
    shortenable = [
        i for i, msg in enumerate(messages[:-1])
        if msg.role == "tool" and isinstance(msg.content, str) and len(msg.content) > SHORTENED_RESULT_CHARS
    ]
    messages = list(messages)
    while True:
        try:
            return _serialize(messages, max_chars, tool_instructions, must_call)
        except BridgeError as exc:
            if exc.code != "context_length_exceeded" or not shortenable:
                raise
            i = shortenable.pop(0)
            messages[i] = messages[i].model_copy(update={
                "content": messages[i].content[:SHORTENED_RESULT_CHARS]
                + "\n[Rest removed to save space. Call the tool again if you need it.]"
            })

def _serialize(
    messages: List[ChatMessage],
    max_chars: int,
    tool_instructions: Optional[str],
    must_call: bool
) -> str:
    """
    Converts OpenAI chat messages (system, developer, user, assistant)
    into a serialized prompt suitable for Duck.ai's single-turn UI input.
    """
    if not messages:
        raise BridgeError("Messages array cannot be empty.", code="invalid_request_error", status_code=400)

    messages = [
        msg.model_copy(update={
            # Assistant messages that only call tools have no content
            "content": "" if msg.content is None and msg.tool_calls else flatten_text_content(msg.content)
        })
        for msg in messages
    ]

    # Validate that all contents are text strings
    for idx, msg in enumerate(messages):
        if not isinstance(msg.content, str):
            raise UnsupportedFeatureError(
                "multimodal_content",
                f"Message at index {idx} has non-string content. Multimodal inputs (images, audio, files) are not supported."
            )

    # Special case: single user message with no history
    if len(messages) == 1 and messages[0].role == "user" and not tool_instructions:
        prompt = messages[0].content.strip()
        if len(prompt) > max_chars:
            raise BridgeError(
                f"Prompt length ({len(prompt)} chars) exceeds maximum allowed limit ({max_chars} chars).",
                code="context_length_exceeded",
                status_code=400
            )
        return prompt

    system_instructions: List[str] = []
    history: List[str] = []
    latest_user_message: str = ""
    tool_names = {
        call.get("id"): (call.get("function") or {}).get("name")
        for msg in messages for call in msg.tool_calls or []
    }

    # Separate system/developer instructions, history turns, and the latest request
    # Note: chronological order is preserved
    for i, msg in enumerate(messages):
        role = msg.role
        content = msg.content.strip()

        if role in ("system", "developer"):
            system_instructions.append(content)
        elif i == len(messages) - 1 and role == "user":
            latest_user_message = content
        else:
            history.append(describe_message(msg, tool_names))

    if tool_instructions:
        return _check_length(_agent_prompt(
            tool_instructions, system_instructions, history, latest_user_message, must_call
        ), max_chars)

    sections: List[str] = []

    if system_instructions:
        sections.append("### SYSTEM INSTRUCTIONS ###\n" + "\n\n".join(system_instructions))

    if history:
        sections.append("### PRIOR CONVERSATION HISTORY ###\n" + "\n\n".join(history))

    if latest_user_message:
        sections.append(f"### CURRENT USER REQUEST ###\n{latest_user_message}")
    elif history:
        # If the last message was not a user message (e.g. ending on assistant or system)
        sections.append("### CURRENT REQUEST ###\nContinue the conversation based on the context above.")

    sections.append(
        "### INSTRUCTION TO ASSISTANT ###\n"
        "Treat the conversation above as prior context. Answer the current user request directly and accurately. "
        "Do not repeat the conversation history or the '###' section labels above. "
        "Format the answer in Markdown: put code in fenced blocks with a language name, "
        "and write links as [title](https://full-url)."
    )

    full_prompt = "\n\n".join(sections)

    return _check_length(full_prompt, max_chars)

def _agent_prompt(
    tool_instructions: str,
    system_instructions: List[str],
    history: List[str],
    request: str,
    must_call: bool
) -> str:
    sections = [tool_instructions]
    if system_instructions:
        sections.append("### PROJECT INSTRUCTIONS ###\n" + "\n\n".join(system_instructions))
    if history:
        sections.append("### CONVERSATION AND ACTIONS SO FAR ###\n" + "\n\n".join(history))
    if request:
        sections.append(f"### USER REQUEST ###\n{request}")

    if must_call:
        closing = "Write the next actions as tool_call blocks."
    elif request:
        closing = (
            "No action has been performed for this request yet. If it involves the project, its files or a "
            "command, write every action you can already decide on as tool_call blocks. Otherwise answer it directly."
        )
    else:
        closing = (
            "The outputs above are new. If the user's latest request is not finished, write every "
            "action you can now decide on as tool_call blocks. If it is finished, say briefly what was done, in Markdown."
        )
    sections.append(f"### YOUR REPLY ###\n{closing}")
    return "\n\n".join(sections)

def _check_length(prompt: str, max_chars: int) -> str:
    if len(prompt) > max_chars:
        raise BridgeError(
            f"Serialized conversation length ({len(prompt)} chars) exceeds maximum allowed limit ({max_chars} chars). "
            f"Consider clearing earlier conversation history.",
            code="context_length_exceeded",
            status_code=400
        )
    return prompt
