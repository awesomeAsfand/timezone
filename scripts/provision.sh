#!/usr/bin/env bash
# Prepare a new Ubuntu LTS Droplet for the site. Run once, as root, over SSH:
#
#   scp scripts/provision.sh root@<droplet-ip>:
#   ssh root@<droplet-ip> bash provision.sh
#
# It creates the `deploy` user (with your SSH keys from root) and a key it uses to pull the
# code from GitHub (printed at the end: add it to the repository as a read-only deploy key),
# installs Docker from Docker's own repository, turns on automatic security updates, adds
# a 2 GB swap file, sets up /srv/timezone, and then turns off root and password logins.
# Running it again is safe.
set -euo pipefail

APP=/srv/timezone

[ "$(id -u)" = 0 ] || { echo "Run as root." >&2; exit 1; }
[ -s /root/.ssh/authorized_keys ] || {
  echo "root has no SSH keys; add yours to the Droplet first." >&2
  exit 1
}

log() { echo "==> $*"; }
export DEBIAN_FRONTEND=noninteractive

log "Updating packages"
apt-get update -q
apt-get upgrade -yq
apt-get install -yq ca-certificates curl unattended-upgrades

log "Automatic security updates"
cat >/etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

log "Docker"
if ! command -v docker >/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  # shellcheck source=/dev/null
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu ${UBUNTU_CODENAME:-$VERSION_CODENAME} stable" \
    >/etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
    docker-compose-plugin
fi
# Rotate container logs for anything started outside Compose too.
cat >/etc/docker/daemon.json <<'EOF'
{ "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "5" } }
EOF
systemctl enable --now docker
systemctl restart docker

log "Swap file (2 GB)"
if ! grep -q /swapfile < <(swapon --show); then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >>/etc/fstab
fi
echo 'vm.swappiness=10' >/etc/sysctl.d/99-swap.conf
sysctl -q -p /etc/sysctl.d/99-swap.conf

log "The deploy user"
id deploy >/dev/null 2>&1 || adduser --disabled-password --gecos "" deploy
usermod -aG docker deploy
# No passwords exist, so sudo cannot ask for one. (The docker group is root-equivalent
# anyway.)
echo 'deploy ALL=(ALL) NOPASSWD:ALL' >/etc/sudoers.d/deploy
chmod 440 /etc/sudoers.d/deploy
install -d -m 700 -o deploy -g deploy /home/deploy/.ssh
cat /root/.ssh/authorized_keys >/home/deploy/.ssh/authorized_keys
chown deploy:deploy /home/deploy/.ssh/authorized_keys
chmod 600 /home/deploy/.ssh/authorized_keys

log "App folder $APP"
install -d -m 750 -o deploy -g deploy "$APP" "$APP/certs" "$APP/restore"
chmod 700 "$APP/certs"

log "SSH: keys only, no root login"
cat >/etc/ssh/sshd_config.d/99-hardening.conf <<'EOF'
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
EOF
sshd -t
systemctl reload ssh 2>/dev/null || systemctl reload sshd

log "The key the server uses to read the code from GitHub"
if [ ! -f /home/deploy/.ssh/id_ed25519 ]; then
  sudo -u deploy ssh-keygen -q -t ed25519 -N "" -C "worldtimetally-server" -f /home/deploy/.ssh/id_ed25519
fi
sudo -u deploy sh -c "ssh-keyscan -t ed25519 github.com >> /home/deploy/.ssh/known_hosts 2>/dev/null"
echo
echo "Add this line on GitHub: repository Settings, Deploy keys, Add deploy key (read only):"
cat /home/deploy/.ssh/id_ed25519.pub
echo
log "Done. From now on log in as: ssh deploy@<droplet-ip>"
log "Check that works in a new terminal before closing this one."
