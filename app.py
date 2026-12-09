"""Serveur Flask — Report Booklet, mode réel."""
from __future__ import annotations

from flask import Flask, render_template, request, jsonify


from config import AppConfig
from database import Database
from services import ReportBookletService, ServiceError
from analytics import Analytics
from reminders import ReminderBuilder
from export import Exporter
from models import TransactionLine


# ---------------- Initialisation ----------------
config = AppConfig.from_env()
config.ensure_dirs()

db = Database(config.db_path)
db.initialize(config.merchant_id, config.merchant_name)

svc = ReportBookletService(config, db)
ana = Analytics(config, db)
rem = ReminderBuilder(config, db)
exp = Exporter(config, db)

app = Flask(__name__, template_folder="templates", static_folder="static")


# ---------------- Page principale ----------------
@app.route("/")
def home():
    summary = ana.daily_summary()
    return render_template("index.html", summary=summary, currency=config.currency)


# ---------------- Clients ----------------
@app.route("/api/customers", methods=["GET"])
def list_customers():
    q = request.args.get("q", "").strip()
    if q:
        return jsonify(svc.search_customers(q))
    rows = db.query(
        "SELECT id, name, nickname, phone FROM customers "
        "WHERE merchant_id=? AND status='ACTIVE' ORDER BY name LIMIT 200",
        (config.merchant_id,),
    )
    return jsonify([dict(r) for r in rows])


@app.route("/api/customers", methods=["POST"])
def create_customer():
    data = request.get_json() or {}
    try:
        c = svc.create_customer(
            name=data.get("name", ""),
            nickname=data.get("nickname"),
            phone=data.get("phone"),
            address=data.get("address"),
            notes=data.get("notes"),
        )
        return jsonify({"ok": True, "id": c.id, "name": c.name})
    except ServiceError as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.route("/api/customers/<cid>/balance")
def customer_balance(cid):
    return jsonify({"customer_id": cid, "balance": svc.customer_balance(cid)})


@app.route("/api/customers/<cid>/reminder")
def customer_reminder(cid):
    try:
        return jsonify({"ok": True, "text": rem.customer_reminder(cid)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


# ---------------- Produits ----------------
@app.route("/api/products", methods=["GET"])
def list_products():
    q = request.args.get("q", "").strip()
    if q:
        return jsonify(svc.search_products(q))
    rows = db.query(
        "SELECT id, name, sku, unit_price, stock_qty, low_stock_threshold "
        "FROM products WHERE merchant_id=? AND status='ACTIVE' ORDER BY name LIMIT 200",
        (config.merchant_id,),
    )
    return jsonify([dict(r) for r in rows])


@app.route("/api/products", methods=["POST"])
def create_product():
    data = request.get_json() or {}
    try:
        p = svc.create_product(
            name=data.get("name", ""),
            unit_price=float(data.get("unit_price", 0)),
            unit_cost=float(data.get("unit_cost", 0)),
            sku=data.get("sku"),
            unit=data.get("unit", "unit"),
            initial_stock=float(data.get("initial_stock", 0)),
        )
        return jsonify({"ok": True, "id": p.id, "name": p.name})
    except (ServiceError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400


# ---------------- Fournisseurs ----------------
@app.route("/api/suppliers", methods=["GET"])
def list_suppliers():
    q = request.args.get("q", "").strip()
    if q:
        return jsonify(svc.search_suppliers(q))
    rows = db.query(
        "SELECT id, name, phone FROM suppliers "
        "WHERE merchant_id=? AND status='ACTIVE' ORDER BY name LIMIT 200",
        (config.merchant_id,),
    )
    return jsonify([dict(r) for r in rows])


@app.route("/api/suppliers", methods=["POST"])
def create_supplier():
    data = request.get_json() or {}
    try:
        s = svc.create_supplier(
            name=data.get("name", ""),
            phone=data.get("phone"),
            address=data.get("address"),
            notes=data.get("notes"),
        )
        return jsonify({"ok": True, "id": s.id, "name": s.name})
    except ServiceError as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.route("/api/suppliers/<sid>/balance")
def supplier_balance(sid):
    return jsonify({"supplier_id": sid, "balance": svc.supplier_balance(sid)})


@app.route("/api/suppliers/<sid>/reminder")
def supplier_status(sid):
    try:
        return jsonify({"ok": True, "text": rem.supplier_status(sid)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


# ---------------- Ventes ----------------
@app.route("/api/sales", methods=["POST"])
def create_sale():
    data = request.get_json() or {}
    try:
        lines = [
            TransactionLine(
                product_id=l["product_id"],
                quantity=float(l["quantity"]),
                unit_price=float(l["unit_price"]),
            )
            for l in data.get("lines", [])
        ]
        tx = svc.record_sale(
            customer_id=data.get("customer_id"),
            lines=lines,
            paid_amount=float(data.get("paid_amount", 0)),
            credit=bool(data.get("credit", False)),
            due_date=data.get("due_date"),
            description=data.get("description"),
        )
        return jsonify({"ok": True, "transaction_id": tx.id, "amount": tx.amount})
    except (ServiceError, KeyError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400


# ---------------- Paiements ----------------
@app.route("/api/payments", methods=["POST"])
def create_payment():
    data = request.get_json() or {}
    try:
        if data.get("supplier_id"):
            p = svc.record_supplier_payment(
                supplier_id=data["supplier_id"],
                amount=float(data["amount"]),
                method=data.get("method"),
                notes=data.get("notes"),
            )
        else:
            p = svc.record_customer_payment(
                customer_id=data["customer_id"],
                transaction_id=data.get("transaction_id"),
                amount=float(data["amount"]),
                method=data.get("method"),
                notes=data.get("notes"),
            )
        return jsonify({"ok": True, "payment_id": p.id, "amount": p.amount})
    except (ServiceError, KeyError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400


# ---------------- Factures fournisseur ----------------
@app.route("/api/supplier-invoices", methods=["POST"])
def create_supplier_invoice():
    data = request.get_json() or {}
    try:
        tx = svc.record_supplier_invoice(
            supplier_id=data["supplier_id"],
            amount=float(data["amount"]),
            due_date=data.get("due_date"),
            description=data.get("description"),
        )
        return jsonify({"ok": True, "transaction_id": tx.id, "amount": tx.amount})
    except (ServiceError, KeyError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400


# ---------------- Dépenses ----------------
@app.route("/api/expenses", methods=["POST"])
def create_expense():
    data = request.get_json() or {}
    try:
        p = svc.record_expense(
            amount=float(data["amount"]),
            description=data["description"],
            method=data.get("method", "CASH"),
        )
        return jsonify({"ok": True, "payment_id": p.id})
    except (ServiceError, KeyError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400


# ---------------- Annulation ----------------
@app.route("/api/transactions/<tid>/cancel", methods=["POST"])
def cancel_transaction(tid):
    data = request.get_json() or {}
    try:
        svc.cancel_transaction(tid, data.get("reason", ""))
        return jsonify({"ok": True})
    except ServiceError as e:
        return jsonify({"ok": False, "error": str(e)}), 400


# ---------------- Dashboard & outils ----------------
@app.route("/api/dashboard")
def dashboard():
    return jsonify(ana.daily_summary())


@app.route("/api/alerts")
def alerts():
    return jsonify({"low_stock": svc.low_stock_alerts()})


@app.route("/api/apex/indicators")
def apex_indicators():
    return jsonify(ana.apex_indicators())


@app.route("/api/export/apex")
def export_apex():
    path = exp.export_json(config.db_path.parent / "apex_export.json")
    return jsonify({"ok": True, "path": str(path)})


@app.route("/api/backup")
def backup():
    try:
        path = svc.backup_database()
        return jsonify({"ok": True, "path": str(path)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


# ---------------- Nouvelle route : Liste des débiteurs ----------------
@app.route("/api/debtors")
def list_debtors():
    """Retourne la liste des clients qui doivent de l'argent."""
    rows = db.query(
        """SELECT c.id, c.name, c.nickname, c.phone,
                  SUM(t.amount - t.paid_amount) AS total_due,
                  MIN(t.due_date) AS oldest_due
           FROM transactions t
           JOIN customers c ON c.id = t.customer_id
           WHERE t.merchant_id = ?
             AND t.type = 'SALE_CREDIT'
             AND t.status = 'ACTIVE'
             AND (t.amount - t.paid_amount) > 0
           GROUP BY c.id, c.name, c.nickname, c.phone
           ORDER BY total_due DESC""",
        (config.merchant_id,),
    )
    return jsonify([dict(r) for r in rows])


# ---------------- Historique ----------------
@app.route("/api/transactions")
def list_transactions():
    """Liste les dernières transactions."""
    rows = db.query(
        """SELECT t.id, t.type, t.amount, t.paid_amount, t.status, 
                  t.occurred_at, t.cancel_reason, c.name AS customer_name
           FROM transactions t
           LEFT JOIN customers c ON c.id = t.customer_id
           WHERE t.merchant_id = ?
           ORDER BY t.occurred_at DESC LIMIT 50""",
        (config.merchant_id,),
    )
    return jsonify([dict(r) for r in rows])


    
# ---------------- Lancement ----------------
if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)