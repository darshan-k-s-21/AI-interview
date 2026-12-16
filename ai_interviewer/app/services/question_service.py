from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.interview import Interview
from app.models.message import Message
from app.schemas.resume_schema import ResumeProfile
from app.services.groq_service import GroqService


class QuestionService:
    def __init__(self, groq_service: GroqService | None = None) -> None:
        self.groq_service = groq_service or GroqService()

    def generate(
        self,
        db: Session,
        interview: Interview,
        profile: ResumeProfile,
        question_number: int,
    ) -> str:
        previous = db.scalars(
            select(Message.content)
            .where(Message.interview_id == interview.id, Message.role == "interviewer")
            .order_by(Message.sequence)
        ).all()
        if question_number == 1:
            return self.groq_service.generate_question(
                interview.applicant.full_name,
                interview.applicant.job_role,
                profile,
                list(previous),
                question_number,
                interview.question_count,
            )
        last_answer = db.scalar(
            select(Message.content)
            .where(Message.interview_id == interview.id, Message.role == "applicant")
            .order_by(Message.sequence.desc())
        )
        if last_answer is None:
            raise ValueError("A previous applicant answer is required for a follow-up.")
        return self.groq_service.generate_followup_question(
            interview.applicant.full_name,
            interview.applicant.job_role,
            profile,
            list(previous),
            question_number,
            interview.question_count,
            last_answer,
        )
