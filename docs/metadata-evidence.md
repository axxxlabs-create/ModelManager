> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Metadata evidence and deferred Name Intelligence

## Implemented evidence records
The CMS accepts user-submitted evidence records linked to a profile, gallery or
anonymous candidate. Each record stores field name, value, source type/reference,
capture timestamp, optional confidence (0–1), verification state, reviewer and
notes. New evidence defaults to `unverified` and `private`. Only administrators
can set the verification state and reviewer notes.

Evidence remains an assertion with provenance. A user-provided statement, EXIF
value, filename, or external URL must not be silently upgraded to verified fact.
The CMS does not fetch evidence URLs.

## Deferred extraction and Name Intelligence
Automated EXIF/IPTC/XMP extraction, filename/folder observations, conflict
resolution, suggestion ranking, `name_segments`, `name_generation_history`,
and `name_segment_feedback` are not implemented in this build.

When implemented, only reviewed/approved source segments may feed temporary
display-label generation. Stable candidate/model IDs must remain opaque and
unchanged. Generator version, locale, source segment IDs, timestamp and reviewer
decision must be recorded. Feedback must never silently promote a segment.
