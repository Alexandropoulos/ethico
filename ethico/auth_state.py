import json

import httpx
import reflex as rx
from reflex.event import EventSpec
from supabase import AsyncClient
from supabase_auth.errors import AuthApiError, AuthError, AuthSessionMissingError
from supabase_auth.types import Session, User

from .database import create_supabase_client


class AuthState(rx.State):
    email: str = ""
    password: str = ""

    stored_session: str = rx.LocalStorage(
        name="ethico_supabase_session",
        sync=True,
    )
    # User information for the UI
    user_id: str = ""
    user_email: str = ""

    auth_error: str = ""
    auth_loading: bool = False
    auth_checked: bool = False

    @rx.var
    def is_authenticated(self) -> bool:
        return bool(self.user_id and self.stored_session)

    @rx.event
    def set_email(self, value: str) -> None:
        self.email = value

    @rx.event
    def set_password(self, value: str) -> None:
        self.password = value

    # --------------------------
    # Internal helper methods
    # --------------------------

    def _save_session(self, session: Session, user: User | None = None) -> None:
        """Save the latest Supabase session credentials."""
        self.stored_session = json.dumps(
            {
                "access_token": session.access_token,
                "refresh_token": session.refresh_token,
            }
        )

        identity = user if user is not None else session.user
        self.user_id = str(identity.id)
        self.user_email = identity.email or ""

    def _clear_session(self) -> None:
        self.stored_session = ""
        self.user_id = ""
        self.user_email = ""

    def _parse_session(self, stored_session: str) -> dict[str, str]:
        try:
            tokens = json.loads(stored_session)
        except json.JSONDecodeError as exc:
            raise PermissionError("Malformed session credentials.") from exc

        if not isinstance(tokens, dict) or not all(
            isinstance(tokens.get(key), str) and tokens[key]
            for key in ("access_token", "refresh_token")
        ):
            raise PermissionError("Missing session credentials.")

        return tokens

    async def _authenticated_client(self) -> AsyncClient:
        """
        Create a client authenticated as the current user.

        Supabase validates the session and refreshes
        expired access tokens when necessary.
        """
        if not self.stored_session:
            raise PermissionError("Authentication required.")

        tokens = self._parse_session(self.stored_session)

        client = await create_supabase_client()

        response = await client.auth.set_session(
            tokens["access_token"],
            tokens["refresh_token"],
        )

        if not response.session:
            raise PermissionError("Invalid session.")

        # Retrieve verified identity from Supabase.
        user_response = await client.auth.get_user()
        user = user_response.user if user_response else None

        if not user:
            raise PermissionError("User verification failed.")

        # Save rotated tokens, if Supabase refreshed them.
        self._save_session(response.session, user)

        return client

    async def _restore_session(self) -> bool:
        self.auth_checked = False
        self.auth_error = ""
        previous_user = self.user_id
        self.user_id = ""
        self.user_email = ""
        authenticated = False

        try:
            if self.stored_session:
                await self._authenticated_client()
                authenticated = True
        except (PermissionError, AuthSessionMissingError):
            self._clear_session()
            self.auth_error = "Your session is invalid. Please log in again."
        except AuthApiError as exc:
            if exc.code in {
                "bad_jwt",
                "session_not_found",
                "session_expired",
                "refresh_token_not_found",
                "refresh_token_already_used",
                "user_not_found",
                "user_banned",
            }:
                self._clear_session()
                self.auth_error = "Your session is invalid. Please log in again."
            else:
                self.auth_error = "Could not verify your session. Please try again."
        except (AuthError, httpx.RequestError):
            self.auth_error = "Could not verify your session. Please try again."
        finally:
            if previous_user != self.user_id:
                await self._reset_chat_state()
            self.auth_checked = True

        return authenticated

    async def _reset_chat_state(self) -> None:
        """Never carry an in-memory chat across sign-in or sign-out."""
        from .state import State  # Local import avoids circular imports.

        chat_state = await self.get_state(State)
        chat_state._clear_chat()

    # --------------------------
    # Authentication events
    # --------------------------

    @rx.event
    async def sign_up(self) -> EventSpec | None:
        self.auth_error = ""
        self.auth_loading = True

        try:
            client = await create_supabase_client()

            response = await client.auth.sign_up(
                {
                    "email": self.email,
                    "password": self.password,
                }
            )

            if response.session:
                await self._reset_chat_state()
                self._save_session(response.session)
                self.auth_checked = True
                return rx.redirect("/")

            self.auth_error = (
                "Registration submitted. Check your email to confirm your account."
            )

        except AuthApiError:
            self.auth_error = "Registration failed."
        except (AuthError, httpx.RequestError):
            self.auth_error = "Could not complete registration. Please try again."

        finally:
            self.password = ""
            self.auth_loading = False

    @rx.event
    async def sign_in(self) -> EventSpec | None:
        self.auth_error = ""
        self.auth_loading = True

        try:
            client = await create_supabase_client()

            response = await client.auth.sign_in_with_password(
                {
                    "email": self.email,
                    "password": self.password,
                }
            )

            if not response.session:
                self.auth_error = "Login failed."
                return

            await self._reset_chat_state()
            self._save_session(response.session)
            self.auth_checked = True

            return rx.redirect("/")

        except AuthApiError:
            self.auth_error = "Invalid credentials or login failed."
        except (AuthError, httpx.RequestError):
            self.auth_error = "Could not complete login. Please try again."

        finally:
            self.password = ""
            self.auth_loading = False

    @rx.event
    async def restore_session(self) -> None:
        """Restore authentication when a public page loads."""
        await self._restore_session()

    @rx.event
    async def check_auth(self) -> EventSpec | None:
        """Restore authentication or redirect to login."""
        if not await self._restore_session():
            return rx.redirect("/login")

    @rx.event
    async def sign_out(self) -> EventSpec:
        self.auth_error = ""
        saved_session = self.stored_session

        await self._reset_chat_state()
        self._clear_session()
        self.password = ""
        self.auth_checked = True

        try:
            if saved_session:
                tokens = self._parse_session(saved_session)
                client = await create_supabase_client()

                await client.auth.set_session(
                    tokens["access_token"],
                    tokens["refresh_token"],
                )

                await client.auth.sign_out(options={"scope": "local"})

        except (PermissionError, AuthError, httpx.RequestError):
            self.auth_error = (
                "Signed out locally, but server logout could not be confirmed."
            )

        return rx.redirect("/login")
