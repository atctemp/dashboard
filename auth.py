"""
Password gate for the Testing Center report.

Set the password in Streamlit secrets (never in the code or on GitHub):

    [access]
    password = "a-long-passphrase-only-you-and-your-manager-know"

Anyone opening the app sees only a password box until they enter it.
The check runs on the server, so it can't be skipped from the browser.

Note: this is a lightweight, temporary gate. Failed attempts lock a browser
session out for a minute, but someone can open a fresh session to try again,
so use a long passphrase rather than a short word.
"""

from __future__ import annotations

import hmac
import time

import streamlit as st

MAX_ATTEMPTS = 5
LOCKOUT_SECONDS = 60


def require_password() -> None:
    """Stops the script (st.stop) unless the correct password has been entered."""
    try:
        expected = str(st.secrets["access"]["password"])
    except Exception:
        expected = ""

    if not expected:
        # Fail closed: with no password configured, nobody gets in.
        st.error(
            "No password is configured, so this app is locked. Add an [access] "
            "section with a `password` to `.streamlit/secrets.toml` (locally) or to "
            "the app's Secrets panel (on Streamlit Community Cloud)."
        )
        st.stop()

    if st.session_state.get("auth_ok"):
        return

    now = time.time()
    locked_until = st.session_state.get("locked_until", 0)
    if now < locked_until:
        st.error(f"Too many incorrect attempts. Try again in {int(locked_until - now) + 1} seconds.")
        st.stop()

    st.title("🔒 Restricted report")
    with st.form("login_form"):
        entered = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Enter")

    if submitted:
        # compare_digest avoids leaking information through timing differences
        if hmac.compare_digest(entered.encode("utf-8"), expected.encode("utf-8")):
            st.session_state["auth_ok"] = True
            st.session_state["fails"] = 0
            st.rerun()
        else:
            fails = st.session_state.get("fails", 0) + 1
            if fails >= MAX_ATTEMPTS:
                st.session_state["locked_until"] = time.time() + LOCKOUT_SECONDS
                fails = 0
            st.session_state["fails"] = fails
            st.error("Incorrect password.")

    st.stop()


def logout_button() -> None:
    """Small sidebar button so the session can be closed on a shared computer."""
    if st.sidebar.button("Log out"):
        st.session_state["auth_ok"] = False
        st.rerun()
