from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InterviewCreate(BaseModel):
    applicant_id: str
    mode: Literal["text", "video"] = "text"


class InterviewModeUpdate(BaseModel):
    mode: Literal["text", "video"]


class InterviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    applicant_id: str
    mode: str
    status: str
    question_count: int
    current_question_index: int
    created_at: datetime


class AnswerCreate(BaseModel):
    answer: str = Field(min_length=1, max_length=12000)

    @field_validator("answer")
    @classmethod
    def validate_answer(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Answer cannot be blank.")
        return value


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: str
    content: str
    sequence: int
    question_number: int | None
    created_at: datetime


class InterviewTurnOut(BaseModel):
    interview: InterviewOut
    message: MessageOut
    completed: bool
