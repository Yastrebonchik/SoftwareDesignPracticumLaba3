#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 027
mkdir -p -m 750 .state .state/jenkins
# The Jenkins container reads the lab files as GID 1000.
sudo chgrp 1000 .state/jenkins
chmod 2750 .state/jenkins
if [[ ! -e .env ]]; then
    (umask 077; for var in SONAR_DB_PASSWORD NOTES_DB_PASSWORD; do
        echo "$var=$(openssl rand -hex 24)"
    done > .env)
fi
if LC_ALL=C lscpu | grep -q 'QEMU TCG CPU' && ! grep -q '^COMPOSE_FILE=' .env; then
    echo 'COMPOSE_FILE=compose.yaml:compose.tcg.yaml' >> .env
    if (( $(nproc) > 1 )); then echo 'LAB_SONAR_CPU=1' >> .env; fi
fi
source .env
printf '%s' "$NOTES_DB_PASSWORD" > .state/jenkins/notes-db
for name in sonar-admin nexus-admin jenkins/admin jenkins/nexus; do
    if [[ ! -s .state/$name ]]; then printf 'Aa1!%s\n' "$(openssl rand -hex 24)" > ".state/$name"; fi
done
if [[ ! -e .state/jenkins/deploy-key ]]; then
    ssh-keygen -q -t ed25519 -N '' -f .state/jenkins/deploy-key -C notes-jenkins-lab
fi
chmod 640 .state/jenkins/deploy-key
if ! id notes >/dev/null 2>&1; then
    sudo useradd --system --create-home --home-dir /var/lib/jenkins-lab-notes --shell /bin/bash notes
fi
if [[ $(getent passwd notes | cut -d: -f6) != /var/lib/jenkins-lab-notes ]]; then
    echo "The existing notes account belongs to another installation" >&2; exit 1
fi
sudo install -d -o notes -g notes -m 750 /opt/notes
sudo install -d -o notes -g notes -m 700 /var/lib/jenkins-lab-notes/.ssh
{ printf 'restrict '; cat .state/jenkins/deploy-key.pub; } | sudo tee /var/lib/jenkins-lab-notes/.ssh/authorized_keys >/dev/null
sudo chown notes:notes /var/lib/jenkins-lab-notes/.ssh/authorized_keys
sudo chmod 600 /var/lib/jenkins-lab-notes/.ssh/authorized_keys
awk '{print "lima-host", $1, $2}' /etc/ssh/ssh_host_ed25519_key.pub > .state/jenkins/known_hosts
if ! dpkg-query -W -f='${db:Status-Status}' openjdk-21-jre-headless 2>/dev/null | grep -qx installed; then
    sudo apt-get update
    sudo apt-get install -y openjdk-21-jre-headless
fi
bash fetch-plugins.sh
