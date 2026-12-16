from pydantic import BaseModel, ConfigDict, Field


class ResumeProfile(BaseModel):
    education: list[str] = Field(default_factory=list)
    technical_skills: list[str] = Field(default_factory=list)
    programming_languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    work_experience: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    summary: str = Field(min_length=1)


class ResumeProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    interview_id: str
    profile: ResumeProfile
