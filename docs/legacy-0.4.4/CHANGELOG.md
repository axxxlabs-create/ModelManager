# Changelog

## 0.4.2-model-cms — 2026-12-09
- Added an integrated Model CMS on the existing Flask app and canonical SQLite database.
- Added first-account administrator bootstrap, scrypt passwords, signed sessions, CSRF checks, login throttling, and role-based authorization.
- Added private-by-default profiles and galleries, indexed media references, public directory, comments, favorites, and reports.
- Added anonymous face-candidate records, review decisions, consent/evidence identity claims, and administrator-only approval/revocation.
- Added metadata provenance, moderation queues/actions, and append-only audit events.
- Added pre-migration SQLite online backup and the Termux face-grouper CSV-to-candidate importer.
- Added responsive CMS UI and deployment/privacy documentation.
- Legacy crawler, search, media, queue, and upscaler routes are retained; production public exposure remains unsupported without a separate access-control review.

## 0.4.1
- Added Termux:Boot installation, status, stop, and uninstall scripts.
- Added automatic WebUI/worker startup guidance and operational caveats.

## 0.4.0
- Unified crawler, local media index, search, reverse-image similarity, video support, shared queue, and hybrid image upscaling.


## 0.4.3-model-cms
- Fixed CMS request middleware rejecting bodyless GET/HEAD requests because Content-Length is absent.
- Kept mandatory Content-Length enforcement for state-changing CMS requests and retained the 16 KiB body ceiling.
- Added regression coverage for read requests, empty mutations, boundary-sized payloads, and oversized payloads.

## 0.4.4-model-cms
- Permit bodyless DELETE requests while retaining the CMS mutation payload cap.
- Require Content-Length for POST, PUT, and PATCH; allow bodyless DELETE requests.
- Add regression coverage for bodyless DELETE and missing-length body-bearing methods.
