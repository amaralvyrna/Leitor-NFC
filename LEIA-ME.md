# Racha Nota

App web para 3 pessoas dividirem as compras do mês a partir do QR Code das notas fiscais (NFC-e) do Assaí/Passaí.

## Como iniciar (Ubuntu/Linux)

1. Extraia o ZIP e abra um terminal dentro da pasta `racha-nota` (clique direito na pasta, "Abrir no terminal").
2. Na primeira vez, instale o necessario: `sudo apt install python3 python3-venv python3-pip`
3. Rode: `bash iniciar.sh`
4. Abra o endereco que aparece no terminal (`https://localhost:8000`; no celular, `https://IP-DO-PC:8000`).
5. O navegador avisara "conexao nao segura": Avancado, depois Continuar. Se o celular nao conectar: `sudo ufw allow 8000/tcp`.

Deixe o terminal aberto enquanto usar; Ctrl+C para parar.

## Como iniciar (Windows)

1. Instale o Python 3.10 ou mais novo em https://www.python.org/downloads/ (marque **Add Python to PATH**).
2. Dê dois cliques em **`iniciar.bat`**. Na primeira vez ele instala o que precisa (precisa de internet).
3. Se o Windows perguntar sobre o Firewall, clique em **Permitir** (rede privada).
4. A janela mostra o endereço. No computador abra `https://localhost:8000`. No celular, no **mesmo Wi-Fi**, abra `https://ENDERECO-IPV4:8000`.
5. O navegador avisará "conexão não segura". Isso é esperado (certificado próprio): toque em **Avançado → Continuar**. Esse certificado é o que libera a câmera no celular.

Para usar, deixe a janela do `iniciar.bat` aberta no computador. Os três usam o mesmo endereço e veem os mesmos dados.

## Como usar

1. **Primeira vez:** o app abre as configurações. Digite os nomes das 3 pessoas e salve (⚙️ muda depois).
2. **Escanear:** toque em *Abrir câmera* e aponte para o QR Code da nota. Se a câmera não abrir, use *Enviar foto do QR* ou cole o link/chave.
3. **Atribuir:** na nota, toque nos nomes de cada item. Um nome = só ele paga; dois ou três = divide igualmente. O botão *Atribuir vários itens* aplica a todos de uma vez.
4. **Quem pagou:** escolha o pagador no topo da nota.
5. **Lançamentos:** lista do mês (use ‹ › para trocar). Toque na nota para editar itens, data, mês de competência ou excluir.
6. **Fechamento:** mostra quanto cada um deve, quem acerta com quem (só notas com pagador) e o histórico de meses. *Copiar resumo* gera um texto pronto para enviar no grupo.

## Importante: itens da nota

O QR Code **não contém os produtos**, só a chave de acesso e o link da SEFAZ. O app busca os itens na página pública da SEFAZ do estado da loja. Cada estado tem um layout, e o leitor foi feito para o layout padrão mais comum. **Não foi possível testá-lo contra a SEFAZ real**, então confirme com a sua primeira nota.

Se os itens não vierem, em cada nota há alternativas:
- **Importar itens de outro jeito:** abra o link da nota no navegador, selecione tudo, copie e cole ali (aceita texto, HTML ou XML).
- **+ Adicionar item** para digitar na mão.

Se algum estado não funcionar, o `parse_html` em `nfce.py` é o único lugar a ajustar.

## Dados e cópia de segurança

Tudo fica em `data\racha.db`. Copie esse arquivo de vez em quando.

## Opcionais

- **PIN de acesso:** antes de iniciar, defina `set APP_PIN=1234` no `iniciar.bat`. O app pedirá o PIN no primeiro uso.
- **Leitor de QR offline:** sem o `BarcodeDetector` do navegador, o app baixa o `jsQR` de um CDN. Para não depender disso, salve https://cdn.jsdelivr.net/npm/jsqr@1.4.0/dist/jsQR.min.js em `static\vendor\jsQR.js`.
- **Usar fora de casa:** hospede em um servidor com HTTPS (`pip install gunicorn`) ou use um túnel como o Cloudflare Tunnel. Algumas SEFAZ bloqueiam servidores de datacenter, então rodar em casa costuma ser mais confiável.

## Testes

```
.venv\Scripts\python -m unittest discover -s tests -v
```

## Estrutura

```
iniciar.bat        inicia o app (Windows)
iniciar.sh         inicia o app (Ubuntu/Linux)
app.py             servidor Flask + banco SQLite
nfce.py            leitura do QR, busca e interpretação da nota
ledger.py          divisão por item e fechamento mensal
static/index.html  interface (celular)
tests/             testes automáticos
data/              banco (criado sozinho)
```
