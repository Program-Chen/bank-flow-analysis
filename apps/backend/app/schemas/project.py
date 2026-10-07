from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    project_name: str = Field(min_length=1, max_length=120)
    project_code: str = Field(min_length=1, max_length=80)
    description: str | None = None
    investigation_start_date: str | None = None
    investigation_end_date: str | None = None


class ProjectUpdate(BaseModel):
    project_name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    investigation_start_date: str | None = None
    investigation_end_date: str | None = None
    status: str | None = None


class ProjectOut(BaseModel):
    id: str
    project_name: str
    project_code: str
    description: str | None = None
    investigation_start_date: str | None = None
    investigation_end_date: str | None = None
    status: str
    created_at: str
    updated_at: str
    source_file_count: int = 0
    transaction_count: int = 0
    pending_review_count: int = 0
    risk_clue_count: int = 0
    last_activity_at: str | None = None
