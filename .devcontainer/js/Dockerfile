FROM node:26@sha256:92161bd46fb90ae229ff170d73c37f231bb152f52d2264b72b8ac5d00c760f21

RUN apt-get update && export DEBIAN_FRONTEND=noninteractive \
    && apt-get -y install --no-install-recommends \
    locales \
    && rm -rf /var/lib/apt/lists/*

# WA for VSCode issue https://github.com/microsoft/vscode/issues/189924
RUN echo "en_US.UTF-8 UTF-8" >> /etc/locale.gen && locale-gen

# hadolint ignore=DL3064 # USERNAME follows VS Code's documented devcontainer convention
ARG USERNAME=vscode
ARG USER_UID=1050
ARG USER_GID=$USER_UID

RUN userdel -r node \
    && groupadd --gid $USER_GID $USERNAME \
    && useradd --uid $USER_UID --gid $USER_GID --create-home --shell /bin/bash $USERNAME

ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright

WORKDIR /tmp/web
COPY ./web/package.json ./web/package-lock.json ./
RUN npm ci \
    && npx playwright install --with-deps firefox \
    && rm -rf /tmp/web
WORKDIR /

USER $USERNAME
