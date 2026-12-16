import asyncio
import json
import os
from contextlib import aclosing
from typing import Any

import httpx
import reflex as rx
from dotenv import load_dotenv
from openai import APIError, AsyncOpenAI
from postgrest.exceptions import APIError as DatabaseAPIError
from supabase import AsyncClient
from supabase_auth.errors import AuthError

from ethico.auth_state import AuthState
from ethico.constants import (
    EXPLAIN_PROMPT,
    INSUFFICIENT_CONTEXT_REPLY,
    REPEAT_EVALUATION_REPLY,
)
from ethico.conversation_service import (
    AlreadyEvaluatedError,
    create_conversation,
    get_conversation_evaluation,
    list_conversations,
    list_messages,
    save_dilemma,
    save_evaluation,
    save_message,
    set_conversation_title,
)
from ethico.evaluator import evaluate_dilemma_model
from ethico.llm_service import (
    create_followup_message_list,
    create_message_list,
    extract_dilemma,
    generate_conversation_title,
    has_adequate_context,
    stream_answer,
)

load_dotenv()


class State(rx.State):
    question: str = ""
    chat_history: list[tuple[str, str]] = []
    processing: bool = False
    error: str = ""
    dilemma_json: str = ""
    dilemma_panel_open: bool = False
    evaluated: bool = False

    conversation_id: str = ""
    conversations: list[dict[str, str]] = []

    chat_generation: int = 0

    @rx.event
    def set_question(self, value: str):
        self.question = value

    @rx.event
    def toggle_dilemma_panel(self):
        self.dilemma_panel_open = not self.dilemma_panel_open

    def _clear_chat(self):
        """Called by AuthState on login and logout."""
        self.question = ""
        self.chat_history = []
        self.dilemma_json = ""
        self.dilemma_panel_open = False
        self.evaluated = False
        self.processing = False
        self.error = ""
        self.conversation_id = ""
        self.conversations = []
        self.chat_generation += 1

    @rx.event
    async def load_conversations(self):
        """Refresh the sidebar from the current user's conversations."""
        auth = await self.get_state(AuthState)
        try:
            client = await auth._authenticated_client()
            generation = self.chat_generation
            rows = await list_conversations(client)
            if self.chat_generation == generation:
                self.conversations = rows
        except (PermissionError, AuthError, httpx.RequestError, DatabaseAPIError):
            self.error = "Could not load your conversations."

    @rx.event
    async def open_conversation(self, conversation_id: str):
        """Switch chat context to the selected conversation."""
        if self.processing:
            return
        if self.conversation_id == conversation_id:
            return rx.redirect("/")

        auth = await self.get_state(AuthState)
        try:
            client = await auth._authenticated_client()
            generation = self.chat_generation
            rows = await list_messages(client, conversation_id)
            saved = await get_conversation_evaluation(client, conversation_id)
            if self.chat_generation != generation:
                return
        except (
            PermissionError,
            AuthError,
            httpx.RequestError,
            DatabaseAPIError,
            ValueError,
        ):
            self.error = "Could not open this conversation."
            return

        history: list[tuple[str, str]] = []
        for message in rows:
            role, content = message["role"], message["content"]
            if role == "user":
                history.append((content, ""))
            elif role == "assistant" and history:
                question, answer = history[-1]
                history[-1] = (question, answer + content)

        self.chat_history = history
        self.evaluated = saved.get("evaluation") is not None
        dilemma = saved.get("dilemma") if self.evaluated else None
        self.dilemma_json = (
            json.dumps(dilemma, indent=2, ensure_ascii=False)
            if dilemma is not None
            else ""
        )
        self.dilemma_panel_open = bool(self.dilemma_json)
        self.conversation_id = conversation_id
        self.question = ""
        self.error = ""
        self.chat_generation += 1
        return rx.redirect("/")

    @rx.event
    def new_conversation(self):
        """Start a fresh chat without removing the sidebar history."""
        if self.processing:
            return
        self.conversation_id = ""
        self.chat_history = []
        self.dilemma_json = ""
        self.dilemma_panel_open = False
        self.evaluated = False
        self.question = ""
        self.error = ""
        self.chat_generation += 1
        return rx.redirect("/")

    async def _reply_to_evaluation_request(
        self,
        client: AsyncClient,
        conversation_id: str,
        question: str,
        generation: int,
        reply: str,
        evaluated: bool = False,
        user_saved: bool = False,
    ) -> None:
        """Show an evaluation refusal in chat and retain the exchange."""
        async with self:
            if self.chat_generation != generation:
                return
            if evaluated:
                self.evaluated = True
            self.error = ""
            self.question = ""
            if self.chat_history and self.chat_history[-1] == (question, ""):
                self.chat_history[-1] = (question, reply)
            else:
                self.chat_history.append((question, reply))

        if conversation_id:
            try:
                if not user_saved:
                    await save_message(client, conversation_id, "user", question)
                await save_message(client, conversation_id, "assistant", reply)
            except (DatabaseAPIError, httpx.RequestError, RuntimeError):
                async with self:
                    if self.chat_generation == generation:
                        self.error = "Could not save the evaluation-request response."

    async def _evaluation_refusal(
        self,
        api_key: str | None,
        history: list[tuple[str, str]],
        already_evaluated: bool,
    ) -> str | None:
        if already_evaluated:
            return REPEAT_EVALUATION_REPLY
        if not any(user.strip() and reply.strip() for user, reply in history):
            return INSUFFICIENT_CONTEXT_REPLY
        async with AsyncOpenAI(api_key=api_key) as checker:
            if not await has_adequate_context(checker, history):
                return INSUFFICIENT_CONTEXT_REPLY
        return None

    async def _evaluate_dilemma(
        self,
        openai: AsyncOpenAI,
        client: AsyncClient,
        conversation_id: str,
        messages: list[dict[str, str]],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        dilemma = await extract_dilemma(openai, messages)
        await save_dilemma(client, conversation_id, dilemma)
        evaluation = await asyncio.to_thread(evaluate_dilemma_model, dilemma)
        await save_evaluation(client, conversation_id, evaluation)
        return dilemma, evaluation

    async def _name_conversation(
        self,
        client: AsyncClient,
        conversation_id: str,
        generation: int,
        question: str,
        messages: list[dict[str, str]],
        api_key: str | None,
    ) -> None:
        async with self:
            needs_title = self.chat_generation == generation and any(
                c["id"] == conversation_id and c["title"] == "New conversation"
                for c in self.conversations
            )
        if not needs_title or question.lower().strip(" !?.") in {
            "hi",
            "hello",
            "hey",
            "thanks",
            "thank you",
            "γεια",
            "γειά",
        }:
            return
        try:
            async with AsyncOpenAI(
                api_key=api_key, timeout=8.0, max_retries=0
            ) as title_client:
                title = await generate_conversation_title(title_client, messages)
            if not title:
                return
            async with self:
                if self.chat_generation != generation:
                    return
            await set_conversation_title(client, conversation_id, title)
            async with self:
                if self.chat_generation == generation:
                    self.conversations = [
                        {**c, "title": title}
                        if c["id"] == conversation_id
                        and c["title"] == "New conversation"
                        else c
                        for c in self.conversations
                    ]
        except (APIError, DatabaseAPIError, httpx.RequestError, RuntimeError):
            async with self:
                if self.chat_generation == generation:
                    self.error = "The reply was saved, but the conversation title could not be updated."

    @rx.event(background=True)
    async def answer(self):
        async with self:
            question = self.question.strip()
            if not question or self.processing:
                return

            auth = await self.get_state(AuthState)
            try:
                supabase = await auth._authenticated_client()
                user_id = auth.user_id
            except (PermissionError, AuthError, httpx.RequestError):
                self.error = "Please log in before using the chat."
                return

            is_evaluation = question.lower().strip(" !?.") == "evaluate"
            already_evaluated = is_evaluation and self.evaluated
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key and not already_evaluated:
                self.error = "Set OPENAI_API_KEY and restart the app."
                return

            prior_history = list(self.chat_history)
            self.processing = True
            self.error = ""
            self.question = ""
            self.chat_history.append((question, ""))
            history = list(self.chat_history)
            messages = create_message_list(history)
            conversation_id = self.conversation_id
            generation = self.chat_generation
        yield

        user_saved = False
        assistant_saved = False
        answer_parts: list[str] = []

        try:
            # Read the stored evaluation even for ordinary follow-up questions.
            saved = (
                await get_conversation_evaluation(supabase, conversation_id)
                if conversation_id
                else {}
            )
            has_evaluation = saved.get("evaluation") is not None
            if has_evaluation:
                async with self:
                    if self.chat_generation != generation:
                        return
                    self.evaluated = True
                    dilemma = saved.get("dilemma")
                    if dilemma is not None:
                        self.dilemma_json = json.dumps(
                            dilemma, indent=2, ensure_ascii=False
                        )

            if is_evaluation:
                refusal = await self._evaluation_refusal(
                    api_key, prior_history, already_evaluated or has_evaluation
                )
                if refusal:
                    await self._reply_to_evaluation_request(
                        supabase,
                        conversation_id,
                        question,
                        generation,
                        refusal,
                        evaluated=already_evaluated or has_evaluation,
                    )
                    return
            elif has_evaluation:
                messages = create_followup_message_list(
                    history, saved.get("dilemma"), saved["evaluation"]
                )

            if not conversation_id:
                conversation_id = await create_conversation(
                    supabase, user_id, "New conversation"
                )
                async with self:
                    if self.chat_generation != generation:
                        return
                    self.conversation_id = conversation_id
                    self.conversations.insert(
                        0,
                        {
                            "id": conversation_id,
                            "title": "New conversation",
                        },
                    )
                yield

            async with self:
                if self.chat_generation != generation:
                    return

            await save_message(supabase, conversation_id, "user", question)
            user_saved = True

            async with AsyncOpenAI(api_key=api_key) as openai:
                if is_evaluation:
                    dilemma, evaluation = await self._evaluate_dilemma(
                        openai, supabase, conversation_id, messages
                    )
                    dilemma_json = json.dumps(dilemma, indent=2, ensure_ascii=False)

                    async with self:
                        if self.chat_generation != generation:
                            return
                        self.dilemma_json = dilemma_json
                        self.dilemma_panel_open = True
                        self.evaluated = True
                    messages[0] = {
                        "role": "system",
                        "content": EXPLAIN_PROMPT.format(
                            evaluation=json.dumps(evaluation, indent=2)
                        ),
                    }

                async with aclosing(stream_answer(openai, messages)) as stream:
                    async for delta in stream:
                        async with self:
                            if self.chat_generation != generation:
                                return
                            previous = self.chat_history[-1][1]
                            self.chat_history[-1] = (question, previous + delta)
                        answer_parts.append(delta)
                        yield

            async with self:
                if self.chat_generation != generation:
                    return

            if answer_parts:
                await save_message(
                    supabase, conversation_id, "assistant", "".join(answer_parts)
                )
                assistant_saved = True

                await self._name_conversation(
                    supabase,
                    conversation_id,
                    generation,
                    question,
                    [
                        *messages,
                        {"role": "assistant", "content": "".join(answer_parts)},
                    ],
                    api_key,
                )
                yield

        except AlreadyEvaluatedError:
            # Another tab may have completed the evaluation after our initial check.
            await self._reply_to_evaluation_request(
                supabase,
                conversation_id,
                question,
                generation,
                REPEAT_EVALUATION_REPLY,
                evaluated=True,
                user_saved=user_saved,
            )
        except APIError:
            async with self:
                if self.chat_generation == generation:
                    self.error = (
                        "The request failed. Check your API access and try again."
                    )
                    if not user_saved:
                        self.chat_history.pop()
                        self.question = question
        except (
            DatabaseAPIError,
            httpx.RequestError,
            OSError,
            ValueError,
            RuntimeError,
        ):
            async with self:
                if self.chat_generation == generation:
                    self.error = (
                        "Could not process or save this message. Please try again."
                    )
                    if not user_saved:
                        self.chat_history.pop()
                        self.question = question
        finally:
            try:
                if user_saved and answer_parts and not assistant_saved:
                    async with self:
                        same_chat = self.chat_generation == generation
                    if same_chat:
                        try:
                            await save_message(
                                supabase,
                                conversation_id,
                                "assistant",
                                "".join(answer_parts),
                            )
                        except (DatabaseAPIError, httpx.RequestError, RuntimeError):
                            async with self:
                                if self.chat_generation == generation:
                                    self.error = (
                                        "Could not save the partial assistant reply."
                                    )

            finally:
                async with self:
                    if self.chat_generation == generation:
                        self.processing = False
                yield
