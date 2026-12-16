# Prepwise — AI Interview Practice

Prepwise is a resume-aware interview practice web app with Groq-powered text
interviews, rubric-based evaluation, private SQLite persistence, responsive
pages, secure PDF handling, and an optional Beyond Presence managed-agent
iframe integration with a clear text fallback.

## Core workflow

1. Collect the applicant's name and target role.
2. Upload a PDF resume and analyze it automatically.
3. Select text or video mode without an extra confirmation step.
4. Complete an eight-question interview.
5. Generate a validated 100-point report.
6. Allow the applicant to delete interview data.

## Scoring

- Technical knowledge: 30
- Resume and project understanding: 20
- Problem solving: 20
- Communication and clarity: 15
- Answer relevance and completeness: 15

The overall score must equal the sum of category scores.

## Constraints

- FastAPI, SQLAlchemy, Pydantic, Groq, PyMuPDF, SQLite, HTML, CSS, and JavaScript.
- API keys remain server-side.
- Resume files remain private.
- Resume and answer content is treated as untrusted input.
- The text interview works without Beyond Presence credentials.
