from pydantic import BaseModel, Field


class CategoryScores(BaseModel):
    technical_knowledge: float = Field(ge=0, le=30)
    resume_project_understanding: float = Field(ge=0, le=20)
    problem_solving: float = Field(ge=0, le=20)
    communication_clarity: float = Field(ge=0, le=15)
    answer_relevance_completeness: float = Field(ge=0, le=15)

    @property
    def total(self) -> float:
        return sum(self.model_dump().values())


class AnswerFeedback(BaseModel):
    question: str
    answer: str
    feedback: str
    score: float = Field(ge=0, le=100)


class EvaluationResult(BaseModel):
    overall_score: float = Field(ge=0, le=100)
    category_scores: CategoryScores
    strengths: list[str]
    weaknesses: list[str]
    improvement_suggestions: list[str]
    answer_feedback: list[AnswerFeedback]
    recommended_topics: list[str]

    def validate_score_total(self) -> None:
        if abs(self.overall_score - self.category_scores.total) > 0.01:
            raise ValueError("overall_score must equal the sum of category_scores")
