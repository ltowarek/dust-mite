# DualSense setup for dust-mite

This guide specifies the procedure to:

1. Configure non-root hidraw access and the `/dev/dualsense` name on Linux.
2. Put a DualSense controller into pairing mode and verify host-side visibility.
3. Find the DualSense hidraw path and configure the devcontainer device passthrough in [.devcontainer/python/docker-compose.yml](../../.devcontainer/python/docker-compose.yml).
4. Start the Python devcontainer and verify controller visibility.

## 1) Install udev rules

Install the udev rules on the host to grant non-root read/write access to the hidraw device and to name it `/dev/dualsense`, over both USB and Bluetooth:

```bash
sudo ./controller/scripts/install_udev_rules.sh
```

This creates `/etc/udev/rules.d/70-dualsense.rules` and reloads rules.

Earlier versions of the rules do not create `/dev/dualsense`, and with them `find_dualsense.sh` finds no controller.
A host with the earlier rules must run `install_udev_rules.sh` again.

## 2) Enter pairing mode

1. Turn the controller off.
2. Press and hold **Create** + **PS** buttons together for about 5 seconds.
3. Release when the light bar starts blinking rapidly (blue): this means pairing mode is active.

Pair the controller with the Linux PC.

Connection verification:

```bash
./controller/scripts/find_dualsense.sh
```

The script prints the controller's hidraw path, for example `/dev/hidraw4`, when the controller is connected.
It prints nothing and exits with status 1 when no controller is connected.

If the controller does not connect because of an existing pairing record, remove the device in Linux Bluetooth settings and repeat the pairing procedure.

## 3) Configure the devcontainer device passthrough

Run [`find_dualsense.sh`](../../controller/scripts/find_dualsense.sh) to get the current hidraw path and update the following location.

The `hidrawN` number may change if the controller is reconnected or the host is rebooted.
Re-run the script and update the configuration if the number changes.

The entry uses the `hidrawN` path on both sides rather than `/dev/dualsense`, because hidapi in the container takes the device's kernel name from sysfs and opens `/dev/hidrawN`.

### [.devcontainer/python/docker-compose.yml](../../.devcontainer/python/docker-compose.yml)

Uncomment the `devices` section and set the entry.
Replace `hidrawN` with the path that `find_dualsense.sh` printed:

```yaml
devices:
  - /dev/hidrawN:/dev/hidrawN
```

## 4) Start the Python devcontainer and verify controller visibility

1. Rebuild or reopen the `Python` devcontainer.
2. In the devcontainer terminal, verify HID visibility:

	```bash
	./controller/scripts/verify_hidapi.sh
	```

	Verify that `DualSense Wireless Controller` is listed and that an input report is read.
3. Start the controller process:

	```bash
	controller
	```

If the controller is not visible in step 2, validate the `devices` entry in [.devcontainer/python/docker-compose.yml](../../.devcontainer/python/docker-compose.yml) and reconnect the controller on the host.
