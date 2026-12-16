import json
from collections.abc import AsyncGenerator
from typing import Any

from openai import AsyncOpenAI

from ethico.constants import (
    EVALUATION_FOLLOWUP_PROMPT,
    OPENAI_TOOLS,
    READINESS_PROMPT,
    SYSTEM_PROMPT,
    TITLE_GENERATION_PROMPT,
)
from ethico.validator import UnifiedModel

MODEL = "gpt-4o-mini"


async def has_adequate_context(
    client: AsyncOpenAI, history: list[tuple[str, str]]
) -> bool:
    """Check whether user-provided facts are sufficient for ethical evaluation."""
    transcript = "\n".join(
        f"User: {user}\nAssistant: {reply}" for user, reply in history
    )
    response = await client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": READINESS_PROMPT,
            },
            {"role": "user", "content": transcript},
        ],
        temperature=0,
        max_completion_tokens=8,
    )
    return (response.choices[0].message.content or "").strip() == "READY"


async def generate_conversation_title(
    client: AsyncOpenAI, messages: list[dict[str, str]]
) -> str:
    """Summarize the first meaningful exchange into a sidebar title."""
    transcript = "\n".join(
        f"{m['role']}: {m['content'][:500]}"
        for m in messages
        if m["role"] in {"user", "assistant"}
    )[-2500:]
    response = await client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": (TITLE_GENERATION_PROMPT),
            },
            {"role": "user", "content": transcript},
        ],
        temperature=0.2,
        max_completion_tokens=32,
    )
    title = (response.choices[0].message.content or "").split("\n", 1)[0]
    title = title.strip().strip("\"'`").strip()
    if not title or title.upper() == "NONE":
        return ""
    if len(title) > 60:
        title = title[:60].rsplit(" ", 1)[0] or title[:60]
    return title


def create_message_list(history: list[tuple[str, str]]) -> list[dict[str, str]]:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for previous_question, previous_answer in history:
        messages.append({"role": "user", "content": previous_question})
        if previous_answer:
            messages.append({"role": "assistant", "content": previous_answer})
    return messages


def create_followup_message_list(
    history: list[tuple[str, str]],
    dilemma: dict[str, Any] | None,
    evaluation: dict[str, Any],
) -> list[dict[str, str]]:
    messages = create_message_list(history)
    messages[0] = {
        "role": "system",
        "content": EVALUATION_FOLLOWUP_PROMPT.format(
            dilemma=json.dumps(dilemma, ensure_ascii=False),
            evaluation=json.dumps(evaluation, ensure_ascii=False),
        ),
    }
    return messages


async def extract_dilemma(
    client: AsyncOpenAI, messages: list[dict[str, str]]
) -> dict[str, Any]:
    tool = next(t for t in OPENAI_TOOLS if t["function"]["name"] == "extract_dilemma")

    response = await client.chat.completions.create(
        model=MODEL,
        messages=messages,
        tools=[tool],
        tool_choice={
            "type": "function",
            "function": {"name": "extract_dilemma"},
        },
    )

    tool_calls = response.choices[0].message.tool_calls
    if not tool_calls:
        raise ValueError("Failed to extract dilemma.")

    extracted_model = json.loads(tool_calls[0].function.arguments)
    return UnifiedModel.model_validate(extracted_model).model_dump()


async def stream_answer(
    client: AsyncOpenAI, messages: list[dict[str, str]]
) -> AsyncGenerator[str, None]:
    """Yield nonempty response fragments from OpenAI."""
    stream = await client.chat.completions.create(
        model=MODEL, messages=messages, stream=True
    )
    async with stream:
        async for chunk in stream:
            if chunk.choices:
                delta = chunk.choices[0].delta.content
                if delta:
                    yield delta
