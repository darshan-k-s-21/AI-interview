from contextlib import asynccontextmanager
import os
from pathlib import Path
import sys

APP_PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(APP_PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_PACKAGE_ROOT))


def _sync_streamlit_secrets() -> None:
    """Expose Streamlit Cloud secrets as environment variables when running under Streamlit."""
    try:
        import streamlit as st

        secrets_dict = dict(st.secrets)
    except Exception:
        return
    for key, value in secrets_dict.items():
        if isinstance(value, (str, int, float, bool)) and key not in os.environ:
            os.environ[key] = str(value)


_sync_streamlit_secrets()

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api.applicant_routes import router as applicant_router
from app.api.interview_routes import router as interview_router
from app.api.report_routes import router as report_router
from app.api.resume_routes import router as resume_router
from app.api.video_routes import router as video_router
from app.config import settings
from app.database.connection import init_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
base_dir = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=base_dir / "static"), name="static")
templates = Jinja2Templates(directory=base_dir / "templates")
app.include_router(applicant_router)
app.include_router(interview_router)
app.include_router(resume_router)
app.include_router(report_router)
app.include_router(video_router)


@app.get("/_stcore/health")
async def streamlit_health() -> PlainTextResponse:
    return PlainTextResponse("ok")


@app.get("/")
async def landing(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/applicant")
async def applicant_page(request: Request):
    return templates.TemplateResponse(request, "applicant.html")


@app.get("/role")
async def role_page(request: Request):
    return templates.TemplateResponse(request, "role.html")


@app.get("/resume")
async def resume_page(request: Request):
    return templates.TemplateResponse(request, "resume.html")


@app.get("/mode")
async def mode_page(request: Request):
    return templates.TemplateResponse(request, "mode.html")


@app.get("/interview/text")
async def text_interview_page(request: Request):
    return templates.TemplateResponse(request, "text_interview.html")


@app.get("/interview/video")
async def video_interview_page(request: Request):
    return templates.TemplateResponse(request, "video_interview.html")


@app.get("/result")
async def result_page(request: Request):
    return templates.TemplateResponse(request, "result.html")
