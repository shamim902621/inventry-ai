from app.services.conversation_store import (
    MAX_CONTEXT_MESSAGE_CHARS,
    _trim_context_message,
)


def test_long_conversation_messages_are_bounded_but_keep_context_edges() -> None:
    content = f"{'begin ' * 500}relevant ending"

    trimmed = _trim_context_message(content)

    assert len(trimmed) <= MAX_CONTEXT_MESSAGE_CHARS
    assert trimmed.startswith("begin")
    assert "shortened" in trimmed
    assert trimmed.endswith("relevant ending")
