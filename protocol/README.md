# Esperanto v1

`esperanto-v1.schema.json` is the canonical shape for messages exchanged by EVK, Gemini-Box, and ACM. The identical schema and example are copied into each component repository so its CI can validate independently; the integration runner checks that the schema copies match.

The envelope identifies its protocol/version, message and event, origin, event time, evidence context, integrity metadata, status, and component payload. `integrity.digest` is SHA-256 of the exact evidence bytes. `integrity.signature`, when present, is Ed25519 metadata.

The current validators check structure and field formats only. They do **not** verify the evidence digest against a file or cryptographically verify the signature. An unsigned or structurally valid message must not authorize Kill Vector enforcement. Enforcement remains separately human-approved.
