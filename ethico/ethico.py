import reflex as rx

from ethico.auth_state import AuthState
from ethico.pages.about import about
from ethico.pages.dilemmas import dilemmas
from ethico.pages.index import index
from ethico.pages.login import login

app = rx.App()

app.add_page(
    index,
    title="THUFIR",
    on_load=AuthState.restore_session,
)
app.add_page(
    login,
    title="Log in",
    on_load=AuthState.restore_session,
)
app.add_page(
    about,
    title="About THUFIR",
    on_load=AuthState.restore_session,
)
app.add_page(
    dilemmas,
    title="Dilemmas",
    on_load=AuthState.check_auth,
)
