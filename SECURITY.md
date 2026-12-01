# Security Policy

## Reporting a vulnerability

**Do not open a public issue for a security vulnerability.**

Report it privately through GitHub's
[Report a vulnerability](https://github.com/HPC-Guru/agent-factory/security/advisories/new)
form. You should get an acknowledgement within 7 days and a fix or a plan within 30 days.

Please include: affected version or commit, reproduction steps, and the impact you believe it has.

## Supported versions

The `main` branch is the only supported version. Fixes land there.

## Scope

In scope:

- Authentication and session handling in the web console
- Guardrail bypass — an agent taking an action outside its allowlist, autonomy level, or budget
- Prompt injection from researched web content that changes agent behaviour or exfiltrates data
- Secret or credential exposure in logs, exports, the API, or the console
- Sandbox or container escape from the Docker services
- SSRF through the research tools

Out of scope:

- Findings that require an already-compromised host or the owner's own credentials
- Denial of service through deliberately excessive local resource use
- Vulnerabilities in third-party dependencies with no exploitable path in this code — report those upstream
- Missing hardening that has no demonstrated impact

## Handling secrets

API keys are stored encrypted and are write-only in the console. If you believe a key has been
exposed, rotate it at the provider first, then report. Never include live credentials in a report.
