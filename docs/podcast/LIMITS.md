# Supported scope

The podcast pipeline accepts 25 fps projects, one logical camera angle (optionally split into files), and one to three microphones. It produces 48 kHz, 24-bit PCM stems. For a confirmed three-mic repair, set the physical A/B/C roles and supply the verified turn ranges in [project configuration](CONFIG.md). Synchronization confidence, drift and media gaps must be inspected before accepting a candidate.

Automatic text review is an agent operation; technical verification alone does not establish meaning or listening quality. Speech recognition can mishear names and editing intent. The opinion path holds insufficient/uncertain recognition until an explicit text correction is saved.

The legacy fixed-command review executor has its own limit of 10 seconds per explicit deletion. The podcast opinion and batch commands operate on their registered, versioned candidate and support their own bounded actions. Unsupported frame rates, multicam, nesting, complex effects and retiming need separate verified handling.

Candidate XML, mock previews and process success are different from an actual Premiere import/readback. `PUBLISHED_PENDING_MEDIA_PROOF` requires media inspection when duration metadata differs. Check the affected picture and audio before calling the result complete.

Host rollback uses a verified Premiere checkpoint and preserves the changed working copy. Returning an offline parent reference is not a host rollback.

Full-library visual understanding, vector retrieval and 3D/whitebox tools are outside this podcast release. See the [test record](../en/RELEASE_STATUS.md) for platform and hardware evidence.
