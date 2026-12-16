from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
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
