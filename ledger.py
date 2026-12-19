"""Regras de divisão e fechamento mensal. Tudo em centavos (inteiros), sem float."""


def split_cents(total_cents: int, participants: list, seed: int = 0) -> dict:
    """Divide igualmente; os centavos que sobram rodam entre os participantes (pelo seed)
    para ninguém ficar sempre com o centavo extra. A soma das partes é sempre o total."""
    people = sorted(participants)
    n = len(people)
    if n == 0:
        return {}
    base = total_cents // n            # floor: também funciona para valores negativos (descontos)
    rest = total_cents - base * n      # 0 <= rest < n
    out = {p: base for p in people}
    for k in range(rest):
        out[people[(seed + k) % n]] += 1
    return out


def receipt_shares(items: list) -> dict:
    shares = {}
    for it in items:
        for p, c in split_cents(it["total_cents"], it["participants"], it["id"]).items():
            shares[p] = shares.get(p, 0) + c
    return shares


def settle(balances: dict) -> list:
    """balances[p] > 0: tem a receber; < 0: deve. Devolve poucas transferências que zeram tudo."""
    debtors = sorted(((p, -b) for p, b in balances.items() if b < 0), key=lambda x: -x[1])
    creditors = sorted(((p, b) for p, b in balances.items() if b > 0), key=lambda x: -x[1])
    transfers, i, j = [], 0, 0
    while i < len(debtors) and j < len(creditors):
        d, owe = debtors[i]
        c, get = creditors[j]
        pay = min(owe, get)
        if pay > 0:
            transfers.append({"from": d, "to": c, "cents": pay})
        debtors[i], creditors[j] = (d, owe - pay), (c, get - pay)
        if debtors[i][1] == 0:
            i += 1
        if creditors[j][1] == 0:
            j += 1
    return transfers


def month_summary(people_ids: list, receipts: list) -> dict:
    """receipts: [{id, store, emitted_on, paid_by, items:[{id,name,total_cents,participants}]}]"""
    owed = {p: 0 for p in people_ids}
    paid = {p: 0 for p in people_ids}
    owed_on_paid = {p: 0 for p in people_ids}   # parte de cada um nas notas em que alguém pagou
    per_receipt = []
    total = unassigned_cents = unassigned_items = no_payer = 0

    for r in receipts:
        shares = receipt_shares(r["items"])
        rtotal = sum(i["total_cents"] for i in r["items"])
        total += rtotal
        for p, c in shares.items():
            owed[p] = owed.get(p, 0) + c
            if r["paid_by"]:
                owed_on_paid[p] = owed_on_paid.get(p, 0) + c
        un = [i for i in r["items"] if not i["participants"]]
        unassigned_items += len(un)
        unassigned_cents += sum(i["total_cents"] for i in un)
        if r["paid_by"]:
            paid[r["paid_by"]] = paid.get(r["paid_by"], 0) + (rtotal - sum(i["total_cents"] for i in un))
        else:
            no_payer += 1
        per_receipt.append({
            "id": r["id"], "store": r["store"], "emitted_on": r["emitted_on"],
            "paid_by": r["paid_by"], "total_cents": rtotal, "shares": shares,
            "unassigned_items": len(un),
        })

    balances = {p: paid.get(p, 0) - owed_on_paid.get(p, 0) for p in people_ids}
    return {
        "total_cents": total,
        "owed": owed,
        "paid": paid,
        "balances": balances,
        "transfers": settle(balances),
        "receipts": per_receipt,
        "unassigned_items": unassigned_items,
        "unassigned_cents": unassigned_cents,
        "receipts_without_payer": no_payer,
    }
