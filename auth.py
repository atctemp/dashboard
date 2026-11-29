"""
Access control for the Testing Center report.

This is a *defense-in-depth* layer on top of Streamlit Community Cloud's own
sharing restriction (see README.md -- "Restrict who can view the app"). Even
if Cloud's own gate is ever misconfigured, this check stops the app from
rendering for anyone whose logged-in email isn't on the allowlist.

Streamlit Community Cloud sets `st.experimental_user` (newer versions:
`st.user`) once a viewer logs in through Cloud's own auth (Google / email
magic link). Locally, there is no logged-in user, so local runs show a
password fallback instead -- useful for testing before you deploy.
"""

from __future__ import annotations

import streamlit as st


def _get_logged_in_email() -> str | None:
    """Supports both the old and new Streamlit APIs for the Cloud-provided
    viewer identity, since the attribute name changed between versions."""
    user_obj = getattr(st, "user", None) or getattr(st, "experimental_user", None)
    if user_obj is None:
        return None
    email = getattr(user_obj, "email", None)
    return email.lower().strip() if email else None


def require_allowed_email() -> None:
    """Stops the script (via st.stop()) unless the viewer is allowed in.

    Configure the allowlist in Streamlit secrets as:

        [access]
        allowed_emails = ["you@example.com"]
        local_password = "something-only-you-know"   # optional, local use only
    """
    try:
        allowed_emails = [e.lower().strip() for e in st.secrets["access"]["allowed_emails"]]
    except Exception:
        st.error(
            "No `allowed_emails` configured in secrets. Add an [access] section "
            "to `.streamlit/secrets.toml` (locally) or to the app's Secrets panel "
            "(on Streamlit Community Cloud) before this app can run."
        )
        st.stop()

    email = _get_logged_in_email()

    if email is not None:
        # Running on Streamlit Community Cloud with Cloud auth active.
        if email in allowed_emails:
            return
        st.error("This report is restricted. Your account isn't on the access list.")
        st.stop()

    # Running locally (no Cloud auth available) -- fall back to a password
    # check so you can still test the app on your own machine.
    local_password = st.secrets.get("access", {}).get("local_password")
    if not local_password:
        st.warning(
            "Running without Streamlit Cloud auth and no `local_password` is set "
            "in secrets, so this app is unrestricted right now. This is fine for "
            "local testing, but set `local_password` before sharing the URL."
        )
        return

    if st.session_state.get("local_auth_ok"):
        return

    st.title("🔒 Restricted report")
    pw = st.text_input("Password", type="password")
    if st.button("Enter"):
        if pw == local_password:
            st.session_state["local_auth_ok"] = True
            st.rerun()
        else:
            st.error("Incorrect password.")
    st.stop()
