from datetime import UTC, datetime
import json

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.interview import Interview
from app.models.message import Message
from app.models.video_session import VideoSession
from app.schemas.resume_schema import ResumeProfile
from app.services.evaluation_service import EvaluationService
from app.services.groq_service import GroqConfigurationError, GroqResponseError
from app.services.speech_service import get_speech_capabilities
from app.services.video_service import (
    VideoConfigurationError,
    VideoIntegrationError,
    VideoService,
    get_video_configuration,
)

router = APIRouter(tags=["video"])


class VideoCompletionRequest(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=128)


class VideoSessionRequest(BaseModel):
    profile_consent: bool = False


@router.get("/api/v1/video/configuration")
def video_configuration() -> dict[str, object]:
    config = get_video_configuration()
    return {
        "enabled": config.enabled,
        "api_key_configured": config.api_key_configured,
        "agent_configured": config.agent_configured,
        "message": config.message,
        "speech": get_speech_capabilities(),
    }


@router.post("/api/v1/interviews/{interview_id}/video-session")
def create_video_session(
    interview_id: str,
    payload: VideoSessionRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    interview = db.scalar(select(Interview).where(Interview.id == interview_id))
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found.")
    if interview.mode != "video":
        raise HTTPException(status.HTTP_409_CONFLICT, "This interview is not in video mode.")
    if interview.status != "created":
        raise HTTPException(status.HTTP_409_CONFLICT, "This interview has already started.")
    if not interview.applicant.resume_profile:
        raise HTTPException(status.HTTP_409_CONFLICT, "Upload and analyze a resume first.")
    if not payload.profile_consent:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Consent is required before sharing applicant details with Beyond Presence.",
        )

    try:
        room = VideoService.create_livekit_room(interview.applicant.full_name, interview.id)
    except VideoConfigurationError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except VideoIntegrationError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

    interview.status = "in_progress"
    db.commit()
    return {
        "conversation_id": room.conversation_id,
        "livekit_url": room.livekit_url,
        "livekit_token": room.livekit_token,
    }


@router.post("/api/v1/interviews/{interview_id}/hosted-video-session")
def create_hosted_video_session(
    interview_id: str,
    payload: VideoSessionRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    interview = db.scalar(select(Interview).where(Interview.id == interview_id))
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found.")
    if interview.mode != "video":
        raise HTTPException(status.HTTP_409_CONFLICT, "This interview is not in video mode.")
    if not interview.applicant.resume_profile:
        raise HTTPException(status.HTTP_409_CONFLICT, "Upload and analyze a resume first.")
    if not payload.profile_consent:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Consent is required before sharing applicant details with Beyond Presence.",
        )

    video_session = db.scalar(
        select(VideoSession).where(VideoSession.interview_id == interview.id)
    )
    if video_session is not None:
        if interview.status != "in_progress" or video_session.conversation_id:
            raise HTTPException(status.HTTP_409_CONFLICT, "This video session has already been used.")
        return {
            "conversation_id": "",
            "managed_agent_url": VideoService.hosted_agent_url(),
            "provider_mode": "managed",
        }
    if interview.status != "created":
        raise HTTPException(status.HTTP_409_CONFLICT, "This interview has already started.")

    try:
        baseline = VideoService.list_conversations()
        managed_agent_url = VideoService.hosted_agent_url()
    except VideoConfigurationError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except VideoIntegrationError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

    video_session = VideoSession(
        interview_id=interview.id,
        baseline_conversation_ids=json.dumps(
            [item["id"] for item in baseline if isinstance(item.get("id"), str)]
        ),
    )
    interview.status = "in_progress"
    db.add(video_session)
    db.commit()
    return {
        "conversation_id": "",
        "managed_agent_url": managed_agent_url,
        "provider_mode": "managed",
    }


@router.post("/api/v1/interviews/{interview_id}/video-context")
def send_video_interview_context(
    interview_id: str,
    payload: VideoCompletionRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    interview = db.scalar(select(Interview).where(Interview.id == interview_id))
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found.")
    if interview.mode != "video" or interview.status != "in_progress":
        raise HTTPException(status.HTTP_409_CONFLICT, "The video interview is not active.")
    if not interview.applicant.resume_profile:
        raise HTTPException(status.HTTP_409_CONFLICT, "Resume profile is unavailable.")

    profile = ResumeProfile.model_validate_json(interview.applicant.resume_profile)
    context = VideoService.build_interview_context(
        interview.applicant.full_name,
        interview.applicant.job_role,
        profile,
    )
    try:
        VideoService.send_context(payload.conversation_id, interview.id, context)
    except VideoIntegrationError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return {"status": "context_sent"}


@router.post("/api/v1/interviews/{interview_id}/video-complete")
def complete_video_interview(
    interview_id: str,
    payload: VideoCompletionRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    interview = db.scalar(select(Interview).where(Interview.id == interview_id))
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found.")
    if interview.mode != "video":
        raise HTTPException(status.HTTP_409_CONFLICT, "This interview is not in video mode.")
    if not interview.applicant.resume_profile:
        raise HTTPException(status.HTTP_409_CONFLICT, "Resume profile is unavailable.")

    if interview.status == "in_progress":
        try:
            transcript = VideoService.get_transcript(payload.conversation_id, interview.id)
        except VideoIntegrationError as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

        if not any(item.sender == "user" for item in transcript):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "The video interview transcript does not contain any candidate answers.",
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
    elif interview.status != "awaiting_completion":
        raise HTTPException(status.HTTP_409_CONFLICT, "This video interview cannot be completed.")

    try:
        EvaluationService().evaluate(
            db,
            interview,
            ResumeProfile.model_validate_json(interview.applicant.resume_profile),
        )
    except (GroqConfigurationError, GroqResponseError) as exc:
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    interview.status = "completed"
    interview.completed_at = datetime.now(UTC)
    db.commit()
    return {"interview_id": interview.id, "status": interview.status}


@router.post("/api/v1/interviews/{interview_id}/hosted-video-complete")
def complete_hosted_video_interview(
    interview_id: str,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    interview = db.scalar(select(Interview).where(Interview.id == interview_id))
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found.")
    if interview.mode != "video":
        raise HTTPException(status.HTTP_409_CONFLICT, "This interview is not in video mode.")
    if interview.status == "completed":
        return {"interview_id": interview.id, "status": interview.status}
    video_session = db.scalar(
        select(VideoSession).where(VideoSession.interview_id == interview.id)
    )
    if video_session is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Start the hosted video session first.")

    if interview.status == "in_progress":
        try:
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
        except VideoIntegrationError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

        if not any(item.sender == "user" for item in transcript):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "The hosted interview transcript has no candidate answers.",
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
    elif interview.status != "awaiting_completion":
        raise HTTPException(status.HTTP_409_CONFLICT, "This hosted video interview cannot be completed.")

    if not interview.applicant.resume_profile:
        raise HTTPException(status.HTTP_409_CONFLICT, "Resume profile is unavailable.")
    try:
        EvaluationService().evaluate(
            db,
            interview,
            ResumeProfile.model_validate_json(interview.applicant.resume_profile),
        )
    except (GroqConfigurationError, GroqResponseError) as exc:
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    interview.status = "completed"
    interview.completed_at = datetime.now(UTC)
    db.commit()
    return {"interview_id": interview.id, "status": interview.status}
