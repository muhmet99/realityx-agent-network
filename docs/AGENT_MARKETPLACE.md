# REALITYX Agent Registry and Marketplace

Support first-party, user-created, and third-party agents.

## Package contract (proposed v1)
Every package declares unique id, name, description, creator, semantic version, languages, scenario categories, required model capabilities, tools and permission scopes, workflow export or service endpoint, configuration schema, health check, changelog, license, checksum/signature and compatibility range.

## Lifecycle
Draft -> validation -> security review -> publish -> install -> configure -> enable/disable -> update/rollback -> uninstall.

## Commercial models
Free, one-time purchase, subscription, and creator revenue share are planned. Payment processing is not connected in the local-first MVP; never collect card data in REALITYX. A later marketplace backend must verify purchases server-side and enforce licenses.

## Security
Treat submitted workflows, prompts, code and tools as untrusted. Never auto-import or execute a purchased workflow without admin review and explicit install. Use least-privilege scopes, isolated execution, timeouts, quotas and audit logs. Keep credentials outside packages; bind secrets at installation. Pin versions and verify checksums/signatures. Require explicit permission before agents call phones, spend money, or access private data.

## Initial built-in role definitions
Scenario Director, Persona Actor, Speech Coach, Performance Evaluator, and Language Adapter. These are starter role definitions, not yet independent autonomous agents.
