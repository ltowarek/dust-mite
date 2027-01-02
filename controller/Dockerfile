FROM python:3.15@sha256:df4a11766eb1fc814c2c6ee97f40f2b1344721187b8ba625cd4339577823c1c3

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

RUN apt-get update && export DEBIAN_FRONTEND=noninteractive \
    && apt-get -y install --no-install-recommends \
    libhidapi-dev \
    && rm -rf /var/lib/apt/lists/*

ARG UV_VERSION=0.13.10
RUN curl -fsSL "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-x86_64-unknown-linux-gnu.tar.gz" \
    | tar -xz -C /usr/local/bin --strip-components=1 uv-x86_64-unknown-linux-gnu/uv

# hadolint ignore=DL3064 # USERNAME mirrors the devcontainers' VS Code convention
ARG USERNAME=dustmite
ARG USER_UID=1040
ARG USER_GID=$USER_UID

RUN groupadd --gid $USER_GID $USERNAME \
    && useradd --uid $USER_UID --gid $USER_GID --create-home --shell /bin/bash $USERNAME

USER $USERNAME

ENV UV_PROJECT_ENVIRONMENT=/home/$USERNAME/venv
ENV UV_PYTHON_DOWNLOADS=never
ENV PATH="/home/$USERNAME/venv/bin:$PATH"

WORKDIR /home/$USERNAME/workspace/controller

COPY --chown=$USERNAME:$USERNAME pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

COPY --chown=$USERNAME:$USERNAME . .
RUN --mount=type=bind,from=root,source=.git,target=/home/$USERNAME/workspace/.git \
    uv sync --frozen --no-dev --no-editable --no-cache

CMD ["streamer"]
