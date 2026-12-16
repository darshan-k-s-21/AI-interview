import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.interview import Interview
from app.models.message import Message
from app.models.report import Report
from app.schemas.evaluation_schema import EvaluationResult
from app.schemas.resume_schema import ResumeProfile
from app.services.groq_service import GroqService


class EvaluationService:
    def __init__(self, groq_service: GroqService | None = None) -> None:
        self.groq_service = groq_service or GroqService()

    def evaluate(self, db: Session, interview: Interview, profile: ResumeProfile) -> EvaluationResult:
        messages = db.scalars(
            select(Message)
            .where(Message.interview_id == interview.id)
            .order_by(Message.sequence)
        ).all()
        transcript_lines = [
            f"{message.role}: {message.content}" for message in messages if message.role != "system"
        ]
        result = self.groq_service.generate_final_report(
            interview.applicant.job_role,
            profile,
            "\n".join(transcript_lines),
        )
        report = Report(
            interview_id=interview.id,
            overall_score=result.overall_score,
            category_scores=result.category_scores.model_dump_json(),
            strengths=json.dumps(result.strengths),
            weaknesses=json.dumps(result.weaknesses),
            improvement_suggestions=json.dumps(result.improvement_suggestions),
            answer_feedback=json.dumps(
                [item.model_dump() for item in result.answer_feedback], ensure_ascii=False
            ),
            recommended_topics=json.dumps(result.recommended_topics),
        )
        db.add(report)
        return result
