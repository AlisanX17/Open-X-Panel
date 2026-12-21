# Remote OpenVPN Agent implementation

## Provisioning flow
- The panel stores each outside VPS as a BackPack SSH node. SSH credentials remain encrypted in the panel database and the host key fingerprint is pinned.
- The panel uploads the dedicated remote Agent and installer through SFTP over that SSH connection.
- The remote installer creates an isolated OpenVPN instance at `/etc/openvpn/server/openx`, an isolated Agent state directory, and dedicated systemd units. Existing OpenVPN, BackPack, and legacy Open-X Agent paths are not overwritten.
- The remote Agent is not exposed on a public TCP management port. The panel invokes a one-shot SSH stdio bridge which talks to the Agent's authenticated local Unix socket.
- The panel routes client create/revoke/enable/disable/kick/config and status/usage operations through the selected remote node.
- The VPN UDP/TCP port is selected against both host listeners and ports already registered in the panel. The UI returns the selected port and reminds the operator to allow it in the VPS provider firewall.

## Removal
- Remote removal requires an admin action and no undeleted VPN users. It removes only the dedicated Open-X remote VPN directory, Agent state/token, systemd units, and one matching copy of its firewall rules. OpenVPN packages, BackPack, and unrelated services are retained.
- Panel removal keeps data by default. A second explicit `PURGE-DATA` confirmation is required to remove the Docker database volume, `.env`, source checkout, and panel encryption key.

## Verification performed
- Python files compile.
- Shell scripts pass `bash -n`.
- Frontend JavaScript passes `node --check`.
- Docker Compose YAML parses.
- Backend SQL migrations 001 through 008 execute in order against SQLite.
- A live end-to-end test still requires pushing this branch, allowing GitHub Actions to publish the API/Web images, then provisioning against actual Iran/outside VPS hosts.
