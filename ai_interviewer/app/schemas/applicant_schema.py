from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ApplicantCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    job_role: str = Field(min_length=2, max_length=160)

    @field_validator("full_name", "job_role")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Value must contain at least two characters.")
        return value


class ApplicantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    full_name: str
    job_role: str
    created_at: datetime
