from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AuthRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=6, max_length=128)


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class StoreCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)


class StoreCreatedResponse(BaseModel):
    id: int
    name: str
    api_key: str


class WebhookOrderCreate(BaseModel):
    external_order_id: str = Field(min_length=1, max_length=100)
    customer_name: str = Field(min_length=1, max_length=120)
    amount: float = Field(gt=0)


class WebhookOrderResponse(BaseModel):
    id: int
    store_id: int
    idempotency_key: str
    external_order_id: str
    customer_name: str
    amount: float
    status: str
    duplicate: bool


class OrderPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    store_id: int
    idempotency_key: str
    external_order_id: str
    customer_name: str
    amount: float
    status: str
    created_at: datetime


class OrderStatusUpdate(BaseModel):
    status: Literal["received", "processed", "failed"]
