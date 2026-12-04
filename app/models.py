"""Public NovaTel API models."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, StringConstraints


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]
    conversation_id: UUID


class ChatResponse(BaseModel):
    response: str
    conversation_id: UUID
    latency_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None


class HealthResponse(BaseModel):
    status: Literal["healthy", "unavailable"]
