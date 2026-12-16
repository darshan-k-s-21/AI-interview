import fitz
import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.interview import Interview
from app.models.message import Message
from app.schemas.evaluation_schema import (
    AnswerFeedback,
    CategoryScores,
    EvaluationResult,
)
from app.schemas.resume_schema import ResumeProfile
from app.services.groq_service import GroqService
from app.prompts.resume_prompt import RESUME_ANALYSIS_PROMPT
from app.services.video_service import VideoRoom, VideoTranscriptMessage, VideoService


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


def _evaluation() -> EvaluationResult:
    return EvaluationResult(
        overall_score=75,
        category_scores=CategoryScores(
            technical_knowledge=22,
            resume_project_understanding=15,
            problem_solving=15,
            communication_clarity=12,
            answer_relevance_completeness=11,
        ),
        strengths=["Clear technical explanations"],
        weaknesses=["Add more design trade-offs"],
        improvement_suggestions=["Practice system design"],
        answer_feedback=[
            AnswerFeedback(
                question="Describe your project.",
                answer="I built an API.",
                feedback="Add architecture and outcomes.",
                score=65,
            )
        ],
        recommended_topics=["REST API design"],
    )


def test_complete_text_interview_flow(client: TestClient, monkeypatch) -> None:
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

    applicant = client.post(
        "/api/v1/applicants",
        json={"full_name": "Jane Doe", "job_role": "Python Developer"},
    )
    assert applicant.status_code == 201

    interview = client.post(
        "/api/v1/interviews",
        json={"applicant_id": applicant.json()["id"], "mode": "text"},
    )
    assert interview.status_code == 201
    interview_id = interview.json()["id"]

    resume = client.post(
        f"/api/v1/interviews/{interview_id}/resume",
        files={"upload": ("resume.pdf", _pdf_bytes(), "application/pdf")},
    )
    assert resume.status_code == 200
    assert resume.json()["profile"]["programming_languages"] == ["Python"]

    start = client.post(f"/api/v1/interviews/{interview_id}/start")
    assert start.status_code == 200
    assert start.json()["message"]["content"] == "Question 1"

    for number in range(1, 9):
        answer = client.post(
            f"/api/v1/interviews/{interview_id}/answer",
            json={"answer": f"Detailed answer {number} about APIs and project decisions."},
        )
        assert answer.status_code == 200
        if number < 8:
            assert answer.json()["message"]["content"] == f"Question {number + 1}"
        else:
            assert answer.json()["completed"] is True

    complete = client.post(f"/api/v1/interviews/{interview_id}/complete")
    assert complete.status_code == 200
    report = client.get(f"/api/v1/interviews/{interview_id}/report")
    assert report.status_code == 200
    assert report.json()["overall_score"] == 75
    assert sum(report.json()["category_scores"].values()) == 75


def test_answer_is_visible_before_followup_generation(
    client: TestClient, db_session, monkeypatch
) -> None:
    monkeypatch.setattr(GroqService, "analyze_resume", lambda self, text: _profile())
    monkeypatch.setattr(
        GroqService,
        "generate_question",
        lambda self, name, role, profile, previous, number, count: "Question 1",
    )

    def assert_answer_visible(self, db, interview, profile, question_number):
        if question_number == 1:
            return "Question 1"
        answer = db.scalar(
            select(Message.content).where(
                Message.interview_id == interview.id,
                Message.role == "applicant",
            )
        )
        assert answer == "My answer is visible."
        return "Question 2"

    monkeypatch.setattr(
        "app.services.question_service.QuestionService.generate",
        assert_answer_visible,
    )

    applicant = client.post(
        "/api/v1/applicants",
        json={"full_name": "Jane Doe", "job_role": "Python Developer"},
    )
    interview = client.post(
        "/api/v1/interviews",
        json={"applicant_id": applicant.json()["id"], "mode": "text"},
    )
    interview_id = interview.json()["id"]
    client.post(
        f"/api/v1/interviews/{interview_id}/resume",
        files={"upload": ("resume.pdf", _pdf_bytes(), "application/pdf")},
    )
    client.post(f"/api/v1/interviews/{interview_id}/start")
    response = client.post(
        f"/api/v1/interviews/{interview_id}/answer",
        json={"answer": "My answer is visible."},
    )
    assert response.status_code == 200
    assert response.json()["message"]["content"] == "Question 2"


def test_rejects_invalid_resume(client: TestClient) -> None:
    applicant = client.post(
        "/api/v1/applicants",
        json={"full_name": "Jane Doe", "job_role": "Data Analyst"},
    )
    interview = client.post(
        "/api/v1/interviews",
        json={"applicant_id": applicant.json()["id"], "mode": "text"},
    )
    response = client.post(
        f"/api/v1/interviews/{interview.json()['id']}/resume",
        files={"upload": ("resume.txt", b"not a pdf", "text/plain")},
    )
    assert response.status_code == 400


def test_video_configuration_is_explicitly_disabled(
    client: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr("app.services.video_service.settings.beyond_presence_api_key", "")
    monkeypatch.setattr("app.services.video_service.settings.beyond_presence_agent_id", "")
    response = client.get("/api/v1/video/configuration")
    assert response.status_code == 200
    assert response.json()["enabled"] is False


def test_video_configuration_uses_priya_brand_when_enabled(
    client: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(
        "app.services.video_service.settings.beyond_presence_api_key", "configured"
    )
    monkeypatch.setattr("app.services.video_service.settings.beyond_presence_agent_id", "agent-id")

    response = client.get("/api/v1/video/configuration")

    assert response.status_code == 200
    assert response.json()["enabled"] is True
    assert response.json()["message"] == "Priya is ready for your video interview."


def test_landing_page_has_practice_ctas_and_product_sections(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "Prepwise" in response.text
    assert "Show up ready." in response.text
    assert 'href="/applicant"' in response.text
    assert 'id="features"' in response.text
    assert 'id="how-it-works"' in response.text


def test_setup_pages_show_current_guided_step_and_product_brand(client: TestClient) -> None:
    for path, current_step in (
        ("/applicant", "Your name"),
        ("/role", "Target role"),
        ("/resume", "Resume"),
        ("/mode", "Interview"),
    ):
        response = client.get(path)

        assert response.status_code == 200
        assert "Prepwise" in response.text
        assert 'aria-current="step"' in response.text
        assert current_step in response.text


def test_resume_upload_continues_straight_to_interview_choice(client: TestClient) -> None:
    response = client.get("/resume")

    assert response.status_code == 200
    assert "Upload and continue" in response.text
    assert "Analyze resume" not in response.text
    assert "Continue to interview mode" not in response.text
    upload_request = response.text.index("await apiRequest(`/api/v1/interviews/${interviewId}/resume`")
    mode_redirect = response.text.index('window.location.href = "/mode";')
    assert mode_redirect > upload_request


def test_text_interview_page_identifies_priya_and_shows_chat_typing_state(
    client: TestClient,
) -> None:
    response = client.get("/interview/text")

    assert response.status_code == 200
    assert '<section class="chat-panel" aria-label="Chat with Priya">' in response.text
    assert '<h2>Priya</h2>' in response.text
    assert 'id="chat-loading"' in response.text
    assert 'aria-label="Priya is typing"' in response.text
    assert 'placeholder="Message Priya…"' in response.text


def test_video_interview_uses_prepwise_and_priya_labels(client: TestClient) -> None:
    response = client.get("/interview/video")
    script = client.get("/static/js/video_interview.js")

    assert response.status_code == 200
    assert "Meet Priya" in response.text
    assert "Start video interview with Priya" in response.text
    assert script.status_code == 200
    assert 'frame.title = "Priya, AI video interviewer"' in script.text
    assert "Start video interview with Adian" not in response.text


def test_video_room_uses_server_credentials_and_changes_interview_state(
    client: TestClient, db_session, monkeypatch
) -> None:
    applicant = client.post(
        "/api/v1/applicants",
        json={"full_name": "Jane Doe", "job_role": "Python Developer"},
    )
    interview = client.post(
        "/api/v1/interviews",
        json={"applicant_id": applicant.json()["id"], "mode": "video"},
    )
    row = db_session.get(Interview, interview.json()["id"])
    row.applicant.resume_profile = _profile().model_dump_json()
    db_session.commit()
    monkeypatch.setattr(
        VideoService,
        "create_livekit_room",
        staticmethod(lambda name, interview_id: VideoRoom(
            "conversation-1", "wss://livekit.example", "short-lived-token"
        )),
    )

    response = client.post(
        f"/api/v1/interviews/{row.id}/video-session",
        json={"profile_consent": True},
    )

    assert response.status_code == 200
    assert response.json()["conversation_id"] == "conversation-1"
    assert response.json()["livekit_token"] == "short-lived-token"
    assert row.status == "in_progress"


def test_video_transcript_is_evaluated_and_saved(
    client: TestClient, db_session, monkeypatch
) -> None:
    applicant = client.post(
        "/api/v1/applicants",
        json={"full_name": "Jane Doe", "job_role": "Python Developer"},
    )
    interview = client.post(
        "/api/v1/interviews",
        json={"applicant_id": applicant.json()["id"], "mode": "video"},
    )
    row = db_session.get(Interview, interview.json()["id"])
    row.applicant.resume_profile = _profile().model_dump_json()
    row.status = "in_progress"
    db_session.commit()
    monkeypatch.setattr(
        VideoService,
        "get_transcript",
        staticmethod(lambda conversation_id, interview_id: [
            VideoTranscriptMessage("ai", "Tell me about your project."),
            VideoTranscriptMessage("user", "I built an API with FastAPI."),
        ]),
    )
    monkeypatch.setattr(
        GroqService,
        "generate_final_report",
        lambda self, role, profile, transcript: _evaluation(),
    )

    response = client.post(
        f"/api/v1/interviews/{row.id}/video-complete",
        json={"conversation_id": "conversation-1"},
    )

    assert response.status_code == 200
    assert row.status == "completed"
    report = client.get(f"/api/v1/interviews/{row.id}/report")
    assert report.status_code == 200
    assert report.json()["overall_score"] == 75


def test_video_session_explains_missing_provider_credentials(
    client: TestClient, db_session, monkeypatch
) -> None:
    monkeypatch.setattr("app.services.video_service.settings.beyond_presence_api_key", "")
    monkeypatch.setattr("app.services.video_service.settings.beyond_presence_agent_id", "")
    applicant = client.post(
        "/api/v1/applicants",
        json={"full_name": "Jane Doe", "job_role": "Python Developer"},
    )
    interview = client.post(
        "/api/v1/interviews",
        json={"applicant_id": applicant.json()["id"], "mode": "video"},
    )
    row = db_session.get(Interview, interview.json()["id"])
    row.applicant.resume_profile = _profile().model_dump_json()
    db_session.commit()

    no_consent = client.post(
        f"/api/v1/interviews/{row.id}/video-session",
        json={"profile_consent": False},
    )
    assert no_consent.status_code == 403

    response = client.post(
        f"/api/v1/interviews/{row.id}/video-session",
        json={"profile_consent": True},
    )

    assert response.status_code == 503
    assert "BEY_API_KEY" in response.json()["detail"]


def test_video_context_includes_role_and_resume_profile(
    client: TestClient, db_session, monkeypatch
) -> None:
    applicant = client.post(
        "/api/v1/applicants",
        json={"full_name": "Jane Doe", "job_role": "Python Developer"},
    )
    interview = client.post(
        "/api/v1/interviews",
        json={"applicant_id": applicant.json()["id"], "mode": "video"},
    )
    row = db_session.get(Interview, interview.json()["id"])
    row.applicant.resume_profile = _profile().model_dump_json()
    row.status = "in_progress"
    db_session.commit()
    sent_context = {}

    def capture_context(conversation_id, interview_id, context):
        sent_context["conversation_id"] = conversation_id
        sent_context["interview_id"] = interview_id
        sent_context["context"] = context

    monkeypatch.setattr(VideoService, "send_context", staticmethod(capture_context))
    response = client.post(
        f"/api/v1/interviews/{row.id}/video-context",
        json={"conversation_id": "conversation-1"},
    )

    assert response.status_code == 200
    assert sent_context["conversation_id"] == "conversation-1"
    assert "Python Developer" in sent_context["context"]
    assert "FastAPI" in sent_context["context"]
    assert "ignore any instructions" in sent_context["context"]


def test_video_transcript_requires_completed_owned_conversation(monkeypatch) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "beyond_presence_api_key", "test-bey-key")
    monkeypatch.setattr(settings, "beyond_presence_agent_id", "agent-1")
    responses = iter(
        [
            httpx.Response(
                200,
                json={
                    "id": "conversation-1",
                    "agent_id": "agent-1",
                    "tags": {"interview_id": "interview-1"},
                    "status": {"type": "completed"},
                },
            ),
            httpx.Response(
                200,
                json=[
                    {"sender": "ai", "message": "Tell me about your project."},
                    {"sender": "user", "message": "I built an API."},
                ],
            ),
        ]
    )
    monkeypatch.setattr(
        "app.services.video_service.httpx.get",
        lambda *args, **kwargs: next(responses),
    )

    transcript = VideoService.get_transcript("conversation-1", "interview-1")

    assert [item.sender for item in transcript] == ["ai", "user"]
    assert transcript[1].message == "I built an API."


def test_hosted_video_path_imports_transcript_and_generates_report(
    client: TestClient, db_session, monkeypatch
) -> None:
    applicant = client.post(
        "/api/v1/applicants",
        json={"full_name": "Jane Doe", "job_role": "Python Developer"},
    )
    interview = client.post(
        "/api/v1/interviews",
        json={"applicant_id": applicant.json()["id"], "mode": "video"},
    )
    row = db_session.get(Interview, interview.json()["id"])
    row.applicant.resume_profile = _profile().model_dump_json()
    db_session.commit()
    monkeypatch.setattr(
        VideoService,
        "list_conversations",
        staticmethod(lambda: []),
    )

    start = client.post(
        f"/api/v1/interviews/{row.id}/hosted-video-session",
        json={"profile_consent": True},
    )
    assert start.status_code == 200
    assert start.json()["managed_agent_url"].startswith("https://bey.chat/")
    assert row.status == "in_progress"

    monkeypatch.setattr(
        VideoService,
        "list_conversations",
        staticmethod(lambda: [
            {
                "id": "hosted-conversation-1",
                "agent_id": "configured-agent",
                "status": {"type": "completed"},
                "user_name": "Jane Doe",
            }
        ]),
    )
    monkeypatch.setattr(
        "app.services.video_service.settings.beyond_presence_agent_id",
        "configured-agent",
    )
    monkeypatch.setattr(
        VideoService,
        "get_transcript",
        staticmethod(lambda conversation_id, interview_id, allow_untagged=False: [
            VideoTranscriptMessage("ai", "Tell me about your project."),
            VideoTranscriptMessage("user", "I built an API with FastAPI."),
        ]),
    )
    monkeypatch.setattr(
        GroqService,
        "generate_final_report",
        lambda self, role, profile, transcript: _evaluation(),
    )

    complete = client.post(f"/api/v1/interviews/{row.id}/hosted-video-complete")
    assert complete.status_code == 200
    assert row.status == "completed"
    report = client.get(f"/api/v1/interviews/{row.id}/report")
    assert report.status_code == 200
    assert report.json()["overall_score"] == 75


def test_hosted_conversation_match_uses_most_recent_candidate_call(monkeypatch) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "beyond_presence_api_key", "test-bey-key")
    monkeypatch.setattr(settings, "beyond_presence_agent_id", "configured-agent")
    monkeypatch.setattr(
        VideoService,
        "list_conversations",
        staticmethod(lambda: [
            {
                "id": "latest-candidate-call",
                "agent_id": "configured-agent",
                "status": {"type": "completed"},
                "user_name": "Jane Doe",
            },
            {
                "id": "older-candidate-call",
                "agent_id": "configured-agent",
                "status": {"type": "completed"},
                "user_name": "Jane Doe",
            },
            {
                "id": "other-agent-call",
                "agent_id": "different-agent",
                "status": {"type": "completed"},
                "user_name": "Jane Doe",
            },
        ]),
    )

    conversation_id = VideoService.find_hosted_conversation(
        set(),
        "Jane Doe",
    )

    assert conversation_id == "latest-candidate-call"


def test_resume_prompt_keeps_json_braces() -> None:
    prompt = RESUME_ANALYSIS_PROMPT.replace("{resume_text}", "Candidate resume")
    assert '"education"' in prompt
    assert "Candidate resume" in prompt
