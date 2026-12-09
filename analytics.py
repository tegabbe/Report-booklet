"""Tableau de bord et indicateurs Apex."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from config import AppConfig
from database import Database


class Analytics:
    def __init__(self, config: AppConfig, db: Database) -> None:
        self.config = config
        self.db = db

    def daily_summary(self, day: date | None = None) -> dict[str, Any]:
        d = day or date.today()
        start = datetime.combine(d, datetime.min.time(), tzinfo=timezone.utc).isoformat()
        end = datetime.combine(d, datetime.max.time(), tzinfo=timezone.utc).isoformat()
        m = self.config.merchant_id

        sales_cash = self._scalar(
            "SELECT COALESCE(SUM(amount),0) FROM transactions "
            "WHERE merchant_id=? AND type='SALE_CASH' AND status='ACTIVE' "
            "AND occurred_at BETWEEN ? AND ?", (m, start, end),
        )
        sales_credit = self._scalar(
            "SELECT COALESCE(SUM(amount),0) FROM transactions "
            "WHERE merchant_id=? AND type='SALE_CREDIT' AND status='ACTIVE' "
            "AND occurred_at BETWEEN ? AND ?", (m, start, end),
        )
        customer_payments = self._scalar(
            "SELECT COALESCE(SUM(amount),0) FROM payments "
            "WHERE merchant_id=? AND status='ACTIVE' AND customer_id IS NOT NULL "
            "AND occurred_at BETWEEN ? AND ?", (m, start, end),
        )
        supplier_payments = self._scalar(
            "SELECT COALESCE(SUM(amount),0) FROM payments "
            "WHERE merchant_id=? AND status='ACTIVE' AND supplier_id IS NOT NULL "
            "AND occurred_at BETWEEN ? AND ?", (m, start, end),
        )
        expenses = self._scalar(
            "SELECT COALESCE(SUM(amount),0) FROM payments "
            "WHERE merchant_id=? AND status='ACTIVE' AND customer_id IS NULL "
            "AND supplier_id IS NULL AND occurred_at BETWEEN ? AND ?",
            (m, start, end),
        )
        receivables = self._scalar(
            "SELECT COALESCE(SUM(amount-paid_amount),0) FROM transactions "
            "WHERE merchant_id=? AND type='SALE_CREDIT' AND status='ACTIVE' "
            "AND (amount-paid_amount)>0", (m,),
        )
        payables = self._scalar(
            "SELECT COALESCE(SUM(amount-paid_amount),0) FROM transactions "
            "WHERE merchant_id=? AND type='SUPPLIER_INVOICE' AND status='ACTIVE' "
            "AND (amount-paid_amount)>0", (m,),
        )

        cash_in = sales_cash + customer_payments
        cash_out = supplier_payments + expenses

        return {
            "date": d.isoformat(),
            "sales_cash": round(sales_cash, 2),
            "sales_credit": round(sales_credit, 2),
            "sales_total": round(sales_cash + sales_credit, 2),
            "customer_payments": round(customer_payments, 2),
            "supplier_payments": round(supplier_payments, 2),
            "expenses": round(expenses, 2),
            "cash_in": round(cash_in, 2),
            "cash_out": round(cash_out, 2),
            "net_cash": round(cash_in - cash_out, 2),
            "receivables_open": round(receivables, 2),
            "payables_open": round(payables, 2),
            "overdue_customers": self._overdue_customers(),
            "low_stock": self._low_stock_count(),
        }

    def _scalar(self, sql: str, params: tuple) -> float:
        row = self.db.query_one(sql, params)
        return float(row[0]) if row else 0.0

    def _overdue_customers(self) -> list[dict]:
        threshold = (
            datetime.now(timezone.utc) - timedelta(days=self.config.overdue_days_threshold)
        ).date().isoformat()
        rows = self.db.query(
            """SELECT c.id AS customer_id, c.name, c.phone,
                      SUM(t.amount - t.paid_amount) AS due,
                      MIN(t.due_date) AS oldest_due
               FROM transactions t
               JOIN customers c ON c.id = t.customer_id
               WHERE t.merchant_id=? AND t.type='SALE_CREDIT'
                 AND t.status='ACTIVE' AND (t.amount - t.paid_amount) > 0
                 AND t.due_date IS NOT NULL AND t.due_date <= ?
               GROUP BY c.id, c.name, c.phone
               ORDER BY due DESC""",
            (self.config.merchant_id, threshold),
        )
        return [dict(r) for r in rows]

    def _low_stock_count(self) -> int:
        row = self.db.query_one(
            """SELECT COUNT(*) FROM products
               WHERE merchant_id=? AND status='ACTIVE'
                 AND stock_qty <= low_stock_threshold""",
            (self.config.merchant_id,),
        )
        return int(row[0]) if row else 0

    def apex_indicators(self) -> dict[str, Any]:
        m = self.config.merchant_id
        row = self.db.query_one(
            """SELECT COUNT(DISTINCT substr(occurred_at,1,10)) AS days
               FROM transactions
               WHERE merchant_id=? AND occurred_at >= datetime('now','-30 days')""",
            (m,),
        )
        active_days_30 = int(row["days"]) if row else 0
        regularity = round(active_days_30 / 30.0, 3)

        sales_30 = self._scalar(
            "SELECT COALESCE(SUM(amount),0) FROM transactions "
            "WHERE merchant_id=? AND type IN ('SALE_CASH','SALE_CREDIT') "
            "AND status='ACTIVE' AND occurred_at >= datetime('now','-30 days')", (m,),
        )
        cashin_30 = self._scalar(
            "SELECT COALESCE(SUM(amount),0) FROM payments "
            "WHERE merchant_id=? AND status='ACTIVE' AND customer_id IS NOT NULL "
            "AND occurred_at >= datetime('now','-30 days')", (m,),
        ) + self._scalar(
            "SELECT COALESCE(SUM(amount),0) FROM transactions "
            "WHERE merchant_id=? AND type='SALE_CASH' AND status='ACTIVE' "
            "AND occurred_at >= datetime('now','-30 days')", (m,),
        )
        collection_ratio = round(cashin_30 / sales_30, 3) if sales_30 > 0 else 0.0

        row = self.db.query_one(
            """SELECT AVG(julianday('now') - julianday(COALESCE(due_date, occurred_at)))
               FROM transactions
               WHERE merchant_id=? AND type='SALE_CREDIT' AND status='ACTIVE'
                 AND (amount-paid_amount) > 0""",
            (m,),
        )
        receivables_age = round(float(row[0]), 2) if row and row[0] is not None else 0.0

        receivables = self._scalar(
            "SELECT COALESCE(SUM(amount-paid_amount),0) FROM transactions "
            "WHERE merchant_id=? AND type='SALE_CREDIT' AND status='ACTIVE' "
            "AND (amount-paid_amount)>0", (m,),
        )
        payables = self._scalar(
            "SELECT COALESCE(SUM(amount-paid_amount),0) FROM transactions "
            "WHERE merchant_id=? AND type='SUPPLIER_INVOICE' AND status='ACTIVE' "
            "AND (amount-paid_amount)>0", (m,),
        )
        leverage = round(payables / receivables, 3) if receivables > 0 else None

        total_tx = self._scalar("SELECT COUNT(*) FROM transactions WHERE merchant_id=?", (m,))
        cancelled = self._scalar(
            "SELECT COUNT(*) FROM transactions WHERE merchant_id=? AND status='CANCELLED'", (m,),
        )
        cancel_rate = round(cancelled / total_tx, 3) if total_tx > 0 else 0.0

        return {
            "merchant_id": m,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "schema_version": 1,
            "activity": {
                "active_days_30": active_days_30,
                "regularity_score": regularity,
                "total_transactions": int(total_tx),
                "cancellation_rate": cancel_rate,
            },
            "flows": {
                "sales_30d": round(sales_30, 2),
                "cash_in_30d": round(cashin_30, 2),
                "collection_ratio": collection_ratio,
            },
            "risk": {
                "receivables_open": round(receivables, 2),
                "payables_open": round(payables, 2),
                "receivables_age_days": receivables_age,
                "leverage_ratio": leverage,
            },
        }