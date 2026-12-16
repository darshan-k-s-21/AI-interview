from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Applicant(Base):
    __tablename__ = "applicants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    job_role: Mapped[str] = mapped_column(String(160), nullable=False)
    resume_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    resume_profile: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    interviews: Mapped[list["Interview"]] = relationship(
        back_populates="applicant", cascade="all, delete-orphan"
    )
