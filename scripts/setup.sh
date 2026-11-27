#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
command -v ruby >/dev/null || { echo 'Install Ruby and ruby-dev first.'; exit 1; }
command -v bundle >/dev/null || { echo 'Install Bundler: gem install bundler'; exit 1; }
bundle config set --local path vendor/bundle
bundle install
