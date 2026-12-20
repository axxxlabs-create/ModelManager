> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Reverse-image-search integration

The current baseline supports perceptual-hash similarity over indexed local media and uploaded-image query workflows. Keep this capability local and usable without external providers.

## API contract target
`POST /api/reverse-search` accepts either an indexed `image_id`, a permitted local media reference, or an uploaded image. Never accept arbitrary filesystem paths from clients. Validate upload size, pixel count, format, and decode safety. Return stable media IDs, similarity score/distance, dimensions, source URL/page, and safe local thumbnail references.

## Matching behavior
- Prefer local indexed candidates and cached features; compute missing features asynchronously with bounded work.
- Clearly label score semantics and sort direction; perceptual similarity is not identity or copyright proof.
- Deduplicate results and exclude the query item where appropriate.
- Paginate large indexes and use indexes/candidate prefilters; avoid O(N) full-resolution decoding per request.
- Optional remote providers must be opt-in, HTTPS-only, documented, and must not receive images without explicit user action.

## UI
Each result may expose Select and Find similar. Support both remote result URLs (download only through a guarded server fetch) and local indexed media IDs. Show score, dimensions, source link, and local/remote provenance. Keep selection state explicit and provide cancellation/loading/error states.
