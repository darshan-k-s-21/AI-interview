from pathlib import Path

import fitz
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from streamlit.testing.v1 import AppTest

import streamlit_app
from app.database.base import Base
from app.schemas.evaluation_schema import (
    AnswerFeedback,
    CategoryScores,
    EvaluationResult,
)
from app.schemas.resume_schema import ResumeProfile
from app.services.groq_service import GroqService


class _FakeUpload:
    def __init__(self, name: str, data: bytes, content_type: str = "application/pdf") -> None:
        self.name = name
        self._data = data
        self.type = content_type

    def getvalue(self) -> bytes:
        return self._data


def _pdf_bytes() -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "Jane Doe\nPython Developer\nEducation: BSc Computer Science\n"
        "Skills: Python, FastAPI, SQLAlchemy\nProject: API interview platform",
    )
    output = document.tobytes()
    document.close()
    return output


def _profile() -> ResumeProfile:
    return ResumeProfile(
        education=["BSc Computer Science"],
        technical_skills=["REST APIs"],
        programming_languages=["Python"],
        frameworks=["FastAPI"],
        projects=["Interview platform"],
        work_experience=["Backend intern"],
        certifications=[],
        summary="Python backend developer with API experience.",
    )


def _evaluation() -> EvaluationResult:
    return EvaluationResult(
        overall_score=80,
        category_scores=CategoryScores(
            technical_knowledge=24,
            resume_project_understanding=16,
            problem_solving=16,
            communication_clarity=12,
            answer_relevance_completeness=12,
        ),
        strengths=["Strong Python fundamentals"],
        weaknesses=["Discuss edge cases earlier"],
        improvement_suggestions=["Benchmark API endpoints"],
        answer_feedback=[
            AnswerFeedback(
                question="Question 1",
                answer="Sample answer 1",
                feedback="Clear and accurate.",
                score=80,
            )
        ],
        recommended_topics=["Async Python"],
    )


def _setup_isolated_db(monkeypatch, tmp_path: Path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(streamlit_app, "SessionLocal", session_factory)
    monkeypatch.setattr(streamlit_app.settings, "upload_dir", tmp_path)
    return session_factory


def test_streamlit_end_to_end_helpers(monkeypatch, tmp_path: Path) -> None:
    _setup_isolated_db(monkeypatch, tmp_path)
    monkeypatch.setattr(GroqService, "analyze_resume", lambda self, text: _profile())
    monkeypatch.setattr(
        GroqService,
        "generate_question",
        lambda self, name, role, profile, previous, number, count: f"Question {number}",
    )
    monkeypatch.setattr(
        GroqService,
        "generate_followup_question",
        lambda self, name, role, profile, previous, number, count, answer: f"Question {number}",
    )
    monkeypatch.setattr(
        GroqService,
        "generate_final_report",
        lambda self, role, profile, transcript: _evaluation(),
    )

    interview_id = streamlit_app._create_interview("Jane Doe", "Python Developer")
    streamlit_app._upload_and_analyze_resume(
        interview_id, _FakeUpload("resume.pdf", _pdf_bytes())
    )
    streamlit_app._start_text_interview(interview_id)

    for number in range(1, 9):
        completed = streamlit_app._submit_text_answer(
            interview_id, f"Detailed answer {number} covering design choices."
        )
        assert completed is (number == 8)

    streamlit_app._complete_text_interview(interview_id)
    snapshot = streamlit_app._load_interview_snapshot(interview_id)
    assert snapshot is not None
    assert snapshot["status"] == "completed"
    assert snapshot["report"] is not None
    assert snapshot["report"].overall_score == 80

    streamlit_app._delete_interview(interview_id)
    assert streamlit_app._load_interview_snapshot(interview_id) is None
    assert list(tmp_path.glob("*.pdf")) == []


def test_streamlit_app_renders_candidate_form(monkeypatch, tmp_path: Path) -> None:
    _setup_isolated_db(monkeypatch, tmp_path)
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py"))
    at.run()
    assert not at.exception
    assert any("Start Your Mock Interview" in h.value for h in at.header)
