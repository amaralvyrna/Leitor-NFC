#!/usr/bin/env bash
# Inicia o Racha Nota no Linux/Ubuntu. Uso: bash iniciar.sh
cd "$(dirname "$0")" || exit 1

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 nao encontrado. Instale com:  sudo apt install python3 python3-venv python3-pip"
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "Preparando o ambiente pela primeira vez..."
  rm -rf .venv
  if ! python3 -m venv .venv; then
    echo
    echo "Falha ao criar o ambiente. No Ubuntu, instale o pacote que falta e rode de novo:"
    echo "  sudo apt install python3-venv python3-pip"
    rm -rf .venv
    exit 1
  fi
fi

echo "Verificando dependencias..."
if ! .venv/bin/python -m pip install -q -r requirements.txt; then
  echo "Falha ao instalar dependencias. Verifique a internet."
  exit 1
fi

# HTTPS=1 e necessario para a camera funcionar no celular. Para desligar: HTTPS=0 bash iniciar.sh
export HTTPS="${HTTPS:-1}"
export PORT="${PORT:-8000}"
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"

echo
echo "================================================================"
echo " Racha Nota rodando. Deixe este terminal aberto enquanto usar."
echo
echo " No computador:  https://localhost:$PORT"
echo " No celular (mesmo Wi-Fi):  https://${IP:-ENDERECO-IP}:$PORT"
echo
echo " O navegador avisara 'conexao nao segura' (certificado proprio)."
echo " Va em Avancado e depois Continuar. E normal."
echo " Se o celular nao abrir:  sudo ufw allow $PORT/tcp"
echo " Para parar: Ctrl+C"
echo "================================================================"
echo

exec .venv/bin/python app.py
