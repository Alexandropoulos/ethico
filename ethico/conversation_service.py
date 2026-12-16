from typing import Any

from supabase import AsyncClient


class AlreadyEvaluatedError(RuntimeError):
    """An evaluation already exists for this conversation."""


async def create_conversation(client: AsyncClient, user_id: str, title: str) -> str:
    response = await (
        client.table("conversations")
        .insert({"user_id": user_id, "title": title or "New conversation"})
        .select("id")
        .execute()
    )
    if not response.data:
        raise RuntimeError("Could not insert a row into conversations.")
    return str(response.data[0]["id"])


async def list_conversations(client: AsyncClient) -> list[dict[str, str]]:
    """Return the user's conversations, newest first."""
    response = await (
        client.table("conversations")
        .select("id, title")
        .order("created_at", desc=True)
        .execute()
    )
    return [
        {"id": str(row["id"]), "title": row["title"]} for row in (response.data or [])
    ]


async def list_messages(
    client: AsyncClient, conversation_id: str
) -> list[dict[str, str]]:
    """Fetch messages in chronological order after confirming the conversation is visible under RLS."""
    conversation = await (
        client.table("conversations")
        .select("id")
        .eq("id", conversation_id)
        .limit(1)
        .execute()
    )
    if not conversation.data:
        raise ValueError("Conversation not found.")

    response = await (
        client.table("messages")
        .select("role, content")
        .eq("conversation_id", conversation_id)
        .order("created_at")
        .execute()
    )
    return response.data or []


async def conversation_has_evaluation(
    client: AsyncClient, conversation_id: str
) -> bool:
    """Check whether this user's conversation has already been evaluated."""
    response = await (
        client.table("conversations")
        .select("evaluation")
        .eq("id", conversation_id)
        .limit(1)
        .execute()
    )
    if not response.data:
        raise ValueError("Conversation not found.")
    return response.data[0]["evaluation"] is not None


async def save_message(
    client: AsyncClient, conversation_id: str, role: str, content: str
) -> str:
    if role not in {"user", "assistant", "system"}:
        raise ValueError("Unsupported message role.")
    response = await (
        client.table("messages")
        .insert({"conversation_id": conversation_id, "role": role, "content": content})
        .select("id")
        .execute()
    )
    if not response.data:
        raise RuntimeError("Could not insert a row into messages.")
    return str(response.data[0]["id"])


async def _update_conversation(
    client: AsyncClient, conversation_id: str, payload: dict[str, Any]
) -> None:
    response = await (
        client.table("conversations")
        .update(payload)
        .eq("id", conversation_id)
        .is_("evaluation", "null")
        .select("id")
        .execute()
    )
    if not response.data:
        # Distinguish a duplicate evaluation from a genuine database failure.
        existing = await (
            client.table("conversations")
            .select("evaluation")
            .eq("id", conversation_id)
            .limit(1)
            .execute()
        )
        if existing.data and existing.data[0]["evaluation"] is not None:
            raise AlreadyEvaluatedError("This conversation has already been evaluated.")
        raise RuntimeError("Could not update the conversation.")


async def set_conversation_title(
    client: AsyncClient, conversation_id: str, title: str
) -> None:
    """Name a user's as-yet untitled conversation without overwriting a rename."""
    response = await (
        client.table("conversations")
        .update({"title": title})
        .eq("id", conversation_id)
        .eq("title", "New conversation")
        .select("id")
        .execute()
    )
    if not response.data:
        raise RuntimeError("Could not update conversation title.")


async def save_dilemma(
    client: AsyncClient, conversation_id: str, dilemma: dict[str, Any]
) -> None:
    """Save a dilemma only if this conversation is not yet evaluated."""
    await _update_conversation(
        client,
        conversation_id,
        {
            "dilemma": dilemma,
        },
    )


async def save_evaluation(
    client: AsyncClient, conversation_id: str, evaluation: dict[str, Any]
) -> None:
    """Save the evaluation directly on its conversation."""
    await _update_conversation(
        client,
        conversation_id,
        {
            "evaluation": evaluation,
        },
    )


async def get_conversation_evaluation(
    client: AsyncClient, conversation_id: str
) -> dict[str, Any]:
    """Retrieve the saved dilemma and evaluation under RLS."""
    response = await (
        client.table("conversations")
        .select("dilemma,evaluation")
        .eq("id", conversation_id)
        .single()
        .execute()
    )
    return response.data or {}
