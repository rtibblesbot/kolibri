set -euo pipefail
uv tool install --quiet git+https://github.com/learningequality/agent-containers@main
docker compose build --quiet web
docker tag ghcr.io/learningequality/kolibri/web:default ghcr.io/learningequality/kolibri/server:default
sudo tee /usr/local/bin/ac >/dev/null <<S
#!/bin/sh
export DECLARATION=$GITHUB_WORKSPACE/docker-compose.yml
exec $(uv tool dir)/agent-containers/bin/python $GITHUB_WORKSPACE/verify/driver.py "\$@"
S
sudo chmod +x /usr/local/bin/ac
docker image ls
