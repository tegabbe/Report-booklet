"""Cœur métier : clients, fournisseurs, produits, ventes, paiements."""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from config import AppConfig
from database import Database
from models import (
    Customer, Payment, Product, Supplier, Transaction, TransactionLine,
    TxStatus, TxType, StockMove, new_id, utc_now,
)


class ServiceError(Exception):
    """Erreur métier."""


class ReportBookletService:
    def __init__(self, config: AppConfig, db: Database) -> None:
        self.config = config
        self.db = db

    def _audit(self, entity: str, entity_id: str, action: str, payload: dict | None = None) -> None:
        self.db.execute(
            """INSERT INTO audit_log(id, merchant_id, entity, entity_id, action, payload, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (new_id(), self.config.merchant_id, entity, entity_id, action,
             json.dumps(payload or {}, ensure_ascii=False), utc_now()),
        )

    # ---------------- Clients ----------------
    def create_customer(self, name: str, nickname: str | None = None,
                        phone: str | None = None, address: str | None = None,
                        notes: str | None = None) -> Customer:
        if not name.strip():
            raise ServiceError("Le nom du client est obligatoire.")
        c = Customer(merchant_id=self.config.merchant_id, name=name.strip(),
                     nickname=nickname, phone=phone, address=address, notes=notes)
        with self.db.transaction() as conn:
            conn.execute(
                """INSERT INTO customers(id, merchant_id, name, nickname, phone, address,
                                          notes, created_at, updated_at, status)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (c.id, c.merchant_id, c.name, c.nickname, c.phone, c.address,
                 c.notes, c.created_at, c.updated_at, c.status),
            )
            self._audit("customer", c.id, "CREATE", {"name": c.name})
        return c

    def search_customers(self, query: str, limit: int = 30) -> list[dict]:
        q = f"%{query.strip()}%"
        rows = self.db.query(
            """SELECT id, name, nickname, phone, address
               FROM customers
               WHERE merchant_id=? AND status='ACTIVE'
                 AND (name LIKE ? OR COALESCE(nickname,'') LIKE ?
                      OR COALESCE(phone,'') LIKE ? OR id LIKE ?)
               ORDER BY name LIMIT ?""",
            (self.config.merchant_id, q, q, q, q, limit),
        )
        return [dict(r) for r in rows]

    def customer_balance(self, customer_id: str) -> float:
        row = self.db.query_one(
            """SELECT COALESCE(SUM(amount - paid_amount), 0) AS due
               FROM transactions
               WHERE merchant_id=? AND customer_id=?
                 AND type='SALE_CREDIT' AND status='ACTIVE'
                 AND (amount - paid_amount) > 0""",
            (self.config.merchant_id, customer_id),
        )
        return float(row["due"]) if row else 0.0

    # ---------------- Fournisseurs ----------------
    def create_supplier(self, name: str, phone: str | None = None,
                        address: str | None = None, notes: str | None = None) -> Supplier:
        if not name.strip():
            raise ServiceError("Le nom du fournisseur est obligatoire.")
        s = Supplier(merchant_id=self.config.merchant_id, name=name.strip(),
                     phone=phone, address=address, notes=notes)
        with self.db.transaction() as conn:
            conn.execute(
                """INSERT INTO suppliers(id, merchant_id, name, phone, address,
                                          notes, created_at, updated_at, status)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (s.id, s.merchant_id, s.name, s.phone, s.address,
                 s.notes, s.created_at, s.updated_at, s.status),
            )
            self._audit("supplier", s.id, "CREATE", {"name": s.name})
        return s

    def search_suppliers(self, query: str, limit: int = 30) -> list[dict]:
        q = f"%{query.strip()}%"
        rows = self.db.query(
            """SELECT id, name, phone, address
               FROM suppliers
               WHERE merchant_id=? AND status='ACTIVE'
                 AND (name LIKE ? OR COALESCE(phone,'') LIKE ? OR id LIKE ?)
               ORDER BY name LIMIT ?""",
            (self.config.merchant_id, q, q, q, limit),
        )
        return [dict(r) for r in rows]

    def supplier_balance(self, supplier_id: str) -> float:
        row = self.db.query_one(
            """SELECT COALESCE(SUM(amount - paid_amount), 0) AS due
               FROM transactions
               WHERE merchant_id=? AND supplier_id=?
                 AND type='SUPPLIER_INVOICE' AND status='ACTIVE'
                 AND (amount - paid_amount) > 0""",
            (self.config.merchant_id, supplier_id),
        )
        return float(row["due"]) if row else 0.0

    # ---------------- Produits ----------------
    def create_product(self, name: str, unit_price: float, unit_cost: float = 0.0,
                       sku: str | None = None, unit: str = "unit",
                       initial_stock: float = 0.0,
                       low_stock_threshold: float | None = None) -> Product:
        if not name.strip():
            raise ServiceError("Le nom du produit est obligatoire.")
        p = Product(
            merchant_id=self.config.merchant_id, name=name.strip(), sku=sku, unit=unit,
            unit_cost=unit_cost, unit_price=unit_price, stock_qty=initial_stock,
            low_stock_threshold=low_stock_threshold if low_stock_threshold is not None
                                else self.config.low_stock_threshold,
        )
        with self.db.transaction() as conn:
            conn.execute(
                """INSERT INTO products(id, merchant_id, name, sku, unit, unit_cost,
                                         unit_price, stock_qty, low_stock_threshold,
                                         created_at, updated_at, status)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (p.id, p.merchant_id, p.name, p.sku, p.unit, p.unit_cost,
                 p.unit_price, p.stock_qty, p.low_stock_threshold,
                 p.created_at, p.updated_at, p.status),
            )
            if initial_stock > 0:
                conn.execute(
                    """INSERT INTO stock_movements(id, merchant_id, product_id, movement_type,
                                                   quantity, unit_cost, reference_id, notes,
                                                   created_at, occurred_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (new_id(), p.merchant_id, p.id, StockMove.IN.value,
                     initial_stock, unit_cost, None, "Stock initial", utc_now(), utc_now()),
                )
            self._audit("product", p.id, "CREATE", {"name": p.name})
        return p

    def search_products(self, query: str, limit: int = 30) -> list[dict]:
        q = f"%{query.strip()}%"
        rows = self.db.query(
            """SELECT id, name, sku, unit, unit_price, stock_qty, low_stock_threshold
               FROM products
               WHERE merchant_id=? AND status='ACTIVE'
                 AND (name LIKE ? OR COALESCE(sku,'') LIKE ?)
               ORDER BY name LIMIT ?""",
            (self.config.merchant_id, q, q, limit),
        )
        return [dict(r) for r in rows]

    def low_stock_alerts(self) -> list[dict]:
        rows = self.db.query(
            """SELECT id, name, stock_qty, low_stock_threshold, unit
               FROM products
               WHERE merchant_id=? AND status='ACTIVE'
                 AND stock_qty <= low_stock_threshold
               ORDER BY stock_qty ASC""",
            (self.config.merchant_id,),
        )
        return [dict(r) for r in rows]

    def _apply_stock(self, conn, product_id: str, movement: StockMove,
                     qty: float, unit_cost: float | None, ref_id: str | None,
                     notes: str | None = None) -> None:
        row = conn.execute("SELECT stock_qty FROM products WHERE id=?", (product_id,)).fetchone()
        if row is None:
            raise ServiceError(f"Produit introuvable : {product_id}")
        delta = qty if movement == StockMove.IN else -qty if movement == StockMove.OUT else qty
        new_qty = float(row["stock_qty"]) + delta
        if new_qty < 0:
            raise ServiceError(f"Stock insuffisant pour {product_id}.")
        conn.execute(
            "UPDATE products SET stock_qty=?, updated_at=? WHERE id=?",
            (new_qty, utc_now(), product_id),
        )
        conn.execute(
            """INSERT INTO stock_movements(id, merchant_id, product_id, movement_type,
                                            quantity, unit_cost, reference_id, notes,
                                            created_at, occurred_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (new_id(), self.config.merchant_id, product_id, movement.value,
             qty, unit_cost, ref_id, notes, utc_now(), utc_now()),
        )

    # ---------------- Ventes ----------------
    def record_sale(self, *, customer_id: str | None, lines: list[TransactionLine],
                    paid_amount: float = 0.0, credit: bool = False,
                    due_date: str | None = None, description: str | None = None) -> Transaction:
        if not lines:
            raise ServiceError("Une vente doit avoir au moins une ligne.")
        total = sum(l.quantity * l.unit_price for l in lines)
        if credit and not customer_id:
            raise ServiceError("Vente à crédit : un client est obligatoire.")
        if not credit:
            paid_amount = total

        tx = Transaction(
            merchant_id=self.config.merchant_id,
            type=TxType.SALE_CREDIT.value if credit else TxType.SALE_CASH.value,
            customer_id=customer_id,
            amount=total,
            paid_amount=min(paid_amount, total),
            due_date=due_date,
            description=description,
        )
        with self.db.transaction() as conn:
            conn.execute(
                """INSERT INTO transactions(id, merchant_id, type, customer_id, supplier_id,
                                             amount, paid_amount, due_date, reference_id,
                                             description, status, correction_of, cancel_reason,
                                             created_at, updated_at, occurred_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (tx.id, tx.merchant_id, tx.type, tx.customer_id, tx.supplier_id,
                 tx.amount, tx.paid_amount, tx.due_date, tx.reference_id,
                 tx.description, tx.status, tx.correction_of, tx.cancel_reason,
                 tx.created_at, tx.updated_at, tx.occurred_at),
            )
            for line in lines:
                conn.execute(
                    """INSERT INTO transaction_lines(id, transaction_id, product_id, quantity, unit_price)
                       VALUES (?,?,?,?,?)""",
                    (line.id, tx.id, line.product_id, line.quantity, line.unit_price),
                )
                self._apply_stock(conn, line.product_id, StockMove.OUT, line.quantity,
                                  None, tx.id, notes="Sortie vente")
                tx.lines.append(line)
            self._audit("transaction", tx.id, "CREATE", {"amount": total, "type": tx.type})
        return tx

    # ---------------- Factures fournisseur ----------------
    def record_supplier_invoice(self, *, supplier_id: str, amount: float,
                                due_date: str | None = None,
                                description: str | None = None) -> Transaction:
        if amount <= 0:
            raise ServiceError("Montant de facture invalide.")
        tx = Transaction(
            merchant_id=self.config.merchant_id,
            type=TxType.SUPPLIER_INVOICE.value,
            supplier_id=supplier_id,
            amount=amount,
            due_date=due_date,
            description=description,
        )
        with self.db.transaction() as conn:
            conn.execute(
                """INSERT INTO transactions(id, merchant_id, type, customer_id, supplier_id,
                                             amount, paid_amount, due_date, reference_id,
                                             description, status, correction_of, cancel_reason,
                                             created_at, updated_at, occurred_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (tx.id, tx.merchant_id, tx.type, tx.customer_id, tx.supplier_id,
                 tx.amount, tx.paid_amount, tx.due_date, tx.reference_id,
                 tx.description, tx.status, tx.correction_of, tx.cancel_reason,
                 tx.created_at, tx.updated_at, tx.occurred_at),
            )
            self._audit("transaction", tx.id, "CREATE", {"amount": amount})
        return tx

    # ---------------- Paiements ----------------
    def record_customer_payment(self, *, customer_id: str, transaction_id: str | None,
                                amount: float, method: str | None = None,
                                notes: str | None = None) -> Payment:
        if amount <= 0:
            raise ServiceError("Montant du paiement invalide.")
        due = self.customer_balance(customer_id)
        if amount > due + 1e-6:
            raise ServiceError(f"Paiement ({amount}) supérieur au solde dû ({due:.2f}).")
        with self.db.transaction() as conn:
            pay = Payment(merchant_id=self.config.merchant_id,
                          transaction_id=transaction_id, customer_id=customer_id,
                          amount=amount, method=method, notes=notes)
            conn.execute(
                """INSERT INTO payments(id, merchant_id, transaction_id, customer_id,
                                         supplier_id, amount, method, notes, status,
                                         correction_of, cancel_reason, created_at, occurred_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pay.id, pay.merchant_id, pay.transaction_id, pay.customer_id,
                 pay.supplier_id, pay.amount, pay.method, pay.notes, pay.status,
                 pay.correction_of, pay.cancel_reason, pay.created_at, pay.occurred_at),
            )
            self._allocate_customer_payment(conn, customer_id, amount, transaction_id)
            self._audit("payment", pay.id, "CREATE", {"amount": amount})
        return pay

    def _allocate_customer_payment(self, conn, customer_id: str, amount: float,
                                   preferred_tx: str | None) -> None:
        rows = conn.execute(
            """SELECT id, amount, paid_amount, due_date
               FROM transactions
               WHERE merchant_id=? AND customer_id=?
                 AND type='SALE_CREDIT' AND status='ACTIVE'
                 AND (amount - paid_amount) > 0
               ORDER BY COALESCE(due_date, occurred_at) ASC""",
            (self.config.merchant_id, customer_id),
        ).fetchall()
        remaining = amount
        ordered = sorted(rows, key=lambda r: (r["id"] != preferred_tx, r["due_date"] or ""))
        for row in ordered:
            if remaining <= 1e-9:
                break
            open_amt = float(row["amount"]) - float(row["paid_amount"])
            pay = min(open_amt, remaining)
            conn.execute(
                "UPDATE transactions SET paid_amount = paid_amount + ?, updated_at = ? WHERE id = ?",
                (pay, utc_now(), row["id"]),
            )
            remaining -= pay
        if remaining > 1e-6:
            raise ServiceError("Allocation impossible : solde incohérent.")

    def record_supplier_payment(self, *, supplier_id: str, amount: float,
                                transaction_id: str | None = None,
                                method: str | None = None,
                                notes: str | None = None) -> Payment:
        if amount <= 0:
            raise ServiceError("Montant invalide.")
        due = self.supplier_balance(supplier_id)
        if amount > due + 1e-6:
            raise ServiceError(f"Paiement ({amount}) supérieur à la dette ({due:.2f}).")
        with self.db.transaction() as conn:
            pay = Payment(merchant_id=self.config.merchant_id,
                          transaction_id=transaction_id, supplier_id=supplier_id,
                          amount=amount, method=method, notes=notes)
            conn.execute(
                """INSERT INTO payments(id, merchant_id, transaction_id, customer_id,
                                         supplier_id, amount, method, notes, status,
                                         correction_of, cancel_reason, created_at, occurred_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pay.id, pay.merchant_id, pay.transaction_id, pay.customer_id,
                 pay.supplier_id, pay.amount, pay.method, pay.notes, pay.status,
                 pay.correction_of, pay.cancel_reason, pay.created_at, pay.occurred_at),
            )
            rows = conn.execute(
                """SELECT id, amount, paid_amount FROM transactions
                   WHERE merchant_id=? AND supplier_id=?
                     AND type='SUPPLIER_INVOICE' AND status='ACTIVE'
                     AND (amount - paid_amount) > 0
                   ORDER BY COALESCE(due_date, occurred_at) ASC""",
                (self.config.merchant_id, supplier_id),
            ).fetchall()
            remaining = amount
            for row in rows:
                if remaining <= 1e-9:
                    break
                open_amt = float(row["amount"]) - float(row["paid_amount"])
                pay_amt = min(open_amt, remaining)
                conn.execute(
                    "UPDATE transactions SET paid_amount = paid_amount + ?, updated_at = ? WHERE id = ?",
                    (pay_amt, utc_now(), row["id"]),
                )
                remaining -= pay_amt
            self._audit("payment", pay.id, "CREATE", {"amount": amount, "supplier": True})
        return pay

    def record_expense(self, *, amount: float, description: str,
                       method: str | None = "CASH") -> Payment:
        if amount <= 0:
            raise ServiceError("Montant invalide.")
        with self.db.transaction() as conn:
            pay = Payment(merchant_id=self.config.merchant_id, amount=amount,
                          method=method, notes=description)
            conn.execute(
                """INSERT INTO payments(id, merchant_id, transaction_id, customer_id,
                                         supplier_id, amount, method, notes, status,
                                         correction_of, cancel_reason, created_at, occurred_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pay.id, pay.merchant_id, None, None, None, pay.amount,
                 pay.method, pay.notes, pay.status, pay.correction_of,
                 pay.cancel_reason, pay.created_at, pay.occurred_at),
            )
            conn.execute(
                """INSERT INTO transactions(id, merchant_id, type, customer_id, supplier_id,
                                             amount, paid_amount, due_date, reference_id,
                                             description, status, correction_of, cancel_reason,
                                             created_at, updated_at, occurred_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (new_id(), self.config.merchant_id, TxType.EXPENSE.value, None, None,
                 amount, amount, None, pay.id, description, TxStatus.ACTIVE.value,
                 None, None, utc_now(), utc_now(), utc_now()),
            )
            self._audit("expense", pay.id, "CREATE", {"amount": amount})
        return pay

    # ---------------- Annulation ----------------
    def cancel_transaction(self, transaction_id: str, reason: str) -> None:
        if not reason.strip():
            raise ServiceError("Motif obligatoire.")
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT status FROM transactions WHERE id=? AND merchant_id=?",
                (transaction_id, self.config.merchant_id),
            ).fetchone()
            if row is None:
                raise ServiceError("Transaction introuvable.")
            if row["status"] != TxStatus.ACTIVE.value:
                raise ServiceError("Seule une ACTIVE peut être annulée.")
            conn.execute(
                "UPDATE transactions SET status=?, cancel_reason=?, updated_at=? WHERE id=?",
                (TxStatus.CANCELLED.value, reason.strip(), utc_now(), transaction_id),
            )
            lines = conn.execute(
                "SELECT product_id, quantity FROM transaction_lines WHERE transaction_id=?",
                (transaction_id,),
            ).fetchall()
            for l in lines:
                self._apply_stock(conn, l["product_id"], StockMove.IN,
                                  float(l["quantity"]), None, transaction_id,
                                  notes="Annulation vente")
            self._audit("transaction", transaction_id, "CANCEL", {"reason": reason})

    # ---------------- Sauvegarde ----------------
    def backup_database(self) -> Path:
        self.config.ensure_dirs()
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        target = self.config.backup_dir / f"report_booklet_{ts}.sqlite3"
        with self.db.transaction() as conn:
            conn.execute("PRAGMA wal_checkpoint(FULL)")
        shutil.copy2(self.config.db_path, target)
        return target