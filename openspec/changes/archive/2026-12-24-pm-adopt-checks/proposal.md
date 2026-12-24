# Proposal

## Why

The record standard is instruction only, so a careless session can write a record nothing else can use.

## What Changes

- `ccst pm adopt|unadopt|status`.
- In an adopted project, adds and updates of `workstream-status` and `deadlines` records are checked.
- Duplicate warnings and a `ccst doctor` check.

## Capabilities

### New Capabilities
- `cli/pm-record-checks`: adoption, checks, warnings, doctor.

## Impact

`ccst pdata add` and `update` gain checks only in adopted projects. No schema or format change. Minor version.
