"""Shared request models for the official Asaas checkout."""
from pydantic import BaseModel, Field


class CheckoutPlan(BaseModel):
    plan_code: str = Field(min_length=1, max_length=32)
