# Current release audit

Read README.md, docs/ARCHITECTURE_V1.md, docs/SECURITY_V1.md and docs/VERIFICATION.md. The original audit is retained in docs/legacy-0.4.4/SYSTEM_AUDIT.md.

Previously anonymous legacy media/crawl/local-file endpoints now require admin and CSRF. New APIs enforce ownership and publication for metadata and bytes. Imports/uploads have tested rights/consent boundaries. Original CMS sessions are superseded and data retained.

Real credentials, biometric inference, physical Android, live MariaDB and production deployment require target-environment acceptance.
