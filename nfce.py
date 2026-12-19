"""Leitura de NFC-e (nota fiscal de consumidor eletrônica, modelo 65).

O QR Code da NFC-e traz apenas a URL da SEFAZ e a chave de acesso (44 dígitos).
Os itens ficam na página pública da SEFAZ do estado (HTML) ou no XML da nota.
Este módulo: extrai/valida a chave, busca a página (só em domínios .gov.br) e
interpreta HTML, XML ou texto colado.
"""
import re
import xml.etree.ElementTree as ET
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

UF_BY_CODE = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
    "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}

NUM = r"\d[\d.]*(?:,\d+)?"
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0 Mobile Safari/537.36"
)
MAX_BYTES = 3 * 1024 * 1024


class NfceError(Exception):
    """Erro com mensagem apropriada para mostrar ao usuário."""


# ---------------------------------------------------------------- chave / QR

def chave_dv_ok(chave: str) -> bool:
    peso, soma = 2, 0
    for d in reversed(chave[:43]):
        soma += int(d) * peso
        peso = 2 if peso == 9 else peso + 1
    resto = soma % 11
    dv = 0 if resto < 2 else 11 - resto
    return dv == int(chave[43])


def extract_qr(text: str):
    """Devolve (chave, url_ou_None) a partir do conteúdo do QR, link colado ou chave digitada."""
    text = (text or "").strip()
    if not text:
        raise NfceError("Nada para ler. Escaneie o QR Code ou cole o link/chave da nota.")
    url = None
    m = re.search(r"https?://[^\s\"'<>]+", text, re.I)
    if m:
        url = m.group(0)
    chave = None
    haystack = url or text
    m = re.search(r"(?<!\d)(\d{44})(?!\d)", haystack)
    if m:
        chave = m.group(1)
    if not chave:
        digits = re.sub(r"\D", "", text)
        if len(digits) == 44:
            chave = digits
    if not chave:
        raise NfceError("Não encontrei a chave de acesso (44 dígitos) neste conteúdo.")
    if chave[20:22] != "65":
        raise NfceError("Esta chave não é de uma NFC-e (modelo 65). Confira se leu o QR Code certo.")
    if not chave_dv_ok(chave):
        raise NfceError("Chave de acesso inválida (dígito verificador não confere). Tente ler novamente.")
    return chave, url


def chave_info(chave: str) -> dict:
    return {
        "uf": UF_BY_CODE.get(chave[:2], "??"),
        "month": f"20{chave[2:4]}-{chave[4:6]}",
        "cnpj": chave[6:20],
    }


# -------------------------------------------------------------------- fetch

def allowed_url(url: str) -> bool:
    p = urlparse(url)
    host = (p.hostname or "").lower()
    return p.scheme in ("http", "https") and host.endswith(".gov.br")


def fetch_page(url: str) -> str:
    """Baixa a página pública da SEFAZ. Só aceita domínios .gov.br (evita SSRF)."""
    if not allowed_url(url):
        raise NfceError("O link do QR Code não aponta para um site oficial (.gov.br); não vou acessá-lo.")
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}
    try:
        for _ in range(6):
            r = requests.get(url, headers=headers, timeout=(6, 25), stream=True, allow_redirects=False)
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("Location"):
                url = urljoin(url, r.headers["Location"])
                if not allowed_url(url):
                    raise NfceError("A SEFAZ redirecionou para um endereço não oficial; abortei.")
                continue
            break
        else:
            raise NfceError("Redirecionamentos demais ao consultar a SEFAZ.")
        r.raise_for_status()
        raw = b""
        for chunk in r.iter_content(65536):
            raw += chunk
            if len(raw) > MAX_BYTES:
                raise NfceError("Resposta da SEFAZ grande demais.")
    except requests.RequestException as e:
        raise NfceError(f"Não consegui acessar a SEFAZ ({e.__class__.__name__}).") from e
    try:
        html = raw.decode("utf-8")
    except UnicodeDecodeError:
        html = raw.decode("latin-1")
    return html


# ------------------------------------------------------------------ parsing

def to_cents(value: Decimal) -> int:
    return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def br_decimal(s: str) -> Decimal:
    s = s.strip().replace("R$", "").strip().replace(".", "").replace(",", ".")
    try:
        return Decimal(s)
    except InvalidOperation as e:
        raise NfceError(f"Número inválido na nota: {s!r}") from e


def _last_num(text: str):
    nums = re.findall(NUM, text)
    return nums[-1] if nums else None


def _norm_cnpj(s: str) -> str:
    d = re.sub(r"\D", "", s or "")
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:14]}" if len(d) == 14 else (s or "")


def _result(source, store=None, cnpj=None, emitted_on=None, total_cents=None, items=None):
    return {
        "source": source, "store": store, "cnpj": cnpj, "emitted_on": emitted_on,
        "total_cents": total_cents, "items": items or [],
    }


def _item(name, code, qty, unit, total_cents, unit_cents=None):
    qty = float(qty) if qty else 1.0
    if unit_cents is None:
        unit_cents = int(round(total_cents / qty)) if qty else total_cents
    return {
        "name": re.sub(r"\s+", " ", name).strip(), "code": (code or "").strip(),
        "qty": qty, "unit": (unit or "UN").strip().upper(),
        "unit_cents": unit_cents, "total_cents": total_cents,
    }


def _date_br(text: str):
    m = re.search(r"Emiss[ãa]o:?\s*(\d{2})/(\d{2})/(\d{4})", text)
    if not m:
        m = re.search(r"(\d{2})/(\d{2})/(\d{4})", text)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def _total_pay(text: str):
    for label in (r"Valor\s+a\s+pagar", r"Valor\s+total"):
        m = re.search(label + r"\s*R?\$?:?\s*(" + NUM + ")", text, re.I)
        if m:
            return to_cents(br_decimal(m.group(1)))
    return None


def parse_html(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    full_text = soup.get_text("\n")
    if "captcha" in html.lower() and not soup.select("#tabResult"):
        raise NfceError("A SEFAZ pediu captcha para exibir esta nota. Use 'colar conteúdo' ou digite os itens.")

    items = []
    # Layout padrão das páginas públicas de NFC-e (SP, PR, MG, GO, MT, MS... usam variações dele).
    for tr in soup.select("#tabResult tr, table.NFCCabecalho_SubTitulo ~ table tr"):
        name_el = tr.select_one("span.txtTit")
        total_el = tr.select_one("span.valor")
        if not name_el or not total_el:
            continue
        qtd_el, un_el = tr.select_one("span.Rqtd"), tr.select_one("span.RUN")
        vu_el, cod_el = tr.select_one("span.RvlUnit"), tr.select_one("span.RCod")
        total = to_cents(br_decimal(total_el.get_text(strip=True)))
        qty = br_decimal(_last_num(qtd_el.get_text(" ", strip=True)) or "1") if qtd_el else Decimal(1)
        unit = un_el.get_text(" ", strip=True).split(":")[-1] if un_el else "UN"
        unit_cents = None
        if vu_el and _last_num(vu_el.get_text(" ", strip=True)):
            unit_cents = to_cents(br_decimal(_last_num(vu_el.get_text(" ", strip=True))))
        code = ""
        if cod_el:
            code = re.sub(r"[()]", "", cod_el.get_text(" ", strip=True).split(":")[-1])
        items.append(_item(name_el.get_text(" ", strip=True), code, qty, unit, total, unit_cents))

    if not items:  # layout desconhecido: tenta o texto corrido
        txt = parse_text(full_text)
        if txt["items"]:
            return txt

    store_el = soup.select_one(".txtTopo, #u20, .NFCCabecalho_SubTitulo")
    store = store_el.get_text(" ", strip=True) if store_el else None
    m = re.search(r"CNPJ:?\s*(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})", full_text)
    return _result("html", store, _norm_cnpj(m.group(1)) if m else None,
                   _date_br(full_text), _total_pay(full_text), items)


def parse_text(text: str) -> dict:
    """Texto copiado da página da nota (padrão: nome, (Código), Qtde, UN, Vl. Unit., Vl. Total)."""
    text = re.sub(r"[ \t\r\f\v\xa0]+", " ", text)
    pat = re.compile(
        r"(?P<name>[^\n]+?)\s*\(\s*C[óo]digo:?\s*(?P<code>[^)]*?)\s*\)\s*"
        r"Qtde\.?:?\s*(?P<qty>" + NUM + r")\s*"
        r"UN:?\s*(?P<unit>[A-Za-z]{1,6})\s*"
        r"Vl\.?\s*Unit\.?:?\s*(?P<vu>" + NUM + r")\s*"
        r"Vl\.?\s*Total\s*R?\$?\s*(?P<total>" + NUM + ")",
        re.I,
    )
    items = [
        _item(m["name"], m["code"], br_decimal(m["qty"]), m["unit"],
              to_cents(br_decimal(m["total"])), to_cents(br_decimal(m["vu"])))
        for m in pat.finditer(text)
    ]
    store = cnpj = None
    m = re.search(r"CNPJ:?\s*(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})", text)
    if m:
        cnpj = _norm_cnpj(m.group(1))
        before = [ln.strip() for ln in text[: m.start()].split("\n") if ln.strip()]
        store = before[-1] if before else None
    return _result("text", store, cnpj, _date_br(text), _total_pay(text), items)


def parse_xml(xml: str) -> dict:
    xml = re.sub(r'\sxmlns(:\w+)?="[^"]+"', "", xml)
    try:
        root = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    except ET.ParseError as e:
        raise NfceError("XML inválido.") from e

    def txt(node, path):
        el = node.find(path) if node is not None else None
        return el.text.strip() if el is not None and el.text else None

    items = []
    for det in root.iter("det"):
        prod = det.find("prod")
        vprod = Decimal(txt(prod, "vProd") or "0")
        vdesc = Decimal(txt(prod, "vDesc") or "0")
        total = to_cents(vprod - vdesc)
        items.append(_item(
            txt(prod, "xProd") or "Item", txt(prod, "cProd"),
            Decimal(txt(prod, "qCom") or "1"), txt(prod, "uCom"), total,
            to_cents(Decimal(txt(prod, "vUnCom") or "0")) if not vdesc else None,
        ))
    inf = root.find(".//infNFe")
    emit = inf.find("emit") if inf is not None else None
    vnf = txt(root, ".//ICMSTot/vNF")
    dh = txt(root, ".//ide/dhEmi") or ""
    return _result(
        "xml", txt(emit, "xFant") or txt(emit, "xNome"), _norm_cnpj(txt(emit, "CNPJ") or ""),
        dh[:10] if re.match(r"\d{4}-\d{2}-\d{2}", dh) else None,
        to_cents(Decimal(vnf)) if vnf else None, items,
    )


def parse_any(content: str) -> dict:
    content = (content or "").strip()
    if not content:
        raise NfceError("Conteúdo vazio.")
    head = content[:3000].lower()
    if content.startswith("<?xml") or "<infnfe" in head or "<nfeproc" in head:
        res = parse_xml(content)
    elif "<" in head and re.search(r"<(html|table|div|body|span)", head):
        res = parse_html(content)
    else:
        res = parse_text(content)
    if not res["items"]:
        raise NfceError("Não consegui identificar os itens neste conteúdo. Digite-os manualmente.")
    return res
