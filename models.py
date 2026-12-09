"""Modèles typés (dataclasses)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return str(uuid4())


class TxType(str, Enum):
    SALE_CASH = "SALE_CASH"
    SALE_CREDIT = "SALE_CREDIT"
    SUPPLIER_INVOICE = "SUPPLIER_INVOICE"
    EXPENSE = "EXPENSE"


class TxStatus(str, Enum):
    ACTIVE = "ACTIVE"
    CANCELLED = "CANCELLED"
    CORRECTED = "CORRECTED"


class StockMove(str, Enum):
    IN = "IN"
    OUT = "OUT"
    ADJUST = "ADJUST"


@dataclass
class Customer:
    id: str = field(default_factory=new_id)
    merchant_id: str = ""
    name: str = ""
    nickname: str | None = None
    phone: str | None = None
    address: str | None = None
    notes: str | None = None
    status: str = "ACTIVE"
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)


@dataclass
class Supplier:
    id: str = field(default_factory=new_id)
    merchant_id: str = ""
    name: str = ""
    phone: str | None = None
    address: str | None = None
    notes: str | None = None
    status: str = "ACTIVE"
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)


@dataclass
class Product:
    id: str = field(default_factory=new_id)
    merchant_id: str = ""
    name: str = ""
    sku: str | None = None
    unit: str = "unit"
    unit_cost: float = 0.0
    unit_price: float = 0.0
    stock_qty: float = 0.0
    low_stock_threshold: float = 5.0
    status: str = "ACTIVE"
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)


@dataclass
class TransactionLine:
    product_id: str
    quantity: float
    unit_price: float
    id: str = field(default_factory=new_id)
    transaction_id: str = ""


@dataclass
class Transaction:
    id: str = field(default_factory=new_id)
    merchant_id: str = ""
    type: str = TxType.SALE_CASH.value
    customer_id: str | None = None
    supplier_id: str | None = None
    amount: float = 0.0
    paid_amount: float = 0.0
    due_date: str | None = None
    reference_id: str | None = None
    description: str | None = None
    status: str = TxStatus.ACTIVE.value
    correction_of: str | None = None
    cancel_reason: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    occurred_at: str = field(default_factory=utc_now)
    lines: list[TransactionLine] = field(default_factory=list)


@dataclass
class Payment:
    id: str = field(default_factory=new_id)
    merchant_id: str = ""
    transaction_id: str | None = None
    customer_id: str | None = None
    supplier_id: str | None = None
    amount: float = 0.0
    method: str | None = None
    notes: str | None = None
    status: str = TxStatus.ACTIVE.value
    correction_of: str | None = None
    cancel_reason: str | None = None
    created_at: str = field(default_factory=utc_now)
    occurred_at: str = field(default_factory=utc_now)