# Prepwise

Prepwise is an AI-powered interview practice web app that prepares candidates
with resume-tailored text and video interviews, then gives them practical
feedback. It is built with FastAPI, SQLAlchemy, Groq, PyMuPDF, HTML, CSS, and
JavaScript.

## Features

- Resume PDF validation and private local storage
- Structured resume analysis with Groq
- Dynamic eight-question text interview
- Rubric-based evaluation and answer-level feedback
- SQLite persistence and complete interview deletion
- Optional Beyond Presence hosted video interview and transcript scoring
- Responsive landing, setup, text/video interview, and report pages

## Setup

1. Create and activate a virtual environment.
2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and set `GROQ_API_KEY`. The default model is
   `openai/gpt-oss-20b`; change `GROQ_MODEL` if your Groq account exposes a
   different supported model.
4. For video mode, also create a Beyond Presence Managed Agent and set
   `BEY_API_KEY` and `BEYOND_PRESENCE_AGENT_ID` in `.env`.
5. Start the application:

   ```bash
   python -m uvicorn app.main:app --app-dir ai_interviewer --reload
   ```

6. Open `http://127.0.0.1:8000`.

## Video configuration

The video page defaults to the documented hosted Managed Agent iframe. It works
without the Growth-only custom LiveKit room API. The app records the recent
conversation IDs before opening the agent, then reads the new completed
conversation transcript and evaluates it with Groq. The hosted agent does not
receive the candidate's resume profile from this app.

The hosted iframe's internal agent name and branding are controlled by Beyond
Presence. To have the video agent identify itself as Priya, update its display
name in Studio and use the Studio's Embed settings. Prepwise labels the
surrounding video experience as Priya but cannot restyle cross-origin iframe
content.

An advanced custom LiveKit option remains available for accounts that can use
`POST /v1/livekit-rooms`. That route sends the target role and extracted resume
profile through the conversation-context API after candidate consent; these
custom room/context APIs require Growth or above. In both paths, the Beyond
Presence API key stays server-side. The transcript is sent to Groq for scoring.
Deleting video interview data here removes local resume and report data; a
Beyond Presence-hosted conversation must be managed separately in that account.

## Streamlit App & Community Cloud Deployment

Run the Streamlit frontend locally:

```bash
streamlit run streamlit_app.py
```

To deploy on **Streamlit Community Cloud** (`share.streamlit.io`):

1. Push this repository to GitHub.
2. Create a new app pointing to `streamlit_app.py` as the main file path.
3. Add your secrets under **App Settings → Secrets**:

```toml
GROQ_API_KEY = "your-groq-api-key"
GROQ_MODEL = "openai/gpt-oss-20b"
# Optional Beyond Presence video mode:
# BEY_API_KEY = "your-beyond-presence-api-key"
# BEYOND_PRESENCE_AGENT_ID = "your-agent-id"
```

## Tests

```bash
pytest -q
```
