# Z3: Runtime Security Platform

Status: implementation in progress; production readiness and live service health are not established.

---

## Overview

Z3 is designed around three independent rooms: EVK verifies integrity, Gemini-Box analyzes and isolates questionable inputs, and ACM determines compliance. Esperanto carries versioned messages; Kill Vector is the enforcement mechanism.

The platform combines:

- EVK integrity verification
- EVK integrity verification
- Gemini-Box hardened analysis and quarantine
- ACM adversarial compliance evaluation
- Runtime enforcement controls
- Compliance evaluation
- Evidence generation
- Dashboard-based monitoring

---

## Current implementation status

This repository contains the EVK Rust integrity verifier, a legacy dashboard/orchestrator, and a C Kill Vector prototype. These are not, by themselves, evidence that all Z3 rooms are integrated or that a live deployment is healthy.

The versioned Esperanto v1 JSON Schema is in `protocol/esperanto-v1.schema.json`. `evk validate-message` checks structure only; `evk verify-message` verifies the Ed25519 signature and evidence digest against an explicitly supplied trusted public key, expected origin, and key ID. Key distribution and lifecycle remain external; see [`protocol/README.md`](protocol/README.md).

---

## Architecture

Z3 consists of:

### EVK Core

Deterministic verification engine responsible for:

- Bundle verification
- SHA-256 manifests
- Integrity checks
- Evidence generation

### Three operational rooms

Defensive analysis rooms providing:

- Independent verification perspectives
- Threat detection
- Compliance checks
- System evaluation

### Enforcement Layer

Runtime controls including:

- Kill Vector subsystem
- Enforcement policies
- Safe demo mode
- Production safety controls

---

## Repository Structure

See the source tree and CI workflow for implementation details.

---

## Deployment

When deployed and health-checked, the control plane can provide:

- Interactive dashboard
- Pipeline execution
- Health reporting
- Verification results
- System monitoring

---

## Safety Notes

Production enforcement deployments should:

- Use dedicated hosts
- Require administrator approval
- Protect cryptographic keys
- Maintain audit logging

---

## License

MIT Licensed