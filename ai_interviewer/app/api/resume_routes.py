from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.interview import Interview
from app.schemas.resume_schema import ResumeProfile, ResumeProfileOut
from app.services.groq_service import GroqConfigurationError, GroqResponseError, GroqService
from app.services.resume_service import ResumeValidationError, extract_resume_text

router = APIRouter(prefix="/api/v1/interviews/{interview_id}", tags=["resume"])


def _get_interview(db: Session, interview_id: str) -> Interview:
    interview = db.scalar(select(Interview).where(Interview.id == interview_id))
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found.")
    return interview


@router.post("/resume", response_model=ResumeProfileOut)
async def upload_resume(
    interview_id: str,
    upload: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> ResumeProfileOut:
    interview = _get_interview(db, interview_id)
    if interview.status != "created":
        raise HTTPException(status.HTTP_409_CONFLICT, "A resume has already been submitted.")
    try:
        resume_path, resume_text = extract_resume_text(upload)
        profile = GroqService().analyze_resume(resume_text)
    except ResumeValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except GroqConfigurationError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except GroqResponseError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

    interview.applicant.resume_path = str(resume_path)
    interview.applicant.resume_profile = profile.model_dump_json()
    db.commit()
    return ResumeProfileOut(interview_id=interview.id, profile=profile)


@router.get("/profile", response_model=ResumeProfileOut)
def get_profile(interview_id: str, db: Session = Depends(get_db)) -> ResumeProfileOut:
    interview = _get_interview(db, interview_id)
    if not interview.applicant.resume_profile:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resume profile is not available.")
    return ResumeProfileOut(
        interview_id=interview.id,
        profile=ResumeProfile.model_validate_json(interview.applicant.resume_profile),
    )
