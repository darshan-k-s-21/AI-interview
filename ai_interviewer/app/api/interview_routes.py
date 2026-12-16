from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database.connection import get_db
from app.models.applicant import Applicant
from app.models.interview import Interview
from app.models.message import Message
from app.schemas.interview_schema import (
    AnswerCreate,
    InterviewCreate,
    InterviewModeUpdate,
    InterviewOut,
    InterviewTurnOut,
    MessageOut,
)
from app.schemas.resume_schema import ResumeProfile
from app.services.evaluation_service import EvaluationService
from app.services.groq_service import GroqConfigurationError, GroqResponseError
from app.services.question_service import QuestionService

router = APIRouter(prefix="/api/v1/interviews", tags=["interviews"])


def _get_interview(db: Session, interview_id: str) -> Interview:
    interview = db.scalar(select(Interview).where(Interview.id == interview_id))
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found.")
    return interview


def _profile(interview: Interview) -> ResumeProfile:
    if not interview.applicant.resume_profile:
        raise HTTPException(status.HTTP_409_CONFLICT, "Upload and analyze a resume first.")
    return ResumeProfile.model_validate_json(interview.applicant.resume_profile)


def _message_out(message: Message) -> MessageOut:
    return MessageOut.model_validate(message)


@router.post("", response_model=InterviewOut, status_code=status.HTTP_201_CREATED)
def create_interview(payload: InterviewCreate, db: Session = Depends(get_db)) -> Interview:
    applicant = db.scalar(select(Applicant).where(Applicant.id == payload.applicant_id))
    if applicant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Applicant not found.")
    interview = Interview(
        applicant_id=applicant.id,
        mode=payload.mode,
        question_count=settings.interview_question_count,
    )
    db.add(interview)
    db.commit()
    db.refresh(interview)
    return interview


@router.patch("/{interview_id}/mode", response_model=InterviewOut)
def update_interview_mode(
    interview_id: str,
    payload: InterviewModeUpdate,
    db: Session = Depends(get_db),
) -> Interview:
    interview = _get_interview(db, interview_id)
    if interview.status != "created":
        raise HTTPException(status.HTTP_409_CONFLICT, "The interview has already started.")
    interview.mode = payload.mode
    db.commit()
    db.refresh(interview)
    return interview


@router.post("/{interview_id}/start", response_model=InterviewTurnOut)
def start_interview(interview_id: str, db: Session = Depends(get_db)) -> InterviewTurnOut:
    interview = _get_interview(db, interview_id)
    if interview.status != "created":
        raise HTTPException(status.HTTP_409_CONFLICT, "Interview has already started.")
    profile = _profile(interview)
    try:
        question = QuestionService().generate(db, interview, profile, 1)
    except (GroqConfigurationError, GroqResponseError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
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
    db.refresh(message)
    return InterviewTurnOut(
        interview=InterviewOut.model_validate(interview),
        message=_message_out(message),
        completed=False,
    )


@router.post("/{interview_id}/answer", response_model=InterviewTurnOut)
def submit_answer(
    interview_id: str,
    payload: AnswerCreate,
    db: Session = Depends(get_db),
) -> InterviewTurnOut:
    interview = _get_interview(db, interview_id)
    if interview.status != "in_progress":
        raise HTTPException(status.HTTP_409_CONFLICT, "Interview is not accepting answers.")
    if interview.current_question_index >= interview.question_count:
        raise HTTPException(status.HTTP_409_CONFLICT, "Interview is already complete.")

    answer_number = interview.current_question_index + 1
    answer_message = Message(
        interview_id=interview.id,
        role="applicant",
        content=payload.answer.strip(),
        sequence=answer_number * 2 - 1,
        question_number=answer_number,
    )
    db.add(answer_message)
    interview.current_question_index = answer_number
    db.flush()

    if answer_number >= interview.question_count:
        interview.status = "awaiting_completion"
        db.commit()
        db.refresh(answer_message)
        return InterviewTurnOut(
            interview=InterviewOut.model_validate(interview),
            message=_message_out(answer_message),
            completed=True,
        )

    profile = _profile(interview)
    try:
        question = QuestionService().generate(db, interview, profile, answer_number + 1)
    except (GroqConfigurationError, GroqResponseError) as exc:
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from exc
    question_message = Message(
        interview_id=interview.id,
        role="interviewer",
        content=question,
        sequence=answer_number * 2,
        question_number=answer_number + 1,
    )
    db.add(question_message)
    db.commit()
    db.refresh(question_message)
    return InterviewTurnOut(
        interview=InterviewOut.model_validate(interview),
        message=_message_out(question_message),
        completed=False,
    )


@router.post("/{interview_id}/complete")
def complete_interview(interview_id: str, db: Session = Depends(get_db)) -> dict[str, str]:
    interview = _get_interview(db, interview_id)
    if interview.status != "awaiting_completion":
        raise HTTPException(status.HTTP_409_CONFLICT, "The interview is not ready for evaluation.")
    profile = _profile(interview)
    try:
        EvaluationService().evaluate(db, interview, profile)
    except (GroqConfigurationError, GroqResponseError) as exc:
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    interview.status = "completed"
    interview.completed_at = datetime.now(UTC)
    db.commit()
    return {"interview_id": interview.id, "status": interview.status}


@router.delete("/{interview_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_interview(interview_id: str, db: Session = Depends(get_db)) -> None:
    interview = _get_interview(db, interview_id)
    resume_path = interview.applicant.resume_path
    db.delete(interview)
    db.delete(interview.applicant)
    db.commit()
    if resume_path:
        path = Path(resume_path)
        if path.is_file() and path.parent == settings.upload_dir:
            path.unlink()
