import asyncio
import json
import logging
import os
import tempfile
from contextlib import aclosing
from pathlib import Path

import reflex as rx
from dotenv import load_dotenv
from openai import APIError, AsyncOpenAI

from ethico.auth_state import AuthState
from ethico.constants import EXPLAIN_PROMPT
from ethico.conversation_service import (
    AlreadyEvaluatedError,
    conversation_has_evaluation,
    create_conversation,
    get_conversation_evaluation,
    list_conversations,
    list_messages,
    save_dilemma,
    save_evaluation,
    save_message,
    set_conversation_title,
)
from ethico.evaluator import evaluate_dilemma
from ethico.llm_service import (
    create_message_list,
    extract_dilemma,
    generate_conversation_title,
    has_adequate_context,
    stream_answer,
)

REPEAT_EVALUATION_REPLY = (
    "I can't evaluate this conversation a second time. Each conversation "
    "supports one evaluation, but we can continue discussing the existing "
    "evaluation. To evaluate a different dilemma, start a new conversation."
)
INSUFFICIENT_CONTEXT_REPLY = (
    "I don't have enough information to evaluate this dilemma yet. "
    "Please describe the decision, the available options, who is affected, "
    "and their likely consequences. Then we can proceed with the evaluation."
)
logger = logging.getLogger(__name__)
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
        except Exception:
            logger.exception("Could not load conversations")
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
        except Exception:
            logger.exception("Could not open conversation")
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
        client,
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
            except Exception:
                # A persistence failure must not prevent the explanatory reply.
                logger.exception("Could not save evaluation-request response")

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
            except Exception:
                logger.warning("Rejected unauthenticated chat event", exc_info=True)
                self.error = "Please log in before using the chat."
                return

            is_evaluation = question.lower().strip(" !?.") == "evaluate"
            already_evaluated = is_evaluation and self.evaluated
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key and not already_evaluated:
                self.error = "Set OPENAI_API_KEY and restart the app."
                return

            prior_history = list(self.chat_history) if is_evaluation else []
            self.processing = True
            self.error = ""
            self.question = ""
            self.chat_history.append((question, ""))
            messages = create_message_list(self.chat_history)
            conversation_id = self.conversation_id
            generation = self.chat_generation
        yield

        user_saved = False
        assistant_saved = False
        answer_parts: list[str] = []

        try:
            if is_evaluation:
                # Recheck the database in case this chat was evaluated in another tab.
                if already_evaluated or (
                    conversation_id
                    and await conversation_has_evaluation(supabase, conversation_id)
                ):
                    await self._reply_to_evaluation_request(
                        supabase,
                        conversation_id,
                        question,
                        generation,
                        REPEAT_EVALUATION_REPLY,
                        evaluated=True,
                    )
                    return

                # Avoid a model call when no completed exchange exists yet.
                ready = False
                if any(user.strip() and reply.strip() for user, reply in prior_history):
                    # The judge sees only the actual chat, never the testing/system prompt.
                    async with AsyncOpenAI(api_key=api_key) as checker:
                        ready = await has_adequate_context(checker, prior_history)
                if not ready:
                    await self._reply_to_evaluation_request(
                        supabase,
                        conversation_id,
                        question,
                        generation,
                        INSUFFICIENT_CONTEXT_REPLY,
                    )
                    return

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
                    situation = await extract_dilemma(openai, messages)
                    directory = await asyncio.to_thread(
                        tempfile.mkdtemp, prefix="thufir_"
                    )
                    situation_path = Path(directory) / "situation.json"
                    evaluation_path = Path(directory) / "evaluation.json"
                    situation_json = json.dumps(situation, indent=2)
                    await asyncio.to_thread(
                        situation_path.write_text, situation_json, encoding="utf-8"
                    )

                    await save_dilemma(supabase, conversation_id, situation)

                    await asyncio.to_thread(
                        evaluate_dilemma,
                        str(situation_path),
                        str(evaluation_path),
                    )
                    evaluation = json.loads(
                        await asyncio.to_thread(
                            evaluation_path.read_text, encoding="utf-8"
                        )
                    )

                    await save_evaluation(supabase, conversation_id, evaluation)

                    async with self:
                        if self.chat_generation != generation:
                            return
                        self.dilemma_json = situation_json
                        self.dilemma_panel_open = True
                        self.evaluated = True
                    messages.append(
                        {
                            "role": "system",
                            "content": EXPLAIN_PROMPT.format(
                                evaluation=json.dumps(evaluation, indent=2)
                            ),
                        }
                    )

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

                # Title only conversations that have not yet been named.
                # A generic opener should not become a misleading title.
                async with self:
                    needs_title = self.chat_generation == generation and any(
                        c["id"] == conversation_id and c["title"] == "New conversation"
                        for c in self.conversations
                    )

                if needs_title and question.lower().strip(" !?.") not in {
                    "hi",
                    "hello",
                    "hey",
                    "thanks",
                    "thank you",
                    "γεια",
                    "γειά",
                }:
                    try:
                        title_messages = [
                            *messages,
                            {"role": "assistant", "content": "".join(answer_parts)},
                        ]
                        async with AsyncOpenAI(
                            api_key=api_key, timeout=8.0, max_retries=0
                        ) as title_client:
                            title = await generate_conversation_title(
                                title_client, title_messages
                            )
                        if title:
                            await set_conversation_title(
                                supabase, conversation_id, title
                            )
                            async with self:
                                if self.chat_generation == generation:
                                    self.conversations = [
                                        (
                                            {**c, "title": title}
                                            if c["id"] == conversation_id
                                            and c["title"] == "New conversation"
                                            else c
                                        )
                                        for c in self.conversations
                                    ]
                            yield
                    except Exception:
                        # Naming is optional; it must never fail the chat reply.
                        logger.exception(
                            "Could not generate or save conversation title"
                        )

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
            logger.exception("OpenAI request failed")
            async with self:
                if self.chat_generation == generation:
                    self.error = (
                        "The request failed. Check your API access and try again."
                    )
                    if not user_saved:
                        self.chat_history.pop()
                        self.question = question
        except Exception:
            logger.exception("Chat processing or persistence failed")
            async with self:
                if self.chat_generation == generation:
                    self.error = (
                        "Could not process or save this message. Check the server logs."
                    )
                    if not user_saved:
                        self.chat_history.pop()
                        self.question = question
        finally:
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
                    except Exception:
                        logger.exception("Could not save partial assistant reply")

            async with self:
                if self.chat_generation == generation:
                    self.processing = False
            yield
