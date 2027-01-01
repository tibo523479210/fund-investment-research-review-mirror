#!/bin/sh
# Generate CA + audit-server + client certs for mTLS. Usage: gen-certs.sh OUTDIR HOSTNAME
# Local only; private keys never leave their host in production (run per-host, exchange CSRs).
set -eu; OUT=${1:?outdir}; HOST=${2:-audit.local}; mkdir -p "$OUT"; cd "$OUT"
openssl req -x509 -newkey ed25519 -keyout ca.key -out ca.crt -days 730 -nodes -subj "/CN=fund-research-audit-ca" 2>/dev/null
for n in server client-writer client-reader client-admin; do
  openssl req -newkey ed25519 -keyout $n.key -out $n.csr -nodes -subj "/CN=$n" 2>/dev/null
  if [ "$n" = server ]; then EXT="subjectAltName=DNS:$HOST"; else EXT="basicConstraints=CA:FALSE"; fi
  printf "%s\n" "$EXT" > $n.ext
  openssl x509 -req -in $n.csr -CA ca.crt -CAkey ca.key -CAcreateserial -out $n.crt -days 365 -extfile $n.ext 2>/dev/null
done
chmod 600 *.key; ls ca.crt server.crt client-writer.crt client-reader.crt client-admin.crt
