# Personal Sync over the active connection: full collection and import

Refs #128. Implementation contract; this document does not advertise support.

`phone_scope` continues to use `personal_sync.scoped_data` with the acknowledged
membership reference. `two_way` (full collection) and `phone_import` (Notes
import) do not share that membership ledger. Do not use an empty, synthetic,
or wildcard membership manifest to represent either mode.

## Negotiation and framing

Full collection and import require **separate bilateral capability evidence**:
an extension of the existing connection feature, advertised for each requested
module in the capability bodies actually exchanged on the original reader.
The code point must be allocated from the shared capability registry during
implementation. Marker 8 alone continues to mean the existing scoped contract.
Neither marker is enabled by this specification.

Both peers must also have exchanged and acknowledged current shared settings.
The effective `auto_mode` must be `connection`; the effective `content_mode`
must be `two_way` or `phone_import`. Compare the full relevant registers,
including owners and counters. Equality of the visible settings alone is
insufficient. A time or Custom edit does not replace the content policy.

The extension uses the message kind `personal_sync.connection_data`. Its body
has exactly these fields:

```json
{
  "format": 1,
  "content_mode": "phone_import",
  "settings_sha256": "62ff4324c1c68b6eb1f418ca319b37a154ddd46d21c5a73ee2221f66d6b9a54c",
  "kind": "personal_sync.request",
  "body": {
    "format": 14,
    "run_id": "22222222-2222-4222-8222-222222222222",
    "trigger": "auto_connection",
    "modules": ["notes", "tasks"]
  }
}
```

`settings_sha256` is the SHA-256 of UTF-8
`magnolie-personal-connection-settings-v1`, one NUL byte, then the canonical
bytes of an object with exactly `auto_mode`, `content_mode` and `skip_deletions`
from the validated `personal_sync.shared_settings` registers. Each value is
its raw register object or JSON `null` if absent. The digest identifies the
exact agreed content settings and does not confer authority. It is exactly
64 lowercase hex digits. Use existing canonical Personal Sync JSON rules; do
not hash the projected UI values. The example digest uses this settings body:

```json
{
  "format": 9,
  "settings": {
    "auto_mode": {
      "11111111-1111-4111-8111-111111111111": {"counter": 1, "value": "connection"}
    },
    "content_mode": {
      "11111111-1111-4111-8111-111111111111": {"counter": 1, "value": "phone_import"}
    }
  }
}
```

The only inner kinds are Request, Batch, attachment Request/Chunk/Result and
Report. Requests and Reports use `trigger=auto_connection`. Request, Batch and
Report use format 3 or 14 negotiated for the selected modules; attachments use
format 2. `send_item`, Custom, time records and deletion messages do not belong
to this extension. Existing separately authorized deletion review continues
through its own controls; a content run is never authority to delete.
Use existing body validation, per-kind bounds and the scoped envelope's
256 KiB canonical size ceiling. Do not accept this trigger in the legacy
unwrapped Request or Report.

## Direction and selected content

- With `two_way`, both ends can send the selected Notes and task modules,
  including desktop-only entries. Preserve the existing attachment rules and
  provenance. There is no admission of content into the `phone_scope` ledger.
- With `phone_import`, Notes and notebooks, including their original
  attachment descriptors and bytes, go only from Notes to Organizer. Existing
  task sync remains bilateral when selected and granted. `phone_import` in
  `time_mode` belongs to the independent time controller.
- Use the lower authenticated device UUID to elect the initiator, independent
  of the data direction. An Organizer initiator can send the Request and its
  permitted task records, or a canonical empty initial Batch if there are
  none; it cannot send notes, notebooks, or attachment chunks in that leg.
  A Notes initiator can send its selected notes; an
  Organizer reply can contain only the permitted task records, or be empty.
  Attachment requests and results go in the direction required by the actual
  original transfer. Transport metadata is not an application record.
- An empty leg still uses one final sequence-zero Batch, with the canonical
  empty records hash. It does not replace any local content, clear a
  collection or transfer an undeclared module.

## Native authority and completion

Reuse the existing `connection_only` run guarantees. Pin the original reader,
transport, authenticated peer/key, sent and received control revisions, selected
modules and formats, bilateral grants, exact content setting registers and restore
fence. Validate direction and selected content before durable staging,
admission and application. Do not infer capability or authority from a
display name, a pending queue row, an envelope hash or a later connection.

Reserve the reader's one start only after durable staging/admission. An exact
repeat can recover its ACK only while the existing authority is current. The
first frame must be accepted before batches and originals can follow. The
initial Request, Batches and originals share at most one hour; continue only
within the shortest valid lifetime in the group. Preserve the existing
bounded original windows, verify full bytes before application, require the
original Result ACK before the Report and finish only after the Report ACK.

A changed direction, setting revision, grant, reader, saved-book owner or
restore state holds the old work. The extension must not enqueue a replacement
on `any`, `wifi_only`, on a different reader, or as `auto_wifi`. Legacy explicit
manual and Wi-Fi runs keep their own existing contracts.

## Implementation acceptance

Prove both authenticated UUID orders for each mode on Linux–Notes and
Windows–Notes. Include selected-module and exact capability advertisements,
byte-identical original attachments, denied reverse Notes content in import,
bilateral selected tasks, a legitimate empty import leg, unchanged membership,
and final Report ACK. Negative cases must show no durable unauthorized run or
book write for missing grants, wrong mode or settings hash, unmapped formats,
wrong role/leg, old reader, restore during application and repeated starts.
Include a time/Custom-only revision with unchanged content registers.
A peer that negotiates only the existing scoped feature must keep full
collection and import waiting while its unchanged legacy Wi-Fi path remains
available when explicitly selected.
