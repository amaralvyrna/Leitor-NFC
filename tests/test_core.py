"""Testes: python -m unittest discover -s tests -v   (a partir da pasta do projeto)"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ.pop("APP_PIN", None)

import app as appmod  # noqa: E402
import ledger  # noqa: E402
import nfce  # noqa: E402

CHAVE = "35260537866791000147650020000717961837664556"

HTML = """<html><body>
<div class="txtTopo">SUPERMERCADO TESTE LTDA</div>
<div class="text">CNPJ: 12.345.678/0001-95</div>
<table id="tabResult">
<tr><td><span class="txtTit">ARROZ TIPO 1 5KG</span><span class="RCod">(Código: 1001)</span><br>
<span class="Rqtd"><strong>Qtde.:</strong>2</span><span class="RUN"><strong>UN: </strong>UN</span>
<span class="RvlUnit"><strong>Vl. Unit.:</strong> 25,50</span></td>
<td class="txtTit noWrap">Vl. Total <span class="valor">51,00</span></td></tr>
<tr><td><span class="txtTit">QUEIJO MUSSARELA KG</span><span class="RCod">(Código: 2002)</span><br>
<span class="Rqtd"><strong>Qtde.:</strong>0,333</span><span class="RUN"><strong>UN: </strong>KG</span>
<span class="RvlUnit"><strong>Vl. Unit.:</strong> 40,00</span></td>
<td class="txtTit noWrap">Vl. Total <span class="valor">13,32</span></td></tr>
</table>
<ul><li><strong>Emissão:</strong> 06/05/2026 16:37:12</li></ul>
<div id="totalNota"><label>Valor total R$:</label><span>64,32</span>
<label>Descontos R$:</label><span>4,32</span>
<label>Valor a pagar R$:</label><span class="totalNumb txtMax">60,00</span></div>
</body></html>"""

TEXTO = """SUPERMERCADO TESTE LTDA
CNPJ: 12.345.678/0001-95
ARROZ TIPO 1 5KG (Código: 1001)
Qtde.:2 UN: UN Vl. Unit.: 25,50
Vl. Total 51,00
LEITE 1L (Código: 3003)
Qtde.:3 UN: UN Vl. Unit.: 5,00
Vl. Total 15,00
Valor a pagar R$: 66,00
Emissão: 01/12/2026 10:00:00"""

XML = """<?xml version="1.0"?><nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe%s">
<ide><dhEmi>2026-12-03T10:00:00-03:00</dhEmi></ide>
<emit><CNPJ>12345678000195</CNPJ><xNome>LOJA X</xNome></emit>
<det nItem="1"><prod><cProd>1</cProd><xProd>CAFE</xProd><uCom>UN</uCom><qCom>2.0000</qCom><vUnCom>10.00</vUnCom><vProd>20.00</vProd><vDesc>1.00</vDesc></prod></det>
<total><ICMSTot><vNF>19.00</vNF></ICMSTot></total></infNFe></NFe></nfeProc>""" % CHAVE


class LedgerTests(unittest.TestCase):
    def test_split_sums_exactly(self):
        for total in (1000, 1001, 1, -100, 9999):
            for parts in ([1], [1, 2], [1, 2, 3], [2, 3]):
                for seed in range(5):
                    self.assertEqual(sum(ledger.split_cents(total, parts, seed).values()), total)

    def test_rotation_of_extra_cent(self):
        extras = {ledger.split_cents(100, [1, 2, 3], s)[1] - 33 for s in range(3)}
        self.assertEqual(extras, {0, 1})

    def test_settle_zeroes_balances(self):
        bal = {1: 5000, 2: -3000, 3: -2000}
        t = ledger.settle(bal)
        net = dict(bal)
        for x in t:
            net[x["from"]] += x["cents"]
            net[x["to"]] -= x["cents"]
        self.assertTrue(all(v == 0 for v in net.values()))

    def test_month_summary(self):
        receipts = [{"id": 1, "store": "A", "emitted_on": "2026-12-01", "paid_by": 1, "items": [
            {"id": 1, "name": "x", "total_cents": 3000, "participants": [1, 2, 3]},
            {"id": 2, "name": "y", "total_cents": 1000, "participants": [2]},
            {"id": 3, "name": "z", "total_cents": 500, "participants": []}]}]
        s = ledger.month_summary([1, 2, 3], receipts)
        self.assertEqual(s["owed"], {1: 1000, 2: 2000, 3: 1000})
        self.assertEqual(s["unassigned_cents"], 500)
        self.assertEqual(s["paid"][1], 4000)
        self.assertEqual(sum(s["balances"].values()), 0)


class NfceTests(unittest.TestCase):
    def test_extract_url_v3_and_v2(self):
        c, u = nfce.extract_qr(f"https://www.nfce.fazenda.sp.gov.br/qrcode?p={CHAVE}|3|1")
        self.assertEqual(c, CHAVE)
        self.assertTrue(u.startswith("https://www.nfce"))

    def test_extract_bare_key_with_spaces(self):
        spaced = " ".join(CHAVE[i:i + 4] for i in range(0, 44, 4))
        self.assertEqual(nfce.extract_qr(spaced), (CHAVE, None))

    def test_bad_key(self):
        with self.assertRaises(nfce.NfceError):
            nfce.extract_qr(CHAVE[:-1] + "0")
        with self.assertRaises(nfce.NfceError):
            nfce.extract_qr("https://exemplo.com/abc")

    def test_ssrf_guard(self):
        self.assertFalse(nfce.allowed_url("https://evil.com/?p=" + CHAVE))
        self.assertFalse(nfce.allowed_url("http://127.0.0.1/"))
        self.assertFalse(nfce.allowed_url("https://x.gov.br.evil.com/"))
        self.assertTrue(nfce.allowed_url("https://www.nfce.fazenda.sp.gov.br/qrcode?p=1"))
        with self.assertRaises(nfce.NfceError):
            nfce.fetch_page("https://evil.com/")

    def test_parse_html(self):
        r = nfce.parse_any(HTML)
        self.assertEqual(r["store"], "SUPERMERCADO TESTE LTDA")
        self.assertEqual(r["emitted_on"], "2026-05-06")
        self.assertEqual(r["total_cents"], 6000)
        self.assertEqual([i["total_cents"] for i in r["items"]], [5100, 1332])
        self.assertEqual(r["items"][1]["qty"], 0.333)
        self.assertEqual(r["items"][0]["unit_cents"], 2550)

    def test_parse_text(self):
        r = nfce.parse_any(TEXTO)
        self.assertEqual(len(r["items"]), 2)
        self.assertEqual(r["total_cents"], 6600)
        self.assertEqual(r["emitted_on"], "2026-12-01")
        self.assertEqual(r["store"], "SUPERMERCADO TESTE LTDA")

    def test_parse_xml(self):
        r = nfce.parse_any(XML)
        self.assertEqual(r["items"][0]["total_cents"], 1900)
        self.assertEqual(r["total_cents"], 1900)
        self.assertEqual(r["emitted_on"], "2026-12-03")

    def test_unknown_content(self):
        with self.assertRaises(nfce.NfceError):
            nfce.parse_any("nada de nota aqui")


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = appmod.app.test_client()

    def test_full_flow(self):
        c = self.c
        # nomes
        r = c.put("/api/people", json={"names": ["Ana", "Bia", "Caio"]})
        self.assertEqual([p["name"] for p in r.get_json()], ["Ana", "Bia", "Caio"])
        self.assertEqual(c.put("/api/people", json={"names": ["a", "b"]}).status_code, 400)

        # scan sem rede (URL .gov.br inacessível aqui) -> cria nota sem itens, com erro explicado
        with mock.patch.object(nfce, "fetch_page", side_effect=nfce.NfceError("Não consegui acessar a SEFAZ (teste).")):
            r = c.post("/api/scan", json={"text": f"https://www.nfce.fazenda.sp.gov.br/qrcode?p={CHAVE}|3|1"}).get_json()
        rid = r["receipt_id"]
        self.assertFalse(r["duplicate"])
        self.assertTrue(r["fetch_error"])
        self.assertTrue(c.post("/api/scan", json={"text": CHAVE}).get_json()["duplicate"])
        self.assertEqual(c.post("/api/scan", json={"text": "lixo"}).status_code, 422)

        # importar itens colados (+ linha de ajuste, pois soma != valor a pagar)
        rec = c.post(f"/api/receipts/{rid}/import", json={"content": HTML}).get_json()
        self.assertEqual(rec["store"], "SUPERMERCADO TESTE LTDA")
        self.assertEqual(rec["month"], "2026-05")
        self.assertEqual(rec["total_cents"], 6000)            # 5100 + 1332 - 432 ajuste
        self.assertEqual(len(rec["items"]), 3)
        self.assertEqual(rec["unassigned_items"], 3)

        # atribuir
        arroz, queijo, ajuste = [i["id"] for i in rec["items"]]
        c.patch(f"/api/items/{arroz}", json={"participants": [1, 2, 3]})
        c.patch(f"/api/items/{queijo}", json={"participants": [1]})
        rec = c.post(f"/api/receipts/{rid}/assign", json={"participants": [2, 3], "only_unassigned": True}).get_json()
        self.assertEqual(rec["unassigned_items"], 0)
        self.assertEqual(sum(rec["shares"].values()), 6000)
        self.assertEqual(c.patch(f"/api/items/{arroz}", json={"participants": [9]}).status_code, 400)

        # pagador, edição
        rec = c.patch(f"/api/receipts/{rid}", json={"paid_by": 1, "store": "Assaí Teste"}).get_json()
        self.assertEqual(rec["paid_by"], 1)
        rec = c.patch(f"/api/items/{queijo}", json={"name": "Queijo", "qty": 1, "total_cents": 1000}).get_json()
        self.assertEqual(rec["total_cents"], 5668)

        # lançamento manual em outro mês
        m = c.post("/api/receipts", json={"store": "Feira", "emitted_on": "2026-05-10"}).get_json()
        c.post(f"/api/receipts/{m['id']}/items", json={"name": "Frutas", "qty": 1, "total_cents": 3000, "participants": [2, 3]})

        # histórico e fechamento
        self.assertEqual(len(c.get("/api/receipts?month=2026-05").get_json()), 2)
        self.assertEqual(c.get("/api/months").get_json()[0]["month"], "2026-05")
        s = c.get("/api/month/2026-05").get_json()
        self.assertEqual(s["total_cents"], 5668 + 3000)
        self.assertEqual(sum(s["owed"].values()), 5668 + 3000)
        self.assertEqual(s["receipts_without_payer"], 1)
        self.assertEqual(sum(s["balances"].values()), 0)

        # excluir
        self.assertEqual(c.delete(f"/api/items/{ajuste}").status_code, 200)
        self.assertEqual(c.delete(f"/api/receipts/{m['id']}").status_code, 200)
        self.assertEqual(c.get(f"/api/receipts/{m['id']}").status_code, 404)

    def test_static_index(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Racha Nota", r.data)
        r.close()

    def test_pin(self):
        old = appmod.PIN
        appmod.PIN = "1234"
        try:
            self.assertEqual(self.c.get("/api/people").status_code, 401)
            self.assertEqual(self.c.get("/api/people", headers={"X-PIN": "1234"}).status_code, 200)
        finally:
            appmod.PIN = old


if __name__ == "__main__":
    unittest.main()
