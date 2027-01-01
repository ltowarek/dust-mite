# Same ESP-IDF image as .devcontainer/cpp/Dockerfile, which explains the pin.
FROM espressif/idf:v6.1@sha256:81893c71bb5e570088901f21def8684c25cd2a9020281bd01b843a7655edb18c

# hadolint ignore=DL3064 # USERNAME mirrors the devcontainers' VS Code convention
ARG USERNAME=dustmite
ARG USER_UID=1040
ARG USER_GID=$USER_UID

RUN groupadd --gid $USER_GID $USERNAME \
    && useradd --uid $USER_UID --gid $USER_GID --create-home --shell /bin/bash $USERNAME \
    && usermod -aG dialout $USERNAME

USER $USERNAME

RUN echo "source $IDF_PATH/export.sh > /dev/null 2>&1" >> "$HOME/.bashrc"

COPY --chown=$USERNAME:$USERNAME scripts/run_serial_monitor.sh /home/$USERNAME/run_serial_monitor.sh
