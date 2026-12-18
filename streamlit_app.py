from __future__ import annotations

from datetime import UTC, datetime
import json
import os
from pathlib import Path
import sys

import streamlit as st

REPO_ROOT = Path(__file__).resolve().parent
APP_PACKAGE_ROOT = REPO_ROOT / "ai_interviewer"
if str(APP_PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_PACKAGE_ROOT))


def _sync_secrets_to_env() -> None:
    """Expose Streamlit Cloud secrets as environment variables before loading Settings."""
    try:
        secrets_dict = dict(st.secrets)
    except Exception:
        return
    for key, value in secrets_dict.items():
        if isinstance(value, (str, int, float, bool)) and key not in os.environ:
            os.environ[key] = str(value)


_sync_secrets_to_env()

from pydantic import ValidationError  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.config import settings  # noqa: E402
from app.database.connection import SessionLocal, init_db  # noqa: E402
from app.models.applicant import Applicant  # noqa: E402
from app.models.interview import Interview  # noqa: E402
from app.models.message import Message  # noqa: E402
from app.models.video_session import VideoSession  # noqa: E402
from app.schemas.applicant_schema import ApplicantCreate  # noqa: E402
from app.schemas.evaluation_schema import AnswerFeedback, CategoryScores  # noqa: E402
from app.schemas.interview_schema import AnswerCreate  # noqa: E402
from app.schemas.report_schema import ReportOut  # noqa: E402
from app.schemas.resume_schema import ResumeProfile  # noqa: E402
from app.services.evaluation_service import EvaluationService  # noqa: E402
from app.services.groq_service import (  # noqa: E402
    GroqConfigurationError,
    GroqResponseError,
    GroqService,
)
from app.services.question_service import QuestionService  # noqa: E402
from app.services.resume_service import (  # noqa: E402
    ResumeValidationError,
    extract_resume_text_from_bytes,
)
from app.services.video_service import (  # noqa: E402
    VideoConfigurationError,
    VideoIntegrationError,
    VideoService,
    get_video_configuration,
)


@st.cache_resource
def _ensure_database() -> bool:
    init_db()
    return True


def _load_interview_snapshot(interview_id: str) -> dict | None:
    """Load all UI-needed fields inside a short-lived DB session."""
    with SessionLocal() as db:
        interview = db.scalar(select(Interview).where(Interview.id == interview_id))
        if interview is None:
            return None

        applicant = interview.applicant
        profile = (
            ResumeProfile.model_validate_json(applicant.resume_profile)
            if applicant.resume_profile
            else None
        )
        messages = [
            {
                "role": msg.role,
                "content": msg.content,
                "sequence": msg.sequence,
                "question_number": msg.question_number,
            }
            for msg in interview.messages
        ]

        report_out: ReportOut | None = None
        if interview.status == "completed" and interview.report is not None:
            report = interview.report
            report_out = ReportOut(
                interview_id=interview.id,
                applicant_name=applicant.full_name,
                job_role=applicant.job_role,
                interview_date=interview.completed_at or interview.created_at,
                overall_score=report.overall_score,
                category_scores=CategoryScores.model_validate_json(report.category_scores),
                strengths=json.loads(report.strengths),
                weaknesses=json.loads(report.weaknesses),
                improvement_suggestions=json.loads(report.improvement_suggestions),
                answer_feedback=[
                    AnswerFeedback.model_validate(item)
                    for item in json.loads(report.answer_feedback)
                ],
                recommended_topics=json.loads(report.recommended_topics),
            )

        video_session_started = interview.video_session is not None
        return {
            "id": interview.id,
            "mode": interview.mode,
            "status": interview.status,
            "question_count": interview.question_count,
            "current_question_index": interview.current_question_index,
            "full_name": applicant.full_name,
            "job_role": applicant.job_role,
            "has_resume": bool(applicant.resume_profile),
            "profile": profile,
            "messages": messages,
            "report": report_out,
            "video_session_started": video_session_started,
        }


def _list_recent_interviews(limit: int = 15) -> list[dict]:
    with SessionLocal() as db:
        rows = db.scalars(
            select(Interview).order_by(Interview.created_at.desc()).limit(limit)
        ).all()
        return [
            {
                "id": row.id,
                "full_name": row.applicant.full_name,
                "job_role": row.applicant.job_role,
                "mode": row.mode,
                "status": row.status,
            }
            for row in rows
        ]


def _create_interview(full_name: str, job_role: str) -> str:
    validated = ApplicantCreate(full_name=full_name, job_role=job_role)
    with SessionLocal() as db:
        applicant = Applicant(
            full_name=validated.full_name.strip(),
            job_role=validated.job_role.strip(),
        )
        db.add(applicant)
        db.flush()
        interview = Interview(
            applicant_id=applicant.id,
            mode="text",
            question_count=settings.interview_question_count,
        )
        db.add(interview)
        db.commit()
        return interview.id


def _upload_and_analyze_resume(interview_id: str, uploaded_file) -> None:
    data = uploaded_file.getvalue()
    content_type = getattr(uploaded_file, "type", None) or "application/pdf"
    resume_path, resume_text = extract_resume_text_from_bytes(
        uploaded_file.name,
        content_type,
        data,
    )
    profile = GroqService().analyze_resume(resume_text)
    with SessionLocal() as db:
        interview = db.scalar(select(Interview).where(Interview.id == interview_id))
        if interview is None:
            raise ValueError("Interview not found.")
        interview.applicant.resume_path = str(resume_path)
        interview.applicant.resume_profile = profile.model_dump_json()
        db.commit()


def _start_text_interview(interview_id: str) -> None:
    with SessionLocal() as db:
        interview = db.scalar(select(Interview).where(Interview.id == interview_id))
        if interview is None:
            raise ValueError("Interview not found.")
        if not interview.applicant.resume_profile:
            raise ValueError("Upload and analyze a resume first.")
        profile = ResumeProfile.model_validate_json(interview.applicant.resume_profile)
        interview.mode = "text"
        question = QuestionService().generate(db, interview, profile, 1)
        message = Message(
            interview_id=interview.id,
            role="interviewer",
            content=question,
            sequence=0,
            question_number=1,
        )
        interview.status = "in_progress"
        db.add(message)
        db.commit()


def _submit_text_answer(interview_id: str, raw_answer: str) -> bool:
    validated = AnswerCreate(answer=raw_answer)
    with SessionLocal() as db:
        interview = db.scalar(select(Interview).where(Interview.id == interview_id))
        if interview is None:
            raise ValueError("Interview not found.")
        if interview.status != "in_progress":
            raise ValueError("Interview is not accepting answers.")

        answer_number = interview.current_question_index + 1
        answer_message = Message(
            interview_id=interview.id,
            role="applicant",
            content=validated.answer,
            sequence=answer_number * 2 - 1,
            question_number=answer_number,
        )
        db.add(answer_message)
        interview.current_question_index = answer_number
        db.flush()

        if answer_number >= interview.question_count:
            interview.status = "awaiting_completion"
            db.commit()
            return True

        profile = ResumeProfile.model_validate_json(interview.applicant.resume_profile)
        question = QuestionService().generate(db, interview, profile, answer_number + 1)
        question_message = Message(
            interview_id=interview.id,
            role="interviewer",
            content=question,
            sequence=answer_number * 2,
            question_number=answer_number + 1,
        )
        db.add(question_message)
        db.commit()
        return False


def _complete_text_interview(interview_id: str) -> None:
    with SessionLocal() as db:
        interview = db.scalar(select(Interview).where(Interview.id == interview_id))
        if interview is None:
            raise ValueError("Interview not found.")
        profile = ResumeProfile.model_validate_json(interview.applicant.resume_profile)
        EvaluationService().evaluate(db, interview, profile)
        interview.status = "completed"
        interview.completed_at = datetime.now(UTC)
        db.commit()


def _start_hosted_video_interview(interview_id: str) -> str:
    with SessionLocal() as db:
        interview = db.scalar(select(Interview).where(Interview.id == interview_id))
        if interview is None:
            raise ValueError("Interview not found.")
        baseline = VideoService.list_conversations()
        managed_agent_url = VideoService.hosted_agent_url()
        video_session = VideoSession(
            interview_id=interview.id,
            baseline_conversation_ids=json.dumps(
                [item["id"] for item in baseline if isinstance(item.get("id"), str)]
            ),
        )
        interview.mode = "video"
        interview.status = "in_progress"
        db.add(video_session)
        db.commit()
        return managed_agent_url


def _complete_hosted_video_interview(interview_id: str) -> None:
    with SessionLocal() as db:
        interview = db.scalar(select(Interview).where(Interview.id == interview_id))
        if interview is None:
            raise ValueError("Interview not found.")
        video_session = db.scalar(
            select(VideoSession).where(VideoSession.interview_id == interview.id)
        )
        if video_session is None:
            raise ValueError("Start the hosted video session first.")

        if interview.status == "in_progress":
            if not video_session.conversation_id:
                video_session.conversation_id = VideoService.find_hosted_conversation(
                    set(json.loads(video_session.baseline_conversation_ids)),
                    interview.applicant.full_name,
                )
                db.commit()
            transcript = VideoService.get_transcript(
                video_session.conversation_id,
                interview.id,
                allow_untagged=True,
            )
            if not any(item.sender == "user" for item in transcript):
                raise VideoIntegrationError(
                    "The hosted interview transcript has no candidate answers."
                )
            sequence = 0
            answer_count = 0
            for item in transcript:
                role = "interviewer" if item.sender == "ai" else "applicant"
                if role == "applicant":
                    answer_count += 1
                db.add(
                    Message(
                        interview_id=interview.id,
                        role=role,
                        content=item.message,
                        sequence=sequence,
                        question_number=answer_count if role == "applicant" else None,
                    )
                )
                sequence += 1
            interview.current_question_index = answer_count
            interview.status = "awaiting_completion"
            db.commit()

        profile = ResumeProfile.model_validate_json(interview.applicant.resume_profile)
        EvaluationService().evaluate(db, interview, profile)
        interview.status = "completed"
        interview.completed_at = datetime.now(UTC)
        db.commit()


def _delete_interview(interview_id: str) -> None:
    with SessionLocal() as db:
        interview = db.scalar(select(Interview).where(Interview.id == interview_id))
        if interview is None:
            return
        resume_path = interview.applicant.resume_path
        applicant = interview.applicant
        db.delete(interview)
        db.delete(applicant)
        db.commit()
        if resume_path:
            path = Path(resume_path)
            if path.is_file() and path.parent == settings.upload_dir:
                path.unlink()


def _render_sidebar() -> None:
    with st.sidebar:
        st.title("Prepwise")
        st.caption("AI Interview Practice & Feedback")

        if st.button("New Interview", use_container_width=True, type="primary"):
            st.session_state.pop("active_interview_id", None)
            st.rerun()

        st.divider()
        st.subheader("Configuration")
        has_env_key = bool(os.environ.get("GROQ_API_KEY") or settings.groq_api_key)
        if has_env_key:
            st.success("Groq API key configured", icon="✅")
        else:
            st.warning("Set `GROQ_API_KEY` in Streamlit Secrets or below.")

        custom_key = st.text_input(
            "Groq API Key (optional override)",
            key="custom_groq_key",
            type="password",
            placeholder="gsk_...",
        )
        if custom_key and custom_key.strip():
            settings.groq_api_key = custom_key.strip()
        elif os.environ.get("GROQ_API_KEY"):
            settings.groq_api_key = os.environ["GROQ_API_KEY"]
        else:
            settings.groq_api_key = ""

        if "custom_groq_model" not in st.session_state:
            st.session_state["custom_groq_model"] = settings.groq_model
        model_name = st.text_input(
            "Groq Model",
            key="custom_groq_model",
        )
        if model_name.strip():
            settings.groq_model = model_name.strip()

        recent = _list_recent_interviews()
        if recent:
            st.divider()
            st.subheader("Recent Sessions")
            for item in recent:
                label = f"{item['full_name']} · {item['job_role']} ({item['status']})"
                if st.button(label, key=f"nav_{item['id']}", use_container_width=True):
                    st.session_state["active_interview_id"] = item["id"]
                    st.rerun()


def _render_candidate_setup() -> None:
    st.header("Start Your Mock Interview")
    st.write(
        "Enter your details below, upload your resume PDF, and practice with "
        "resume-tailored interview questions and rubric-based feedback."
    )
    with st.form("candidate_form"):
        full_name = st.text_input("Full Name", placeholder="Jane Doe")
        job_role = st.text_input("Target Job Role", placeholder="Python Backend Developer")
        submitted = st.form_submit_button("Continue to Resume Upload", type="primary")

    if submitted:
        try:
            interview_id = _create_interview(full_name, job_role)
        except ValidationError as exc:
            st.error(exc.errors()[0]["msg"])
            return
        st.session_state["active_interview_id"] = interview_id
        st.rerun()


def _render_profile_summary(profile: ResumeProfile) -> None:
    with st.expander("Extracted Resume Profile", expanded=True):
        st.write(profile.summary)
        cols = st.columns(2)
        with cols[0]:
            if profile.technical_skills:
                st.markdown("**Technical Skills:** " + ", ".join(profile.technical_skills))
            if profile.programming_languages:
                st.markdown("**Languages:** " + ", ".join(profile.programming_languages))
            if profile.frameworks:
                st.markdown("**Frameworks:** " + ", ".join(profile.frameworks))
        with cols[1]:
            if profile.education:
                st.markdown("**Education:** " + "; ".join(profile.education))
            if profile.certifications:
                st.markdown("**Certifications:** " + "; ".join(profile.certifications))
        if profile.projects:
            st.markdown("**Projects:**")
            for project in profile.projects:
                st.markdown(f"- {project}")
        if profile.work_experience:
            st.markdown("**Work Experience:**")
            for exp in profile.work_experience:
                st.markdown(f"- {exp}")


def _render_resume_and_mode(snapshot: dict) -> None:
    st.header(f"Welcome, {snapshot['full_name']}")
    st.caption(f"Target Role: **{snapshot['job_role']}**")

    if not snapshot["has_resume"]:
        st.subheader("Step 1: Upload Your Resume (PDF)")
        uploaded = st.file_uploader(
            "Choose a PDF resume (max 5 MB)",
            type=["pdf"],
            accept_multiple_files=False,
        )
        if uploaded is not None and st.button("Analyze Resume", type="primary"):
            with st.spinner("Extracting text and analyzing resume with Groq..."):
                try:
                    _upload_and_analyze_resume(snapshot["id"], uploaded)
                except (ResumeValidationError, GroqConfigurationError, GroqResponseError) as exc:
                    st.error(str(exc))
                    return
            st.rerun()
        return

    if snapshot["profile"] is not None:
        _render_profile_summary(snapshot["profile"])

    st.subheader("Step 2: Choose Interview Mode")
    video_cfg = get_video_configuration()
    col_text, col_video = st.columns(2)

    with col_text:
        st.markdown("### Text Interview")
        st.write(
            f"Dynamic {snapshot['question_count']}-question adaptive interview tailored "
            "to your resume and answers."
        )
        if st.button("Start Text Interview", type="primary", use_container_width=True):
            with st.spinner("Generating your first question..."):
                try:
                    _start_text_interview(snapshot["id"])
                except (GroqConfigurationError, GroqResponseError, ValueError) as exc:
                    st.error(str(exc))
                    return
            st.rerun()

    with col_video:
        st.markdown("### Hosted Video Interview (Optional)")
        if video_cfg.enabled:
            st.write("Launch a Beyond Presence hosted video call with Priya and evaluate the transcript.")
            consent = st.checkbox(
                "I consent to recording and evaluating my video interview transcript.",
                key=f"consent_{snapshot['id']}",
            )
            if st.button(
                "Start Hosted Video Interview",
                disabled=not consent,
                use_container_width=True,
            ):
                with st.spinner("Preparing Beyond Presence session..."):
                    try:
                        _start_hosted_video_interview(snapshot["id"])
                    except (VideoConfigurationError, VideoIntegrationError) as exc:
                        st.error(str(exc))
                        return
                st.rerun()
        else:
            st.info(video_cfg.message)


def _render_text_interview(snapshot: dict) -> None:
    total = snapshot["question_count"]
    answered = snapshot["current_question_index"]
    st.header(f"Interview for {snapshot['job_role']}")
    st.progress(min(answered / max(total, 1), 1.0), text=f"Answered {answered} of {total} questions")

    for msg in snapshot["messages"]:
        role = "assistant" if msg["role"] == "interviewer" else "user"
        with st.chat_message(role):
            if role == "assistant" and msg["question_number"]:
                st.caption(f"Question {msg['question_number']} of {total}")
            st.write(msg["content"])

    if snapshot["status"] == "awaiting_completion":
        st.success("All questions answered! Generate your rubric-based evaluation report below.")
        if st.button("Generate Evaluation Report", type="primary", use_container_width=True):
            with st.spinner("Evaluating your interview answers..."):
                try:
                    _complete_text_interview(snapshot["id"])
                except (GroqConfigurationError, GroqResponseError, ValueError) as exc:
                    st.error(str(exc))
                    return
            st.rerun()
        return

    answer = st.chat_input("Type your answer here...")
    if answer is not None:
        with st.spinner("Reviewing your answer and preparing the next question..."):
            try:
                _submit_text_answer(snapshot["id"], answer)
            except ValidationError as exc:
                st.error(exc.errors()[0]["msg"])
                return
            except (GroqConfigurationError, GroqResponseError, ValueError) as exc:
                st.error(str(exc))
                return
        st.rerun()


def _render_video_interview(snapshot: dict) -> None:
    st.header(f"Hosted Video Interview · {snapshot['job_role']}")
    try:
        agent_url = VideoService.hosted_agent_url()
        st.link_button("Open Beyond Presence Video Call", agent_url, type="primary")
        st.info(
            "Complete your video conversation in the Beyond Presence tab, end the call, "
            "wait a few seconds, and click below to score the transcript."
        )
    except VideoConfigurationError as exc:
        st.error(str(exc))

    if st.button("Complete & Evaluate Video Interview", type="primary"):
        with st.spinner("Fetching transcript and generating evaluation report..."):
            try:
                _complete_hosted_video_interview(snapshot["id"])
            except (
                VideoConfigurationError,
                VideoIntegrationError,
                GroqConfigurationError,
                GroqResponseError,
                ValueError,
            ) as exc:
                st.error(str(exc))
                return
        st.rerun()


def _render_report(snapshot: dict) -> None:
    report: ReportOut | None = snapshot["report"]
    if report is None:
        st.error("Report is unavailable.")
        return

    st.header(f"Evaluation Report · {report.applicant_name}")
    st.caption(f"Role: **{report.job_role}**")

    scores = report.category_scores
    top_cols = st.columns(3)
    top_cols[0].metric("Overall Score", f"{report.overall_score:.1f} / 100")
    top_cols[1].metric("Technical Knowledge", f"{scores.technical_knowledge:.1f} / 30")
    top_cols[2].metric("Project Understanding", f"{scores.resume_project_understanding:.1f} / 20")

    sub_cols = st.columns(3)
    sub_cols[0].metric("Problem Solving", f"{scores.problem_solving:.1f} / 20")
    sub_cols[1].metric("Communication Clarity", f"{scores.communication_clarity:.1f} / 15")
    sub_cols[2].metric("Relevance & Completeness", f"{scores.answer_relevance_completeness:.1f} / 15")

    st.divider()
    col_s, col_w = st.columns(2)
    with col_s:
        st.subheader("Strengths")
        for item in report.strengths:
            st.markdown(f"- {item}")
    with col_w:
        st.subheader("Areas to Improve")
        for item in report.weaknesses:
            st.markdown(f"- {item}")

    col_imp, col_top = st.columns(2)
    with col_imp:
        st.subheader("Improvement Suggestions")
        for item in report.improvement_suggestions:
            st.markdown(f"- {item}")
    with col_top:
        st.subheader("Recommended Topics")
        for item in report.recommended_topics:
            st.markdown(f"- {item}")

    st.divider()
    st.subheader("Answer-by-Answer Feedback")
    for idx, item in enumerate(report.answer_feedback, start=1):
        with st.expander(f"Q{idx}: {item.question} — Score: {item.score:.0f}/100"):
            st.markdown(f"**Your Answer:**\n{item.answer}")
            st.markdown(f"**Feedback:**\n{item.feedback}")

    st.divider()
    if st.button("Delete Interview & Resume Data", type="secondary"):
        _delete_interview(snapshot["id"])
        st.session_state.pop("active_interview_id", None)
        st.rerun()


def main() -> None:
    st.set_page_config(
        page_title="Prepwise · AI Interviewer",
        page_icon="🎯",
        layout="wide",
    )
    _ensure_database()
    _render_sidebar()

    interview_id = st.session_state.get("active_interview_id")
    if not interview_id:
        _render_candidate_setup()
        return

    snapshot = _load_interview_snapshot(interview_id)
    if snapshot is None:
        st.session_state.pop("active_interview_id", None)
        _render_candidate_setup()
        return

    if snapshot["status"] == "created":
        _render_resume_and_mode(snapshot)
    elif snapshot["status"] in {"in_progress", "awaiting_completion"}:
        if snapshot["mode"] == "video":
            _render_video_interview(snapshot)
        else:
            _render_text_interview(snapshot)
    elif snapshot["status"] == "completed":
        _render_report(snapshot)


if __name__ == "__main__":
    main()
