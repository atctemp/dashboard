# Testing Center Report (Streamlit)

A private, live version of the exam-time report. Upload a new export any time
and every chart recomputes automatically — no manual rebuild step.

## Folder structure

```
streamlit_app/
├── app.py                        # the Streamlit UI (all report sections)
├── data_processing.py            # pandas aggregation logic (no Streamlit code)
├── auth.py                       # email-allowlist access gate
├── requirements.txt
├── .gitignore
├── README.md
└── .streamlit/
    └── secrets.toml.example      # copy to secrets.toml locally; never commit the real one
```

## 1. Test locally first

```bash
cd streamlit_app
python3 -m venv .venv && source .venv/bin/activate      # optional but recommended
pip install -r requirements.txt

cp .streamlit/secrets.toml.example .streamlit/secrets.toml
# edit .streamlit/secrets.toml: set local_password to anything you like

streamlit run app.py
```

It'll open at `http://localhost:8501`. Since there's no Streamlit Cloud login
locally, you'll see a password prompt instead (using `local_password` from
secrets) — that's expected, and only happens locally.

## 2. Put it on GitHub (private repo)

```bash
cd streamlit_app
git init
git add .
git commit -m "Initial commit"
```

Then on github.com: **New repository** → name it → set it to **Private** →
don't initialize with a README (you already have one) → create.

```bash
git remote add origin https://github.com/<your-username>/<repo-name>.git
git branch -M main
git push -u origin main
```

`secrets.toml` is in `.gitignore`, so it never gets pushed — good, it
shouldn't be. You'll set the real secrets directly in Streamlit Cloud instead
(next step).

## 3. Deploy on Streamlit Community Cloud

1. Go to **share.streamlit.io** and sign in with the GitHub account you used
   above (the one tied to the email you want to keep this restricted to).
2. **New app** → pick your private repo, branch `main`, main file `app.py`.
3. Before (or right after) deploying, open **Settings → Secrets** on the app
   and paste in:
   ```toml
   [access]
   allowed_emails = ["you@example.com"]
   ```
   Use the exact email you'll log into Streamlit Cloud with.
4. Deploy. Streamlit will build the environment from `requirements.txt`
   automatically.

## 4. Restrict who can view it (the important part)

Two layers, stacked:

**Layer 1 — Streamlit Cloud's own sharing control (does the real work):**
On the deployed app, open the **Share** button → **Who can view this app** →
choose **Only specific people** → add your email. Streamlit Cloud then
requires anyone opening the URL to log in (Google or email magic link) as
one of the listed people before the app even starts running for them. This
is the actual access control — a private GitHub repo alone does *not*
restrict who can view the deployed app, only who can see/edit the *code*.

**Layer 2 — the in-app check (`auth.py`, already wired into `app.py`):**
Once someone is logged in via Cloud, `auth.py` reads their email from
`st.user` / `st.experimental_user` and checks it against the
`allowed_emails` list in secrets. If Layer 1 is ever misconfigured or
someone gets forwarded a link, this stops the report from rendering for
anyone not on the list. Belt and suspenders.

So: set your email in **both** places — the Share dialog (Layer 1) and
secrets' `allowed_emails` (Layer 2) — using the same address both times.

## 5. Using it day to day

- Open the app URL, log in with your allowed email.
- Upload the **AIM Exam Times** workbook (one sheet per semester — every sheet
  is combined automatically and the sheet name becomes the semester label; you
  can also select several workbooks at once) and/or the **AIM User Data**
  workbook (list of registered users) using the two pickers at the top.
- Sheets that aren't exam data (e.g. a notes tab) are skipped with a warning.
- Everything below recomputes live. No redeploy needed for new data — just
  upload a new file in the browser each time.
- Uploaded files are **not** saved anywhere by this app; they live only in
  that browser session's memory for as long as the tab is open.

## Notes

- `data_processing.py` has no Streamlit imports at all — it's pure
  pandas, so you can unit-test it or reuse it elsewhere without pulling in
  the UI layer.
- If a future export has renamed/missing columns, the loaders in
  `data_processing.py` raise a clear `ValueError` naming what's missing,
  surfaced as a red `st.error()` banner instead of a stack trace.
- To add more allowed viewers later, just add more emails to the
  `allowed_emails` list in secrets and to the Cloud Share dialog.
