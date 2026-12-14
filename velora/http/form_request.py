"""Pydantic v2 FormRequest combining schema validation with Laravel authorize()."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from pydantic import BaseModel, ConfigDict


class FormRequest(BaseModel):
    """Subclass this with Pydantic fields and override `authorize(self, request, user)`."""

    model_config = ConfigDict(extra="ignore")

    def authorize(self, request: Request, user: Any) -> bool:
        return True

    def validated(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)
