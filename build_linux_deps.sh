#!/usr/bin/env bash
set -euo pipefail

disabled_dir=/tmp/apiswitch-apt-disabled
mkdir -p "$disabled_dir"

restore_sources() {
  shopt -s nullglob
  for f in "$disabled_dir"/*; do
    [ -f "$f" ] && mv "$f" /etc/apt/sources.list.d/
  done
}
trap restore_sources EXIT

for f in /etc/apt/sources.list.d/docker.list /etc/apt/sources.list.d/nvidia-container-toolkit.list; do
  [ -f "$f" ] && mv "$f" "$disabled_dir"/
done

apt-get -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20 update
apt-get install -y python3 python3-pip python3-venv python3-tk binutils
