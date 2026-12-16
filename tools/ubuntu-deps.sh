#!/usr/bin/env bash
# The hosted Ubuntu image also registers third-party package feeds. Our
# build dependencies all come from Ubuntu, so refresh just its signed index.
set -euo pipefail
source_file=/etc/apt/sources.list.d/ubuntu.sources
if [[ ! -s "$source_file" ]]; then
  source_file=/etc/apt/sources.list
fi
test -s "$source_file"
apt_options=(-o "Dir::Etc::sourcelist=$source_file" -o Dir::Etc::sourceparts=- -o Acquire::Retries=3)
sudo apt-get "${apt_options[@]}" update
sudo apt-get "${apt_options[@]}" install -y --no-install-recommends "$@"
