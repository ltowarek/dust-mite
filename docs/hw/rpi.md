# Raspberry Pi synchronization and provisioning

This document defines the high-level workflow for preparing Raspberry Pi OS (Trixie Lite) to run the dust-mite camera runtime using Ansible automation from the controller workspace.

## Files

- Playbook: [controller/ansible/setup_rpi.yml](../../controller/ansible/setup_rpi.yml)
- Runner script: [controller/scripts/setup_rpi.sh](../../controller/scripts/setup_rpi.sh)

## Python dependencies

The Raspberry Pi is another host for the controller, so its dependencies are the `rpi` dependency group of [controller/pyproject.toml](../../controller/pyproject.toml), locked in the uv workspace's [uv.lock](../../uv.lock) ([ADR 0009](../adr/0009-manage-python-dependencies-with-uv.md), [ADR 0017](../adr/0017-lock-python-areas-in-one-uv-workspace.md)).
Raspberry Pi OS Trixie provides system Python 3.13, which meets the controller's `requires-python`, so the lock covers the Raspberry Pi.

The playbook installs uv from its `armv7-unknown-linux-gnueabihf` release archive, pinned by the playbook's `uv_version` variable, which is kept equal to `UV_VERSION` in the Dockerfiles.
It creates the venv `~/venv` with `uv venv --system-site-packages` on the system Python, then syncs only the `rpi` group into it with `uv sync --frozen --only-group rpi --no-install-project`.
The venv must use the system Python, because the Raspberry Pi archive builds `python3-libcamera`, on which the apt `python3-picamera2` package depends, only for that Python; the system site packages keep `picamera2` importable.
The playbook passes the system interpreter to uv explicitly and sets `UV_PYTHON_DOWNLOADS=never`, because the controller's `.python-version` names Python 3.12.

## Provisioning workflow

### 1. Prepare a fresh Raspberry Pi OS image

Flash Raspberry Pi OS (Trixie Lite, 32-bit) and complete [Raspberry Pi Imager](https://www.raspberrypi.com/documentation/computers/getting-started.html#raspberry-pi-imager) customization before first boot.
Configure at minimum:

- user account (for example `pi`)
- SSH enabled
- network settings required for host reachability

### 2. Complete initial Raspberry Pi host setup

After first boot, update the operating system:

```bash
sudo apt update
sudo apt full-upgrade -y
sudo reboot
```

After reboot, verify that the camera is detected by the Trixie `libcamera` stack:

```bash
rpicam-hello --list-cameras
```

### 3. Configure repository environment variables

This workflow assumes [scripts/dump_env.sh](../../scripts/dump_env.sh) has already been executed and a repository [.env](../../.env) file is available.
Customize [.env](../../.env) with Raspberry Pi connection parameters so the provisioning script can resolve host and user values.

Ensure the following keys are set correctly:

```bash
RPI_ADDRESS=<raspberry_pi_hostname_or_ip>
RPI_USERNAME=<raspberry_pi_user>
```

From repository root, load `.env` values into the current shell before running provisioning:

```bash
source ./scripts/load_env.sh
```

### 4. Establish SSH key-based access from the development host

If an SSH key is not available on the development host, generate one:

```bash
ssh-keygen
```

Copy the local SSH public key to the Raspberry Pi target account:

```bash
ssh-copy-id "${RPI_USERNAME}@${RPI_ADDRESS}"
```

Verify passwordless SSH access from the development host:

```bash
ssh "${RPI_USERNAME}@${RPI_ADDRESS}" hostname
```

Validation should confirm that SSH login succeeds without interactive password prompts.

### 5. Run automated provisioning

Open the [Python devcontainer](../../.devcontainer/python/), then change to [controller/](../../controller/) and run the provisioning script shown below.
The script executes the Ansible workflow that synchronizes the repository, installs uv and the controller's `rpi` group as [Python dependencies](#python-dependencies) describes, and configures the Raspberry Pi runtime environment.

```bash
./scripts/setup_rpi.sh
```

Verify that the venv imports `picamera2` and `websockets`:

```bash
ssh "${RPI_USERNAME}@${RPI_ADDRESS}" '~/venv/bin/python -c "import picamera2, websockets"'
```

### 6. Run camera service over SSH

After provisioning completes, connect to the Raspberry Pi host and start the camera service from the synchronized repository.

```bash
ssh "${RPI_USERNAME}@${RPI_ADDRESS}"
source ~/venv/bin/activate
cd ~/dust-mite/controller
./scripts/run_camera_stream.sh
```

The service starts a websocket camera stream and keeps running in the active SSH session until interrupted.

From the development host, set `STREAM_CLIENT_URI` to the Raspberry Pi camera websocket endpoint before starting the controller streamer:

```bash
export STREAM_CLIENT_URI="ws://${RPI_ADDRESS}:8765"
```

To persist this value in repository configuration, set `STREAM_CLIENT_URI=ws://<raspberry_pi_hostname_or_ip>:8765` in [.env](../../.env) and reload the shell environment:

```bash
source ./scripts/load_env.sh
```
