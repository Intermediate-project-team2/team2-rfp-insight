"""login 요청과 consultant 응답. 형식은 docs/API.md 2~4번."""

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=1)
    password: str = Field(min_length=1)


class Consultant(BaseModel):
    consultant_id: int
    name: str
    email: str
