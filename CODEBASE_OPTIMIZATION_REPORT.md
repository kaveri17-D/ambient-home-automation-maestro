# Codebase Optimization Report

## 1. Dependencies & Dead Code Removed
- **Frontend (`frontend/package.json`):** Uninstalled 3 unused `@radix-ui/*` packages (`@radix-ui/react-dialog`, `@radix-ui/react-select`, `@radix-ui/react-tabs`), removing **32** transitive npm packages (`494 → 462` audited packages, `0` vulnerabilities).
- **Frontend Components:** Audited all `.tsx` components under `frontend/src/components/`; all are actively referenced.
- **Repository & Build Hygiene:** Cleaned stale `.next/dev` and `.next/cache` before production `next build`, and ran `git gc --prune=now`.

## 2. Measurable Before / After Sizes
| Artifact | Before | After | Reduction |
|---|---:|---:|---:|
| `.git` repository | 6.0 MB | **972 KB** | **-84.2%** |
| `frontend/.next` build | 354 MB | **60 MB** | **-83.1%** |
| `frontend/node_modules` | 697 MB | **694 MB** | -3 MB (-32 pkgs) |
| `backend/.venv` | 6.0 GB | 6.0 GB | Retained local ML/ASR test stack (`requirements-bench.txt`) |
