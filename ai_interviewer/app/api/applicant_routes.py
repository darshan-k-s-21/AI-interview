from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.applicant import Applicant
from app.schemas.applicant_schema import ApplicantCreate, ApplicantOut

router = APIRouter(prefix="/api/v1/applicants", tags=["applicants"])


@router.post("", response_model=ApplicantOut, status_code=status.HTTP_201_CREATED)
def create_applicant(payload: ApplicantCreate, db: Session = Depends(get_db)) -> Applicant:
    applicant = Applicant(full_name=payload.full_name.strip(), job_role=payload.job_role.strip())
    db.add(applicant)
    db.commit()
    db.refresh(applicant)
    return applicant
