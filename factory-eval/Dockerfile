# Image for the factory eval (factory-eval/README.md). Versions pinned to the tested host setup.
FROM node:24-bookworm-slim

ARG CLAUDE_CODE_VERSION=2.1.326
ARG BACKLOG_VERSION=1.54.0
ARG RUFF_VERSION=0.17.6
ARG AGG_VERSION=1.5.0

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        asciinema ca-certificates curl fonts-dejavu-core gifsicle git jq python-is-python3 python3 python3-pip ripgrep \
    && rm -rf /var/lib/apt/lists/*
RUN npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" "backlog.md@${BACKLOG_VERSION}" \
    && npm cache clean --force
RUN pip3 install --no-cache-dir --break-system-packages "ruff==${RUFF_VERSION}"
RUN curl -fsSL -o /usr/local/bin/agg \
        "https://github.com/asciinema/agg/releases/download/v${AGG_VERSION}/agg-x86_64-unknown-linux-gnu" \
    && echo "59673469d625df6f55c72159c84ffbb7af1348ac379d0e79db43f4b80fb986a3  /usr/local/bin/agg" | sha256sum -c - && : "secret-scan: allow (agg v1.5.0 sha256; update with AGG_VERSION)" \
    && chmod +x /usr/local/bin/agg
RUN git config --system user.name "Factory Demo" \
    && git config --system user.email "demo@example.com" \
    && git config --system init.defaultBranch main

# Non-root: Claude Code refuses bypassPermissions as root. The container is the sandbox.
# HOME outside /home so recorded paths carry no user-home path (the secret scanner flags those).
RUN mkdir -p /opt/demo-home /work && chown node:node /opt/demo-home /work
USER node
ENV HOME=/opt/demo-home TERM=xterm-256color LANG=C.UTF-8 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
WORKDIR /work
