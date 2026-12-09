"""Export JSON/CSV pour Apex."""
from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from config import AppConfig
from database import Database
from analytics import Analytics


class Exporter:
    def __init__(self, config: AppConfig, db: Database) -> None:
        self.config = config
        self.db = db

    def build_apex_payload(self) -> dict:
        m = self.config.merchant_id
        customers = [dict(r) for r in self.db.query(
            "SELECT * FROM customers WHERE merchant_id=?", (m,))]
        suppliers = [dict(r) for r in self.db.query(
            "SELECT * FROM suppliers WHERE merchant_id=?", (m,))]
        products = [dict(r) for r in self.db.query(
            "SELECT * FROM products WHERE merchant_id=?", (m,))]
        transactions = [dict(r) for r in self.db.query(
            "SELECT * FROM transactions WHERE merchant_id=? ORDER BY occurred_at", (m,))]
        payments = [dict(r) for r in self.db.query(
            "SELECT * FROM payments WHERE merchant_id=? ORDER BY occurred_at", (m,))]
        stock = [dict(r) for r in self.db.query(
            "SELECT * FROM stock_movements WHERE merchant_id=? ORDER BY occurred_at", (m,))]

        indicators = Analytics(self.config, self.db).apex_indicators()

        return {
            "merchant_id": m,
            "schema_version": 1,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "indicators": indicators,
            "entities": {
                "customers": customers,
                "suppliers": suppliers,
                "products": products,
                "transactions": transactions,
                "payments": payments,
                "stock_movements": stock,
            },
        }

    def export_json(self, path: Path | str) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = self.build_apex_payload()
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def export_csv(self, dir_path: Path | str) -> list[Path]:
        dir_path = Path(dir_path)
        dir_path.mkdir(parents=True, exist_ok=True)
        m = self.config.merchant_id
        outputs = []

        def dump(table: str, filename: str) -> None:
            rows = self.db.query(f"SELECT * FROM {table} WHERE merchant_id=?", (m,))
            file = dir_path / filename
            with file.open("w", newline="", encoding="utf-8") as f:
                if rows:
                    writer = csv.DictWriter(f, fieldnames=rows[0].keys())
                    writer.writeheader()
                    for r in rows:
                        writer.writerow(dict(r))
            outputs.append(file)

        for table, fname in [
            ("customers", "customers.csv"),
            ("suppliers", "suppliers.csv"),
            ("products", "products.csv"),
            ("transactions", "transactions.csv"),
            ("payments", "payments.csv"),
            ("stock_movements", "stock_movements.csv"),
        ]:
            dump(table, fname)
        return outputs