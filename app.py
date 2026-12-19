"""Racha Nota: divisão mensal de despesas a partir de NFC-e. Flask + SQLite, sem build."""
import hmac
import os
import re
import sqlite3
from datetime import date

from flask import Flask, g, jsonify, request, send_from_directory

import ledger
import nfce

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE, "data", "racha.db"))
PIN = os.environ.get("APP_PIN", "")

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 3 * 1024 * 1024

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS receipts (
  id INTEGER PRIMARY KEY,
  chave TEXT UNIQUE,
  uf TEXT, store TEXT, cnpj TEXT,
  emitted_on TEXT NOT NULL,
  month TEXT NOT NULL,
  paid_by INTEGER REFERENCES people(id) ON DELETE SET NULL,
  source_url TEXT, note TEXT DEFAULT '',
  import_status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY,
  receipt_id INTEGER NOT NULL REFERENCES receipts(id) ON DELETE CASCADE,
  position INTEGER NOT NULL DEFAULT 0,
  name TEXT NOT NULL, code TEXT DEFAULT '',
  qty REAL NOT NULL DEFAULT 1, unit TEXT DEFAULT 'UN',
  unit_cents INTEGER NOT NULL DEFAULT 0,
  total_cents INTEGER NOT NULL,
  participants TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_receipts_month ON receipts(month);
CREATE INDEX IF NOT EXISTS idx_items_receipt ON items(receipt_id);
"""


# ------------------------------------------------------------------- banco

def get_db():
    if "db" not in g:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        g.db = sqlite3.connect(DB_PATH, timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(_):
    db = g.pop("db", None)
    if db:
        db.close()


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    if not db.execute("SELECT 1 FROM people").fetchone():
        db.executemany("INSERT INTO people(id, name) VALUES (?, ?)",
                       [(1, "Pessoa 1"), (2, "Pessoa 2"), (3, "Pessoa 3")])
    db.commit()
    db.close()


# ------------------------------------------------------------ utilitários

class ApiError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.msg, self.status = msg, status


@app.errorhandler(ApiError)
def on_api_error(e):
    return jsonify({"error": e.msg}), e.status


@app.errorhandler(nfce.NfceError)
def on_nfce_error(e):
    return jsonify({"error": str(e)}), 422


@app.before_request
def check_pin():
    if PIN and request.path.startswith("/api/"):
        if not hmac.compare_digest(request.headers.get("X-PIN", ""), PIN):
            return jsonify({"error": "PIN incorreto", "auth": True}), 401


def body():
    return request.get_json(silent=True) or {}


def people_ids():
    return [r["id"] for r in get_db().execute("SELECT id FROM people ORDER BY id")]


def parse_participants(value):
    if isinstance(value, str):
        value = [v for v in value.split(",") if v]
    try:
        ids = sorted({int(v) for v in (value or [])})
    except (TypeError, ValueError):
        raise ApiError("Participantes inválidos")
    if any(i not in people_ids() for i in ids):
        raise ApiError("Participante inexistente")
    return ids


def item_dict(row):
    d = dict(row)
    d["participants"] = [int(x) for x in row["participants"].split(",") if x]
    return d


def load_receipt(rid):
    db = get_db()
    r = db.execute("SELECT * FROM receipts WHERE id=?", (rid,)).fetchone()
    if not r:
        raise ApiError("Lançamento não encontrado", 404)
    items = [item_dict(i) for i in db.execute(
        "SELECT * FROM items WHERE receipt_id=? ORDER BY position, id", (rid,))]
    out = dict(r)
    out["items"] = items
    out["total_cents"] = sum(i["total_cents"] for i in items)
    out["unassigned_items"] = sum(1 for i in items if not i["participants"])
    out["shares"] = ledger.receipt_shares(items)
    return out


def valid_date(s):
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", s or ""))


def valid_month(s):
    return bool(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", s or ""))


def add_items(rid, items, total_target=None):
    """Insere itens; se o total pago difere da soma, cria uma linha de ajuste (desconto/acréscimo)."""
    db = get_db()
    pos = db.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM items WHERE receipt_id=?", (rid,)).fetchone()[0]
    items = list(items)
    if total_target is not None:
        diff = total_target - sum(i["total_cents"] for i in items)
        if diff:
            items.append({"name": "Ajuste (descontos/acréscimos)", "code": "", "qty": 1.0, "unit": "UN",
                          "unit_cents": diff, "total_cents": diff})
    for it in items:
        db.execute(
            "INSERT INTO items(receipt_id, position, name, code, qty, unit, unit_cents, total_cents)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (rid, pos, it["name"][:200], it.get("code", ""), it["qty"], it["unit"],
             it["unit_cents"], it["total_cents"]))
        pos += 1


def apply_parsed(rid, parsed):
    db = get_db()
    db.execute("DELETE FROM items WHERE receipt_id=?", (rid,))
    add_items(rid, parsed["items"], parsed["total_cents"])
    sets, vals = ["import_status='ok'"], []
    if parsed.get("store"):
        sets.append("store=?"); vals.append(parsed["store"][:120])
    if parsed.get("cnpj"):
        sets.append("cnpj=?"); vals.append(parsed["cnpj"])
    if parsed.get("emitted_on"):
        sets += ["emitted_on=?", "month=?"]
        vals += [parsed["emitted_on"], parsed["emitted_on"][:7]]
    db.execute(f"UPDATE receipts SET {', '.join(sets)} WHERE id=?", (*vals, rid))


# --------------------------------------------------------------- estáticos

@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


# ------------------------------------------------------------------ pessoas

@app.get("/api/people")
def get_people():
    return jsonify([dict(r) for r in get_db().execute("SELECT id, name FROM people ORDER BY id")])


@app.put("/api/people")
def put_people():
    names = body().get("names")
    if not isinstance(names, list) or len(names) != 3 or not all(isinstance(n, str) and n.strip() for n in names):
        raise ApiError("Informe 3 nomes")
    db = get_db()
    for pid, n in zip(people_ids(), names):
        db.execute("UPDATE people SET name=? WHERE id=?", (n.strip()[:30], pid))
    db.commit()
    return get_people()


# ------------------------------------------------------------- lançamentos

@app.post("/api/scan")
def scan():
    """Recebe o conteúdo do QR (ou link/chave colado), cria o lançamento e tenta importar os itens."""
    chave, url = nfce.extract_qr(body().get("text"))
    db = get_db()
    dup = db.execute("SELECT id FROM receipts WHERE chave=?", (chave,)).fetchone()
    if dup:
        return jsonify({"receipt_id": dup["id"], "duplicate": True})

    info = nfce.chave_info(chave)
    emitted = info["month"] + "-01"
    cur = db.execute(
        "INSERT INTO receipts(chave, uf, store, cnpj, emitted_on, month, source_url)"
        " VALUES (?,?,?,?,?,?,?)",
        (chave, info["uf"], "", nfce._norm_cnpj(info["cnpj"]), emitted, info["month"], url))
    rid = cur.lastrowid
    fetch_error = None
    if url:
        try:
            apply_parsed(rid, nfce.parse_any(nfce.fetch_page(url)))
        except nfce.NfceError as e:
            fetch_error = str(e)
    else:
        fetch_error = "O conteúdo não tinha o link da SEFAZ (só a chave). Cole o conteúdo da nota ou digite os itens."
    db.commit()
    return jsonify({"receipt_id": rid, "duplicate": False, "fetch_error": fetch_error})


@app.post("/api/receipts")
def create_manual():
    b = body()
    day = b.get("emitted_on") or date.today().isoformat()
    if not valid_date(day):
        raise ApiError("Data inválida")
    db = get_db()
    cur = db.execute(
        "INSERT INTO receipts(store, emitted_on, month, import_status) VALUES (?,?,?, 'manual')",
        ((b.get("store") or "Compra manual")[:120], day, day[:7]))
    db.commit()
    return jsonify(load_receipt(cur.lastrowid)), 201


@app.get("/api/receipts")
def list_receipts():
    month = request.args.get("month") or date.today().isoformat()[:7]
    if not valid_month(month):
        raise ApiError("Mês inválido")
    rows = get_db().execute(
        """SELECT r.id, r.store, r.uf, r.emitted_on, r.month, r.paid_by, r.import_status,
                  COALESCE(SUM(i.total_cents), 0) AS total_cents,
                  COUNT(i.id) AS items_count,
                  COALESCE(SUM(CASE WHEN i.participants = '' THEN 1 ELSE 0 END), 0) AS unassigned_items
           FROM receipts r LEFT JOIN items i ON i.receipt_id = r.id
           WHERE r.month = ? GROUP BY r.id ORDER BY r.emitted_on DESC, r.id DESC""", (month,))
    return jsonify([dict(r) for r in rows])


@app.get("/api/receipts/<int:rid>")
def get_receipt(rid):
    return jsonify(load_receipt(rid))


@app.patch("/api/receipts/<int:rid>")
def patch_receipt(rid):
    load_receipt(rid)
    b, db = body(), get_db()
    sets, vals = [], []
    if "store" in b:
        sets.append("store=?"); vals.append(str(b["store"])[:120])
    if "note" in b:
        sets.append("note=?"); vals.append(str(b["note"])[:500])
    if "paid_by" in b:
        pb = b["paid_by"]
        if pb not in (None, "") and int(pb) not in people_ids():
            raise ApiError("Pagador inexistente")
        sets.append("paid_by=?"); vals.append(int(pb) if pb not in (None, "") else None)
    if "emitted_on" in b:
        if not valid_date(b["emitted_on"]):
            raise ApiError("Data inválida")
        sets.append("emitted_on=?"); vals.append(b["emitted_on"])
        if "month" not in b:
            sets.append("month=?"); vals.append(b["emitted_on"][:7])
    if "month" in b:
        if not valid_month(b["month"]):
            raise ApiError("Mês inválido")
        sets.append("month=?"); vals.append(b["month"])
    if sets:
        db.execute(f"UPDATE receipts SET {', '.join(sets)} WHERE id=?", (*vals, rid))
        db.commit()
    return jsonify(load_receipt(rid))


@app.delete("/api/receipts/<int:rid>")
def delete_receipt(rid):
    load_receipt(rid)
    get_db().execute("DELETE FROM receipts WHERE id=?", (rid,))
    get_db().commit()
    return jsonify({"ok": True})


@app.post("/api/receipts/<int:rid>/import")
def import_content(rid):
    """Importa itens de conteúdo colado (HTML, XML ou texto copiado da página da nota)."""
    load_receipt(rid)
    apply_parsed(rid, nfce.parse_any(body().get("content")))
    get_db().commit()
    return jsonify(load_receipt(rid))


@app.post("/api/receipts/<int:rid>/refetch")
def refetch(rid):
    r = load_receipt(rid)
    if not r["source_url"]:
        raise ApiError("Este lançamento não tem link da SEFAZ.")
    apply_parsed(rid, nfce.parse_any(nfce.fetch_page(r["source_url"])))
    get_db().commit()
    return jsonify(load_receipt(rid))


@app.post("/api/receipts/<int:rid>/assign")
def assign_all(rid):
    """Atribui participantes a todos os itens (ou só aos pendentes)."""
    load_receipt(rid)
    b = body()
    ids = ",".join(map(str, parse_participants(b.get("participants"))))
    cond = " AND participants=''" if b.get("only_unassigned") else ""
    get_db().execute(f"UPDATE items SET participants=? WHERE receipt_id=?{cond}", (ids, rid))
    get_db().commit()
    return jsonify(load_receipt(rid))


# ------------------------------------------------------------------- itens

def money_cents(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise ApiError("Valor inválido")


@app.post("/api/receipts/<int:rid>/items")
def add_item(rid):
    load_receipt(rid)
    b = body()
    name = (b.get("name") or "").strip()
    if not name:
        raise ApiError("Informe o nome do item")
    qty = float(b.get("qty") or 1)
    total = money_cents(b.get("total_cents"))
    add_items(rid, [{"name": name, "code": "", "qty": qty, "unit": b.get("unit") or "UN",
                     "unit_cents": round(total / qty) if qty else total, "total_cents": total}])
    iid = get_db().execute("SELECT MAX(id) FROM items WHERE receipt_id=?", (rid,)).fetchone()[0]
    if b.get("participants"):
        get_db().execute("UPDATE items SET participants=? WHERE id=?",
                         (",".join(map(str, parse_participants(b["participants"]))), iid))
    get_db().commit()
    return jsonify(load_receipt(rid)), 201


@app.patch("/api/items/<int:iid>")
def patch_item(iid):
    db = get_db()
    row = db.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    if not row:
        raise ApiError("Item não encontrado", 404)
    b = body()
    name = (b.get("name", row["name"]) or "").strip()
    if not name:
        raise ApiError("Informe o nome do item")
    qty = float(b.get("qty", row["qty"]) or 1)
    total = money_cents(b.get("total_cents", row["total_cents"]))
    parts = row["participants"]
    if "participants" in b:
        parts = ",".join(map(str, parse_participants(b["participants"])))
    db.execute(
        "UPDATE items SET name=?, qty=?, total_cents=?, unit_cents=?, participants=? WHERE id=?",
        (name[:200], qty, total, round(total / qty) if qty else total, parts, iid))
    db.commit()
    return jsonify(load_receipt(row["receipt_id"]))


@app.delete("/api/items/<int:iid>")
def delete_item(iid):
    db = get_db()
    row = db.execute("SELECT receipt_id FROM items WHERE id=?", (iid,)).fetchone()
    if not row:
        raise ApiError("Item não encontrado", 404)
    db.execute("DELETE FROM items WHERE id=?", (iid,))
    db.commit()
    return jsonify(load_receipt(row["receipt_id"]))


# ------------------------------------------------------ histórico/fechamento

@app.get("/api/months")
def months():
    rows = get_db().execute(
        """SELECT r.month, COUNT(DISTINCT r.id) AS receipts, COALESCE(SUM(i.total_cents), 0) AS total_cents
           FROM receipts r LEFT JOIN items i ON i.receipt_id = r.id
           GROUP BY r.month ORDER BY r.month DESC""")
    return jsonify([dict(r) for r in rows])


@app.get("/api/month/<ym>")
def month_closing(ym):
    if not valid_month(ym):
        raise ApiError("Mês inválido")
    db = get_db()
    receipts = []
    for r in db.execute("SELECT id, store, emitted_on, paid_by FROM receipts WHERE month=? "
                        "ORDER BY emitted_on, id", (ym,)):
        d = dict(r)
        d["items"] = [item_dict(i) for i in db.execute(
            "SELECT id, name, total_cents, participants FROM items WHERE receipt_id=?", (r["id"],))]
        receipts.append(d)
    out = ledger.month_summary(people_ids(), receipts)
    out["month"] = ym
    return jsonify(out)


init_db()

if __name__ == "__main__":
    # HTTPS=1 usa certificado autoassinado: necessário para a câmera funcionar no celular via rede local.
    app.run(host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", 8000)), threaded=True,
            ssl_context="adhoc" if os.environ.get("HTTPS") == "1" else None)
