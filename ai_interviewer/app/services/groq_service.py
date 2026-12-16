import json
from typing import Any

from groq import APIConnectionError, APIStatusError, Groq, RateLimitError
from pydantic import BaseModel, ValidationError

from app.config import settings
from app.schemas.evaluation_schema import EvaluationResult
from app.schemas.resume_schema import ResumeProfile


class GroqConfigurationError(RuntimeError):
    pass


class GroqResponseError(RuntimeError):
    pass


class QuestionResponse(BaseModel):
    question: str


class GroqService:
    def __init__(self) -> None:
        self._client: Groq | None = None

    def _get_client(self) -> Groq:
        if not settings.groq_api_key:
            raise GroqConfigurationError(
                "GROQ_API_KEY is not configured. Add it to the .env file."
            )
        if self._client is None:
            self._client = Groq(api_key=settings.groq_api_key, timeout=settings.groq_timeout_seconds)
        return self._client

    def _complete_json(self, system_prompt: str, user_prompt: str, schema: type[BaseModel]) -> BaseModel:
        try:
            response = self._get_client().chat.completions.create(
                model=settings.groq_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.2,
            )
            content = response.choices[0].message.content
            if not content:
                raise GroqResponseError("Groq returned an empty response.")
            data: Any = json.loads(content)
            return schema.model_validate(data)
        except GroqConfigurationError:
            raise
        except (APIConnectionError, RateLimitError, APIStatusError) as exc:
            raise GroqResponseError(f"Groq request failed: {exc}") from exc
        except (json.JSONDecodeError, ValidationError) as exc:
            raise GroqResponseError("Groq returned invalid structured data.") from exc

    def analyze_resume(self, resume_text: str) -> ResumeProfile:
        from app.prompts.resume_prompt import RESUME_ANALYSIS_PROMPT

        result = self._complete_json(
            "You are a resume extraction assistant. Output only valid JSON.",
            RESUME_ANALYSIS_PROMPT.replace("{resume_text}", resume_text[:30000]),
            ResumeProfile,
        )
        return result  # type: ignore[return-value]

    def generate_question(
        self,
        applicant_name: str,
        job_role: str,
        profile: ResumeProfile,
        previous_questions: list[str],
        question_number: int,
        question_count: int,
        last_answer: str | None = None,
    ) -> str:
        from app.prompts.interviewer_prompt import INTERVIEW_QUESTION_PROMPT

        if question_number <= 2:
            stage = "foundational technical or role-specific"
        elif question_number <= 5:
            stage = "project and problem-solving"
        else:
            stage = "advanced technical and behavioural"
        result = self._complete_json(
            "You are a professional interviewer. Output only valid JSON.",
            INTERVIEW_QUESTION_PROMPT.replace("{applicant_name}", applicant_name)
            .replace("{job_role}", job_role)
            .replace("{profile}", profile.model_dump_json())
            .replace("{stage}", stage)
            .replace("{question_number}", str(question_number))
            .replace("{question_count}", str(question_count))
            .replace(
                "{previous_questions}",
                "\n".join(f"- {item}" for item in previous_questions) or "None",
            )
            .replace("{last_answer}", last_answer or "None"),
            QuestionResponse,
        )
        question = result.question.strip()  # type: ignore[attr-defined]
        if not question:
            raise GroqResponseError("Groq generated an empty interview question.")
        return question

    def generate_followup_question(
        self,
        applicant_name: str,
        job_role: str,
        profile: ResumeProfile,
        previous_questions: list[str],
        question_number: int,
        question_count: int,
        last_answer: str,
    ) -> str:
        return self.generate_question(
            applicant_name,
            job_role,
            profile,
            previous_questions,
            question_number,
            question_count,
            last_answer,
        )

    def generate_final_report(
        self, job_role: str, profile: ResumeProfile, transcript: str
    ) -> EvaluationResult:
        from app.prompts.evaluation_prompt import EVALUATION_PROMPT

        result = self._complete_json(
            "You are a fair interview evaluator. Output only valid JSON.",
            EVALUATION_PROMPT.replace("{job_role}", job_role)
            .replace("{profile}", profile.model_dump_json())
            .replace("{transcript}", transcript[:60000]),
            EvaluationResult,
        )
        evaluation = result  # type: ignore[assignment]
        try:
            evaluation.validate_score_total()
        except ValueError as exc:
            raise GroqResponseError("Groq returned inconsistent evaluation scores.") from exc
        return evaluation
