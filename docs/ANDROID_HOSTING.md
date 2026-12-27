# Android phone-host deployment (Termux)

## Decision and support boundary

The Android phone is the primary host for the first local REALITYX installation. This is a constrained, single-device deployment, not a production-equivalent Linux server.

The approach to validate is Android + Termux, Debian ARM64 under PRoot-Distro, FastAPI and the current SQLite-backed API, and n8n 2.x installed through npm inside Debian. Services stay bound to loopback. Termux:Boot and a wake lock provide best-effort restart/background operation.

PRoot-Distro is not Docker and does not provide real kernel namespaces, cgroups, seccomp, systemd or full container isolation. Filesystem-heavy workloads are slower, and long-running services must be launched individually. Do not run Docker Compose inside PRoot and assume it is equivalent to Docker Engine.

## Critical n8n version constraint

Current n8n documentation states:
- n8n 3.x is distributed through Docker and no longer supports npm installation.
- The npm package remains on the 2.x line, which receives security fixes but not normal 3.x feature development.
- The npm installation path requires Node.js 20.19 through 24.x.

Therefore, a phone-only host without a real Docker Engine has a material trade-off: it can attempt a pinned n8n 2.x npm deployment, but it cannot be assumed to run the current n8n 3.x Docker deployment. Keep the n8n integration behind a versioned adapter so the orchestrator can later be upgraded or moved without rewriting scenario definitions.

Before choosing a production pin, test exact Node.js and n8n versions on the target ARM64 device. Native npm dependencies may fail or require compilation in the Android/PRoot environment. Record the tested version matrix.

## Resource and reliability constraints

- Android may stop background processes under memory pressure, battery optimization or vendor-specific power management.
- A wake lock reduces sleep-related interruptions but does not make Android a reliable 24/7 server.
- PRoot adds overhead; database, workflow execution and model inference compete for limited RAM, CPU, storage and battery.
- Local LLM inference is optional and must be benchmarked separately. Do not assume Ollama's standard Linux Docker deployment works on Android.
- Keep the first installation lean: one API process, one n8n main process, SQLite for the prototype, and no local vector database or PBX until basic stability is measured.
- Avoid queue mode and multi-worker execution on the phone.
- Keep the phone charging, ventilated and on stable Wi-Fi during long tasks. Continuous operation may cause heat and battery wear.

## Staged installation plan

Do not execute the full installation until the compatibility preflight has passed.

### Stage A — Android preflight

A read-only diagnostic script is available at scripts/android/preflight.sh. After cloning the repository in Termux, run:

    bash scripts/android/preflight.sh

It reports Android release, CPU ABI, memory, storage and installed Termux packages. It does not install software or change settings. Also record the Termux installation source/version and whether the device can stay on Wi-Fi and power for long-running tasks.

Do not install Termux and its add-ons from mixed signing sources. Use the same trusted distribution source for Termux and Termux:Boot.

### Stage B — Termux base

Install Termux from F-Droid or official Termux GitHub releases. In Termux, update packages and install tools needed for PRoot-Distro, Git and process control. Install PRoot-Distro and create a Debian ARM64 userland.

### Stage C — Debian runtime

Inside Debian:
- Install Python, pip/venv, Git, certificates and build tools.
- Install a supported Node.js version (20.19–24.x for n8n 2.x npm path).
- Install a pinned n8n 2.x version only after ARM64 compatibility tests.
- Keep application data under persistent internal app storage, not transient /tmp.
- Run FastAPI and n8n as separate processes with explicit logs and restart scripts.

### Stage D — Local integration

- Keep the API on 127.0.0.1:8000 and n8n on 127.0.0.1:5678.
- Configure the API's n8n base URL to the local loopback endpoint.
- Use SQLite for the initial single-user phone deployment.
- Import current workflow exports only after the installed n8n version accepts them; verify each workflow manually.
- Run health checks and a test scenario end-to-end before enabling background startup.

### Stage E — Best-effort boot and background operation

Install and open Termux:Boot once, then add a startup script under ~/.termux/boot/. The script should acquire a wake lock and launch PRoot processes. Disable battery optimization for Termux and its boot add-on where Android settings permit. Validate reboot recovery and process survival with screen off.

Android 10 and vendor policies may still interrupt execution. REALITYX must persist run state and recover incomplete work after a restart; it must not rely on an in-memory process surviving indefinitely.

## Features deferred on phone host

- Full Docker Compose stack: not supported by this rootless PRoot design.
- Current n8n 3.x Docker-only release: not available through npm-only phone deployment.
- Heavy local LLM inference: optional, benchmark first; remote model provider can be used if the user approves data transfer and any cost.
- Asterisk/FreeSWITCH PBX: not part of the first phone-host milestone; native telephony integration has additional Android and carrier constraints.
- Vector database: defer until RAM/storage tests justify it.
- Marketplace package sandboxing: cannot rely on PRoot as a strong security boundary.

## Security rules

- Never expose n8n editor or API ports to the public internet directly.
- Do not store API keys in Git, workflow exports, shell history or logs.
- Keep credentials in protected app-private storage and restrict file permissions.
- Use local-only access until authenticated remote access is designed.
- Treat PRoot as a convenience environment, not a security sandbox for untrusted agents.
- Do not install third-party agent packages with unrestricted shell or filesystem access.

## Acceptance tests before calling phone hosting usable

1. Confirm ARM64 ABI, free storage and available RAM.
2. Install Termux and Debian PRoot successfully.
3. Confirm Node.js version meets n8n 2.x requirements.
4. Install and start the pinned n8n version without native dependency errors.
5. Start FastAPI and pass /health.
6. Open n8n and REALITYX from the phone browser using loopback.
7. Import and activate workflow exports.
8. Execute one full request through API → n8n → API and verify persisted results.
9. Reboot the phone and verify best-effort automatic startup.
10. Leave the screen off and measure whether services survive; record failures honestly.

A successful shell install is not proof of reliable 24/7 hosting. Mark phone hosting experimental until repeated reboot, idle, heat and load tests pass.
