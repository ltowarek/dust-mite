# A car agent session's agent runs on the host until Docker Sandboxes can serve the car

A car agent session's agent needs the car's serial port, to flash and monitor the car, and a Docker Engine, to build the images and run a DUT run.
On the maintainer's host, as the maintainer, it has both, and also everything else the maintainer holds: the `gh` login, the SSH keys, the AFK GitHub App's second private key, and the host's Docker socket, which is equivalent to root on the host.
Since [#412](https://github.com/ltowarek/dust-mite/issues/412), the Repository admin role is exempt from the **Require review** ruleset, so an agent that reaches any of these can merge a pull request without review.
The agent reads untrusted content, such as comments on this public repository, so a prompt-injected agent is a real threat and not only a mistaken one ([#415](https://github.com/ltowarek/dust-mite/issues/415)).

The intended boundary is an agent sandbox built on Docker Sandboxes (`sbx`): a microVM with its own kernel and Docker Engine, outbound traffic denied unless allowed, and a host proxy that injects the Claude credential and a read-only AFK App token, so that the agent reads neither.
A prototype with `sbx` v0.55.0 on the maintainer's host ([#467](https://github.com/ltowarek/dust-mite/issues/467)) found the following:

- **Serial port through `--usb`:** the flag is hidden and experimental.
  It moves the car onto the VM's USB bus, but the guest kernel is built without `CONFIG_USB_ACM` and loads no modules, so no `/dev/ttyACM*` appears ([docker/sbx-releases#975](https://github.com/docker/sbx-releases/issues/975)).
  After the sandbox is removed, the host does not reattach the car until it is replugged.
- **Serial port through an RFC2217 bridge:** the sandbox and the containers nested in it reach `esp_rfc2217_server` on the host, but every flash from the sandbox failed.
  From a host-network container, the bridge flashes the car once the server uses esptool's USB Serial/JTAG reset sequence and a client wrapper makes esptool treat `rfc2217://` ports as USB Serial/JTAG.
  Every chip reset re-enumerates the car's USB device, sometimes under a new name, and the bridge keeps serving the port it first opened, which is then dead.
  Monitoring therefore fails, and no DUT run was tried.
- **Car on the LAN:** the sandbox and the containers nested in it reach the car over HTTP and WebSocket, while the default-deny policy blocks the host's own LAN address.
- **Outbound allowlist:** a deny-all policy with an allowlist of GitHub, Docker Hub, Anthropic, the package registries, the apt mirrors, GitLab, Playwright's downloads, Espressif's downloads and the car's address covers every image build.
  What a DUT run fetches at test time is not yet known.
- **Images:** every image a DUT run builds also builds in the sandbox's own Docker Engine, in 527 s the first time and 4 s from cache, once the sandbox's Docker volume is raised from 10 GB to 60 GB.
- **Claude credential:** a subscription login works through the host proxy, and the sandbox holds only placeholder tokens.
- **GitHub credential:** the `github` secret takes a read-only AFK App installation token passed in on standard input, not `gh auth token`.
  The sandbox holds only a placeholder, GitHub refuses writes with HTTP 403, and a new token reaches a running sandbox.
- **Non-interactive start:** `sbx run` with `-p` runs without a TTY and returns the agent's exit status.
- **Account:** `sbx` requires a Docker sign-in, and its telemetry can be turned off.

Docker Sandboxes therefore cannot serve the car yet, and the agent runs on the host, as the maintainer, for now.
Everything that does not depend on where the agent runs is built as it would be for an agent sandbox.
The car agent session gives the agent a `gh` that mints a read-only AFK App token for each call, never `gh auth token`, puts the text of the ticket or pull request in the agent's prompt, and makes a full clone as the agent's workspace.
An App installation token lasts an hour and the agent may run 180 minutes, so the session mints its own write tokens right before its writes ([#322](https://github.com/ltowarek/dust-mite/issues/322)).
It receives the agent's commits only as a git bundle with the agent's structured output, checks their base and protected paths in its own clone, and does every write as the AFK App.
One launcher in the `afk` package starts the agent; its host implementation runs `claude -p`, and an `sbx` implementation replaces it without other changes.

## When to move to Docker Sandboxes

[#492](https://github.com/ltowarek/dust-mite/issues/492) moves the agent into Docker Sandboxes when either of the following holds:

- `sbx`'s guest kernel exposes a `--usb` CDC-ACM device as `/dev/ttyACM*` ([docker/sbx-releases#975](https://github.com/docker/sbx-releases/issues/975)).
- An RFC2217 bridge survives the chip's USB re-enumeration, by reopening the port through its `/dev/serial/by-id` link, and esptool treats `rfc2217://` ports as USB Serial/JTAG.

## Considered Options

- **Docker Sandboxes now.**
  Rejected for now: neither `--usb` nor the RFC2217 bridge gives the agent a usable serial port.
  Docker Sandboxes remains the target, because every other finding of the prototype passed.
- **gVisor.**
  Rejected: it runs as a runtime of the host's Docker Engine, Docker inside a gVisor container and serial-port passthrough are both limited, and it has no proxy that keeps the credentials out of the agent's reach.
- **A separate host user with rootless Docker.**
  Rejected: the agent shares the host's kernel and LAN, and nothing provides an outbound allowlist or a credential proxy.
- **Sysbox.**
  Rejected: it runs as a runtime of the host's Docker Engine and shares the host's kernel, and it provides neither a credential proxy nor an outbound allowlist.
- **An Incus VM.**
  Rejected: its full guest kernel could serve the car, but the outbound allowlist, the credential proxy and the upkeep of its image would all be built and maintained by hand, while Docker Sandboxes provides them and lacks only a kernel option.
- **Claude Code's sandbox mode.**
  Rejected: it covers only shell commands, and Docker does not run inside it, while a DUT run needs Docker ([ADR 0011](0011-publish-afk-work-from-a-job-the-agent-never-ran-in.md)).

## Consequences

- The agent runs as the maintainer.
  It can read the maintainer's `gh` login, SSH keys and the AFK App's second private key, and reach the host's Docker socket, so a prompt-injected agent can merge a pull request without review.
- The read-only tokens, the empty `gh` config, the bundle hand-over and the protected-path check stop only an agent that follows its instructions: an agent that runs as the maintainer can also change the `afk` package that the session runs from.
- The agent can read the Wi-Fi password, because the firmware it builds and flashes needs it.
  The car shares the maintainer's Wi-Fi network, so the password opens that whole network.
- The `DUT run` check run reports the agent's structured output, so its result is the agent's word.
- Moving to Docker Sandboxes replaces the launcher, including the `gh` wrapper, which reads the AFK App's second private key as the agent, and updates this ADR and the [AFK development guide](../development/afk.md#car-agent-session); the rest of the car agent session stays as it is.
