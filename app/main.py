from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import (
    create_access_token,
    generate_api_key,
    get_current_user,
    get_store_by_api_key,
    hash_api_key,
    hash_password,
    verify_password,
)
from app.database import get_db
from app.models import Store, User, WebhookOrder
from app.schemas import (
    AuthRequest,
    OrderPublic,
    OrderStatusUpdate,
    StoreCreate,
    StoreCreatedResponse,
    TokenResponse,
    UserPublic,
    WebhookOrderCreate,
    WebhookOrderResponse,
)

app = FastAPI(title="Order & Webhook Relay API")
PLAYGROUND_PATH = Path(__file__).resolve().parent / "playground.html"


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def serve_playground():
    return PLAYGROUND_PATH.read_text(encoding="utf-8")


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "database": "connected",
        "service": "webhook-relay",
    }


@app.post("/register", response_model=UserPublic, status_code=201)
def register(payload: AuthRequest, db: Session = Depends(get_db)):
    password_hash = hash_password(payload.password)
    user = User(username = payload.username, password_hash = password_hash)
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username already exists")
    return user

@app.post("/login", response_model=TokenResponse)
def login(payload: AuthRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = create_access_token(user.id)
    return {"access_token": token, "token_type": "bearer"}



@app.get("/me", response_model=UserPublic)
def read_me(current_user: User = Depends(get_current_user)):
    return current_user


@app.post("/stores", response_model=StoreCreatedResponse, status_code=201)
def create_store(
    payload: StoreCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    raw_key = generate_api_key()
    hash_key = hash_api_key(raw_key)
    store = Store(owner_id = current_user.id, name=payload.name, api_key_hash=hash_key)
    db.add(store)
    db.commit()
    db.refresh(store)
    return {"id": store.id, "name": store.name, "api_key": raw_key}


def _format_order_response(order: WebhookOrder, duplicate: bool) -> dict:
    return {
        "id": order.id,
        "store_id": order.store_id,
        "idempotency_key": order.idempotency_key,
        "external_order_id": order.external_order_id,
        "customer_name": order.customer_name,
        "amount": order.amount,
        "status": order.status,
        "duplicate": duplicate,
    }


@app.post("/webhooks/orders", response_model=WebhookOrderResponse, status_code=201)
def receive_order_webhook(
    payload: WebhookOrderCreate,
    response: Response,
    idempotency_key: str | None = Header(default=None),
    store: Store = Depends(get_store_by_api_key),
    db: Session = Depends(get_db),
):

    if not idempotency_key:
        raise  HTTPException(status_code=400, detail="Missing Idempotency-Key header")
    order = WebhookOrder(
        store_id = store.id,
        idempotency_key = idempotency_key,
        external_order_id = payload.external_order_id,
        customer_name = payload.customer_name,
        amount = payload.amount,
        raw_payload = payload.model_dump_json(),
    )
    db.add(order)
    try:
        db.commit()
        db.refresh(order)
        return _format_order_response(order, duplicate=False)
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(WebhookOrder).where(
                WebhookOrder.store_id == store.id,
                WebhookOrder.idempotency_key == idempotency_key,
            )
        )
        response.status_code = 200
        return _format_order_response(existing, duplicate=True)


@app.get("/orders", response_model=list[OrderPublic])
def list_my_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(WebhookOrder)
        .join(Store, WebhookOrder.store_id == Store.id)
        .where(Store.owner_id == current_user.id)
        .order_by(WebhookOrder.id.desc())
    )
    return db.scalars(stmt).all()

@app.patch("/orders/{order_id}/status", response_model=OrderPublic)
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    stmt = (
        select(WebhookOrder)
        .join(Store, WebhookOrder.store_id == Store.id)
        .where(WebhookOrder.id == order_id, Store.owner_id == current_user.id)
    )
    order = db.scalar(stmt)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    order.status = payload.status
    db.commit()
    db.refresh(order)
    return order
    