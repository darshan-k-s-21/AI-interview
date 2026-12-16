from datetime import datetime

from pydantic import BaseModel

from app.schemas.evaluation_schema import AnswerFeedback, CategoryScores


class ReportOut(BaseModel):
    interview_id: str
    applicant_name: str
    job_role: str
    interview_date: datetime
    overall_score: float
    category_scores: CategoryScores
    strengths: list[str]
    weaknesses: list[str]
    improvement_suggestions: list[str]
    answer_feedback: list[AnswerFeedback]
    recommended_topics: list[str]
