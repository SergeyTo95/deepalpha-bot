# Velyon Media Storage — R2 gallery

Feature flag is OFF until credentials and live acceptance checks are available.
Create a private R2 Standard bucket named velyon-media; disable public access,
r2.dev, custom public domains, and any object caching. Create a bucket-scoped
Object Read & Write API credential. Store only in Railway service secrets:
VELIA_R2_ACCOUNT_ID, VELIA_R2_ACCESS_KEY_ID, VELIA_R2_SECRET_ACCESS_KEY,
VELIA_R2_BUCKET=velyon-media. Existing VELIA_STORAGE_ROOT_KEY is used with a
separate media key purpose; application encryption must be enabled.
Then enable VELIA_R2_GALLERY_ENABLED=true after verifying an isolated test upload,
download, other-owner denial, selective deletion, all deletion and remote purge.

All new uploaded image files on the existing idempotent attachment API can be
stored encrypted in R2. Ordinary JPEG/WebP without readable text are resized
to max 1920px and re-encoded at quality 85; text-bearing and PNG/alpha images
preserve dimensions and are encoded losslessly, removing embedded metadata.
This is not a medical imaging archive, and OCR is not visual analysis. Original
uploads discarded before this rollout cannot be recovered. Legacy images still
stored in PostgreSQL need separate migration. No generated image/video storage
is changed. Storage quotas are based on server commercial entitlement; MAX
requires a verified entitlement provider returning max. No cross-user dedup.
User-level dedup, client-side optimization, thumbnails/cache and direct
encrypted client transfers are not enabled in this first release.

Gallery API, existing bearer authentication:
GET /mobile-api/v1/gallery?limit=40&before=<last-photo-id>
GET /mobile-api/v1/gallery/{id}/content
POST /mobile-api/v1/gallery/delete { "ids": ["..."] } (max 100)
POST /mobile-api/v1/gallery/delete { "all": true, "confirm": "DELETE_ALL_PHOTOS" }
Deleting removes image links and extracted text, not the conversation or previously
generated assistant responses. Objects become inaccessible immediately after
database commit; physical deletion retries on the existing backend. Storage quota
includes objects awaiting physical deletion. Do not advertise instant physical
erasure, and note that backups may preserve historical data. No new Railway
services. Never expose R2 credentials or plaintext images through public URLs.
