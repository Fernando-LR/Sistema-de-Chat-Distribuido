#!/usr/bin/env bash
# Gera o par de chaves RSA usado para assinar (Auth) e validar (Chat) os JWT.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p keys
if [ -f keys/jwt_private.pem ]; then
  echo "Chaves já existem em infra/keys; nada a fazer."
  exit 0
fi
openssl genpkey -algorithm RSA -out keys/jwt_private.pem -pkeyopt rsa_keygen_bits:2048
openssl rsa -pubout -in keys/jwt_private.pem -out keys/jwt_public.pem
echo "Chaves geradas em infra/keys/"
