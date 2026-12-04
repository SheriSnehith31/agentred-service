#!/usr/bin/env bash
# One-time setup of a fresh Amazon Linux 2023 EC2 instance. Run as ec2-user:  bash ec2_setup.sh
set -euo pipefail
sudo dnf install -y docker git
sudo systemctl enable --now docker
sudo usermod -aG docker ec2-user
# Docker Compose plugin
sudo mkdir -p /usr/local/lib/docker/cli-plugins
sudo curl -fsSL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-$(uname -m)" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
# A 2 GB swap file keeps small free-tier instances from running out of memory.
if [ ! -f /swapfile ]; then
  sudo dd if=/dev/zero of=/swapfile bs=1M count=2048
  sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  echo "/swapfile none swap sw 0 0" | sudo tee -a /etc/fstab
fi
sudo mkdir -p /opt/agentred && sudo chown ec2-user /opt/agentred
echo "Next: copy docker-compose.yml, .env and deploy.sh into /opt/agentred (see the guide), then run deploy.sh once."
