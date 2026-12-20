#!/usr/bin/env bash
# Instalare sau actualizare pe un server Debian sau Ubuntu, ca root, din folderul descărcat:
#     sudo bash instaleaza.sh
# Instalează Docker din depozitul oficial dacă lipsește, copiază aplicația în /opt/ro-ew
# și o pornește. La o nouă rulare (actualizare) păstrează .env și date-postgres.
# Alt folder: DEST=/srv/ro-ew sudo -E bash instaleaza.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Rulează ca root."; exit 1; }
SURSA=$(cd "$(dirname "$0")" && pwd)
DEST=${DEST:-/opt/ro-ew}

. /etc/os-release
case "$ID" in
    debian|ubuntu) ;;
    *) echo "Scriptul e pentru Debian sau Ubuntu. Pe alt sistem: vezi README, Instalare cu Docker Compose."; exit 1 ;;
esac

echo "== Pachete de bază"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq ca-certificates curl gnupg openssl rsync

if ! command -v docker >/dev/null; then
    echo "== Docker, din depozitul oficial"
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL "https://download.docker.com/linux/$ID/gpg" -o /etc/apt/keyrings/docker.asc
    amprenta=$(gpg --show-keys --with-colons /etc/apt/keyrings/docker.asc | awk -F: '/^fpr/{print $10; exit}')
    [ "$amprenta" = 9DC858229FC7DD38854AE2D88D81803C0EBFCD88 ] || { echo "Cheia Docker nu e cea așteptată: $amprenta"; exit 1; }
    cat > /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/$ID
Suites: $VERSION_CODENAME
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
    apt-get update -q
    apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    systemctl enable --now docker
fi

echo "== Aplicația în $DEST"
mkdir -p "$DEST"
[ "$SURSA" = "$DEST" ] || rsync -a --delete --exclude .env --exclude date-postgres --exclude .git "$SURSA/" "$DEST/"
cd "$DEST"
if [ ! -f .env ]; then
    (umask 077; sed "s/^DB_PAROLA=.*/DB_PAROLA=$(openssl rand -hex 24)/" .env.example > .env)
    echo "Creat .env, cu parola bazei de date generată."
fi
docker compose up -d --build

echo "== Verificare"
PORT=$(sed -n 's/^PORT=//p' .env)
PORT=${PORT:-8080}
for _ in $(seq 60); do
    if curl -fs "http://127.0.0.1:$PORT/healthz" >/dev/null; then
        echo "Pornit: http://$(hostname -I | awk '{print $1}'):$PORT"
        exit 0
    fi
    sleep 3
done
echo "Aplicația nu răspunde după 3 minute. Vezi: cd $DEST && docker compose logs --tail 50"
exit 1
