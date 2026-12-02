# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `1.0.x` | :white_check_mark: |
| `< 1.0.0` | :x: |

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues.

Instead, report them privately using **GitHub Security Advisories** ("Report a vulnerability" under the **Security** tab of this repository):
https://github.com/TheLioN25/g502-profile-manager/security/advisories/new

When reporting, please include:
- A clear description of the vulnerability and potential impact.
- Steps to reproduce or a proof-of-concept.
- Your environment details (Linux distribution, Python version, `libratbag` version).

## Security & Privilege Notes

- **Hardware Access (`ratbagd`):** `g502-profile-manager` communicates with the mouse hardware through `ratbagctl` / `libratbag` (`ratbagd` D-Bus daemon) and does not require running the GUI or user daemon as `root`.
- **User Service & Local Storage:** The background engine runs as a `systemd --user` service (`g502-profile-manager.service`) and persists profiles atomically with file locking under `~/.config/`.
- **No Remote Telemetry:** The application operates locally on your machine without remote telemetry or external network calls.
