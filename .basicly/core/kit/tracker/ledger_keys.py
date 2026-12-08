from __future__ import annotations

EXTRACTED = "EXTRACTED"

PROVENANCE_KEY = "provenance"
SOURCE_KEY = "imported_from"
DIGEST_KEY = "import_digest"

RESERVED_KEYS = frozenset({PROVENANCE_KEY, SOURCE_KEY, DIGEST_KEY})

EDGE_FROM = "from"
EDGE_TO = "to"
EDGE_TYPE = "type"

ASSERTED_BY_KEY = "asserted_by"
ASSERTED_AT_KEY = "asserted_at"

DETAIL_KEY = "detail"
