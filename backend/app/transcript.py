from typing import Any, List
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

def convert_messages_to_prompt(messages: List[ChatMessage], max_chars: int = 32000) -> str:
    """
    Converts OpenAI chat messages (system, developer, user, assistant)
    into a serialized prompt suitable for Duck.ai's single-turn UI input.
    """
    if not messages:
        raise BridgeError("Messages array cannot be empty.", code="invalid_request_error", status_code=400)

    messages = [
        msg.model_copy(update={"content": flatten_text_content(msg.content)})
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
    if len(messages) == 1 and messages[0].role == "user":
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
            role_label = "User" if role == "user" else "Assistant"
            if msg.name:
                role_label = f"{role_label} ({msg.name})"
            history.append(f"{role_label}: {content}")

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

    if len(full_prompt) > max_chars:
        raise BridgeError(
            f"Serialized conversation length ({len(full_prompt)} chars) exceeds maximum allowed limit ({max_chars} chars). "
            f"Consider clearing earlier conversation history.",
            code="context_length_exceeded",
            status_code=400
        )

    return full_prompt
