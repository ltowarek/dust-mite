FROM debian:bookworm

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

RUN apt-get update && export DEBIAN_FRONTEND=noninteractive \
    && apt-get -y install --no-install-recommends \
    ca-certificates \
    curl \
    git \
    gnupg \
    locales \
    python3-venv \
    xz-utils \
    && rm -rf /var/lib/apt/lists/*

# WA for VSCode issue https://github.com/microsoft/vscode/issues/189924
RUN echo "en_US.UTF-8 UTF-8" >> /etc/locale.gen && locale-gen

ARG ACTIONLINT_VERSION=1.7.12
RUN curl -fsSL "https://github.com/rhysd/actionlint/releases/download/v${ACTIONLINT_VERSION}/actionlint_${ACTIONLINT_VERSION}_linux_amd64.tar.gz" \
    | tar -xz -C /usr/local/bin actionlint

ARG SHELLCHECK_VERSION=0.11.0
RUN curl -fsSL "https://github.com/koalaman/shellcheck/releases/download/v${SHELLCHECK_VERSION}/shellcheck-v${SHELLCHECK_VERSION}.linux.x86_64.tar.xz" \
    | tar -xJ -C /usr/local/bin --strip-components=1 "shellcheck-v${SHELLCHECK_VERSION}/shellcheck"

ARG SHFMT_VERSION=3.14.1
RUN curl -fsSL -o /usr/local/bin/shfmt "https://github.com/mvdan/sh/releases/download/v${SHFMT_VERSION}/shfmt_v${SHFMT_VERSION}_linux_amd64" \
    && chmod +x /usr/local/bin/shfmt

ARG HADOLINT_VERSION=2.15.1
RUN curl -fsSL -o /usr/local/bin/hadolint "https://github.com/hadolint/hadolint/releases/download/v${HADOLINT_VERSION}/hadolint-linux-x86_64" \
    && chmod +x /usr/local/bin/hadolint

ARG UV_VERSION=0.13.10
RUN curl -fsSL "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-x86_64-unknown-linux-gnu.tar.gz" \
    | tar -xz -C /usr/local/bin --strip-components=1 uv-x86_64-unknown-linux-gnu/uv
ENV UV_PYTHON_DOWNLOADS=never

# The tools and afk get a venv each, because uv sync and uv run remove every package their project does not lock.
ENV PATH="/opt/venv/bin:$PATH"
COPY .devcontainer/infrastructure/requirements.txt /tmp/infrastructure/requirements.txt
RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --disable-pip-version-check --no-cache-dir -r /tmp/infrastructure/requirements.txt \
    && rm -rf /tmp/infrastructure/

# hadolint ignore=DL3064 # USERNAME follows VS Code's documented devcontainer convention
ARG USERNAME=vscode
ARG USER_UID=1050
ARG USER_GID=$USER_UID

RUN groupadd --gid $USER_GID $USERNAME \
    && useradd --uid $USER_UID --gid $USER_GID --create-home --shell /bin/bash $USERNAME

# afk's scripts install the afk package itself into this venv, so the user owns it.
ENV UV_PROJECT_ENVIRONMENT=/opt/afk-venv
RUN install -d -o $USERNAME -g $USERNAME /opt/afk-venv

USER $USERNAME

COPY --chown=$USERNAME:$USERNAME tools/afk/pyproject.toml tools/afk/uv.lock tools/afk/.python-version /tmp/afk/
RUN uv sync --frozen --no-install-project --no-cache --directory /tmp/afk \
    && rm -rf /tmp/afk/
