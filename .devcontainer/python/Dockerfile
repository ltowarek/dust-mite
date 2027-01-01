FROM python:3.12-bookworm

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

RUN apt-get update && export DEBIAN_FRONTEND=noninteractive \
    && apt-get -y install --no-install-recommends \
    ansible \
    libhidapi-dev \
    locales \
    rsync \
    && rm -rf /var/lib/apt/lists/*

# WA for VSCode issue https://github.com/microsoft/vscode/issues/189924
RUN echo "en_US.UTF-8 UTF-8" >> /etc/locale.gen && locale-gen

RUN curl -fsSL -o hidapitester-linux-x86_64.zip https://github.com/todbot/hidapitester/releases/download/v0.5/hidapitester-linux-x86_64.zip \
    && unzip hidapitester-linux-x86_64.zip \
    && rm hidapitester-linux-x86_64.zip \
    && mv ./hidapitester /usr/local/bin/hidapitester

ARG UV_VERSION=0.13.10
RUN curl -fsSL "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-x86_64-unknown-linux-gnu.tar.gz" \
    | tar -xz -C /usr/local/bin --strip-components=1 uv-x86_64-unknown-linux-gnu/uv

# hadolint ignore=DL3064 # USERNAME follows VS Code's documented devcontainer convention
ARG USERNAME=vscode
ARG USER_UID=1050
ARG USER_GID=$USER_UID

RUN groupadd --gid $USER_GID $USERNAME \
    && useradd --uid $USER_UID --gid $USER_GID --create-home --shell /bin/bash $USERNAME

USER $USERNAME

ENV UV_PROJECT_ENVIRONMENT=/home/$USERNAME/venv
ENV UV_PYTHON_DOWNLOADS=never
ENV PATH="/home/$USERNAME/venv/bin:$PATH"

# The postCreateCommand installs the controller package itself, from the bind-mounted workspace.
COPY --chown=$USERNAME:$USERNAME ./pyproject.toml ./uv.lock /tmp/workspace/
COPY --chown=$USERNAME:$USERNAME ./controller/pyproject.toml ./controller/.python-version /tmp/workspace/controller/
RUN uv sync --frozen --no-install-project --no-cache --directory /tmp/workspace/controller \
    && rm -rf /tmp/workspace/
