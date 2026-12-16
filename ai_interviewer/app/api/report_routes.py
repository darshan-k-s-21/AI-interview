import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.interview import Interview
from app.schemas.evaluation_schema import AnswerFeedback, CategoryScores
from app.schemas.report_schema import ReportOut

router = APIRouter(prefix="/api/v1/interviews/{interview_id}", tags=["reports"])


@router.get("/report", response_model=ReportOut)
def get_report(interview_id: str, db: Session = Depends(get_db)) -> ReportOut:
    interview = db.scalar(select(Interview).where(Interview.id == interview_id))
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found.")
    if interview.status != "completed" or interview.report is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "The interview report is not ready.")
    report = interview.report
    return ReportOut(
        interview_id=interview.id,
        applicant_name=interview.applicant.full_name,
        job_role=interview.applicant.job_role,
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
