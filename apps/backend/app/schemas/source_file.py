from pydantic import BaseModel


class SourceFileOut(BaseModel):
    id: str
    project_id: str
    original_filename: str
    file_type: str
    file_sha256: str
    file_size: int
    import_status: str
    document_type: str = "unknown"
    parse_error: str | None = None
    parsed_at: str | None = None
    applied_template_id: str | None = None
    duplicate: bool = False
    transaction_count: int = 0
    created_at: str


class ParseFileOut(BaseModel):
    source_file_id: str
    file_type: str
    transaction_count: int
    review_count: int
    row_error_count: int
    import_status: str
    learned_template_id: str | None = None
    flow_request_sync: dict | None = None
    analysis_transaction_count: int | None = None
    cross_file_duplicate_count: int = 0
    dedupe_result: dict | None = None
