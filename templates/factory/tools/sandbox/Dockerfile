# Images for tools/sandbox/run.sh (see README.md). Two targets: agent (Claude Code + toolchain) and proxy (squid allowlist).
# Versions pinned to the tested host setup, same as factory-eval/Dockerfile.
FROM node:24-bookworm-slim AS base
ENV LANG=C.UTF-8

# ---------------------------------------------------------------------------------------------------------------------
FROM base AS agent
ARG CLAUDE_CODE_VERSION=2.1.326
ARG BACKLOG_VERSION=1.54.0

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl git jq python-is-python3 python3 ripgrep \
    && rm -rf /var/lib/apt/lists/*
RUN npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" "backlog.md@${BACKLOG_VERSION}" \
    && npm cache clean --force

# <SLOT:toolchain -- install what tools/verify.sh and the project's tests need, as root, with RUN lines here (apt-get,
# npm -g, pip --break-system-packages, a pinned curl | tar). Gates that start their own Docker image cannot run in the
# sandbox: install those tools here instead. The network is open while building; at run time only allowed-domains.txt.>

RUN git config --system user.name "factory-sandbox" \
    && git config --system user.email "factory-sandbox@localhost" \
    && git config --system init.defaultBranch main
# The entry script is baked in, so the clone in the volume cannot replace it. sed: a CRLF checkout must not break it.
COPY entry.sh /usr/local/bin/sandbox-entry
RUN sed -i 's/\r$//' /usr/local/bin/sandbox-entry && chmod 755 /usr/local/bin/sandbox-entry
# Non-root: Claude Code refuses bypassPermissions as root. /work is the volume: repo/ (the clone) and home/ (HOME).
RUN mkdir -p /work && chown node:node /work
USER node
ENV HOME=/work/home DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 NODE_USE_ENV_PROXY=1
WORKDIR /work

# ---------------------------------------------------------------------------------------------------------------------
FROM base AS proxy
RUN apt-get update && apt-get install -y --no-install-recommends squid && rm -rf /var/lib/apt/lists/*
COPY squid.conf allowed-domains.txt /etc/squid/
RUN sed -i 's/\r$//' /etc/squid/squid.conf /etc/squid/allowed-domains.txt \
    && chmod 644 /etc/squid/squid.conf /etc/squid/allowed-domains.txt
USER proxy
CMD ["squid", "-N", "-f", "/etc/squid/squid.conf"]
