# ticket618 — strict Nova proposal envelope reconciliation

PR: pending
Branch: `fix/nova-duplicate-envelope-618`

## Problem / goal

The fresh deployed v72 plan-only run still fails proposal validation with `extra_forbidden` at `proposal`; raw Nova output is not retained, so the exact wrapper shape is unknown. This ticket will record a narrow compatibility change that accepts only exact duplicated envelope fields while preserving strict typed validation.
