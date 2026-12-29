#!/bin/bash
# Used by CI: makes a fresh Ubuntu in WSL look like a robot with an SSH server.   test_board.sh <public key>
set -e
command -v sshd >/dev/null || { apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openssh-server; }
useradd -m -s /bin/bash robot
usermod -p '*' robot            # no password, but not locked
install -d -m 700 -o robot -g robot /home/robot/.ssh
tr -d '\r' < "$1" > /home/robot/.ssh/authorized_keys
chown robot:robot /home/robot/.ssh/authorized_keys
chmod 600 /home/robot/.ssh/authorized_keys
mkdir -p /run/sshd
ssh-keygen -A
