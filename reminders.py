"""Relances clients et fournisseurs (WhatsApp/SMS)."""
from __future__ import annotations

from config import AppConfig
from database import Database


class ReminderBuilder:
    def __init__(self, config: AppConfig, db: Database) -> None:
        self.config = config
        self.db = db

    def customer_reminder(self, customer_id: str) -> str:
        row = self.db.query_one(
            "SELECT name, nickname, phone FROM customers WHERE id=? AND merchant_id=?",
            (customer_id, self.config.merchant_id),
        )
        if row is None:
            raise ValueError("Client introuvable.")
        balance = self.db.query_one(
            """SELECT COALESCE(SUM(amount-paid_amount),0) AS due,
                      MIN(due_date) AS oldest_due
               FROM transactions
               WHERE merchant_id=? AND customer_id=? AND type='SALE_CREDIT'
                 AND status='ACTIVE' AND (amount-paid_amount) > 0""",
            (self.config.merchant_id, customer_id),
        )
        due = float(balance["due"]) if balance else 0.0
        if due <= 0:
            return f"Bonjour {row['name']}, votre compte est à jour. Merci de votre fidélité."
        oldest = balance["oldest_due"] or "—"
        name = row["nickname"] or row["name"]
        return (
            f"Bonjour {name}, 😊\n"
            f"Petit rappel amical : votre solde restant est de "
            f"{due:,.0f} {self.config.currency}.\n"
            f"Échéance la plus ancienne : {oldest}.\n"
            f"Merci de passer régler quand vous pouvez 🙏"
        ).replace(",", " ")

    def supplier_status(self, supplier_id: str) -> str:
        row = self.db.query_one(
            "SELECT name, phone FROM suppliers WHERE id=? AND merchant_id=?",
            (supplier_id, self.config.merchant_id),
        )
        if row is None:
            raise ValueError("Fournisseur introuvable.")
        balance = self.db.query_one(
            """SELECT COALESCE(SUM(amount-paid_amount),0) AS due,
                      MIN(due_date) AS next_due
               FROM transactions
               WHERE merchant_id=? AND supplier_id=? AND type='SUPPLIER_INVOICE'
                 AND status='ACTIVE' AND (amount-paid_amount) > 0""",
            (self.config.merchant_id, supplier_id),
        )
        due = float(balance["due"]) if balance else 0.0
        next_due = balance["next_due"] if balance else None
        return (
            f"Bonjour {row['name']}, point de situation :\n"
            f"Solde dû : {due:,.0f} {self.config.currency}\n"
            f"Prochaine échéance : {next_due or '—'}"
        ).replace(",", " ")