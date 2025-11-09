"""Pydantic schemas for request/response bodies."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class PostBase(BaseModel):
    id: str
    author_name: str
    caption: str
    status: str
    public_url: Optional[str] = None
    created_at: datetime


class PostListResponse(BaseModel):
    posts: list[PostBase]


class PostCreateResponse(BaseModel):
    post_id: str
    status: str
    message: str

