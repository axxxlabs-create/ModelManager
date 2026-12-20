> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Face candidates, review and identity approval

## Existing local grouper
The bundled `scripts/group_faces_termux.py` uses OpenCV YuNet face detection and
SFace feature similarity. The memory-conscious version streams image paths, downsizes large
images, stores running centroids, defaults to dry-run and never moves or deletes
original photos. Its output is approximate and may contain false matches or
splits. It does not identify people.

The Model CMS does not yet include an automatic detector/embedding worker. The
bundled local script can generate `grouping_report.csv` in `--report-only` mode
without copying any photos. The CMS accepts manually assembled candidate groups
from indexed image IDs or imports that CSV through `scripts/import_face_groups.py`. The importer maps
source paths to existing indexed media and creates new anonymous candidate IDs;
it ignores `Person_001` labels and never copies source files.

## Candidate review
Candidate IDs are opaque `Candidate-...` values. Candidate records link to
existing indexed images, not duplicate originals or public biometric templates.
Review decisions are attributed and audited:
- `accepted_as_cluster`: accept only the visual grouping;
- `split`: move selected media into a new anonymous candidate;
- `merged`: combine candidate media references;
- `rejected`: reject the visual grouping;
- `uncertain`: defer a low-confidence grouping.

Split/merge is blocked while identity claims exist on the affected candidate,
so evidence and approval history cannot silently become detached.

## Identity claims
A separate claim requires user-supplied proposed label, consent basis, explicit
consent confirmation, adult-subject confirmation backed by evidence, and evidence
text. Public identity display additionally requires separate explicit confirmation.
Only administrators can approve, reject, request more evidence or revoke. Moderators
cannot approve identity, and an administrator cannot approve their own claim. Similarity scores never satisfy evidence requirements.

No face-to-name lookup, automated identity naming, public face search, or minor
identity workflow is supported. Do not process media for identity claims unless
you have authority and documented consent/lawful basis.

## Boundaries
The CMS does not yet generate face crops/contact sheets or run batch face analysis
inside the ImageSpider queue. Candidate media IDs are visible only to the owner
and authorized administrator. No embeddings are persisted by the CMS.
