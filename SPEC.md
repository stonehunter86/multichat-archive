# The Munitas Schema

**Version 1 · Specification revision 1.1 · 2026-08-03**

A provider-neutral format for archiving conversations with AI assistants.

---

## 1. Status of this document

This is revision 1.1 of the specification; see Appendix B for the revision history.
It describes **schema version 1** (the minimal provider-neutral core), which is implemented
and in production use by [MultiChat Archive](https://github.com/stonehunter86/multichat-archive).
MultiChat Archive 1.4+ extends this core to **schema version 2** (multi-account catalog,
Grok/Gemini support, and content-addressed external attachments under `library/attachments/`);
see [ARCHIVE-V2.md](ARCHIVE-V2.md) for the schema 2 extension details.

The schema is stable. Revisions to this document may clarify wording, add
examples, or register new values, but will not change the meaning of existing
fields. Any change that would break a conforming reader will increment
`schema_version` rather than amend this revision.

The specification is published independently of the program that implements it.
Where the two disagree, that is a defect in one of them, and the discrepancy
should be reported.

This document is licensed CC BY 4.0 and may be freely redistributed and
translated with attribution; the implementation it describes is licensed
separately. See §16.

---

## 2. Scope

Munitas defines a single JSON document that holds a collection of conversations
originating from more than one AI assistant provider.

**In scope:**

- the structure of that document,
- the meaning of each field,
- how records from different providers are made comparable,
- how duplicate records are identified and resolved,
- what a conforming implementation must do when it encounters data it does not
  understand.

**Out of scope:**

- the export formats published by individual providers, and how they are
  translated into Munitas — this is provider-specific and changes without notice;
- any rendering of the archive (Markdown, HTML, or otherwise);
- storage, indexing, search, or synchronisation strategies;
- attachment file contents (see §8).

Munitas describes an **archival record**, not a live conversation format. It is
designed for data that has already been exported and will not change again.

---

## 3. Conformance

The key words MUST, MUST NOT, REQUIRED, SHALL, SHOULD, SHOULD NOT, MAY, and
OPTIONAL are to be interpreted as described in RFC 2119.

Two roles are defined:

- A **writer** produces a Munitas document.
- A **reader** consumes one.

Readers MUST tolerate unknown members in any object, and MUST NOT fail on
their presence. Writers MUST NOT rely on readers preserving unknown members.

---

## 4. Document

A Munitas document is a single JSON value: an object with exactly two REQUIRED
members.

```json
{
  "schema_version": 1,
  "conversations": []
}
```

| Member | Type | Required | Description |
|---|---|---|---|
| `schema_version` | integer | yes | The version of this schema. MUST be `1` for documents conforming to this revision. |
| `conversations` | array of Conversation | yes | The archive contents. MAY be empty. |

The document MUST be encoded as UTF-8. Whitespace, indentation, and whether
non-ASCII characters are escaped are not normative; a reader MUST accept any
well-formed JSON encoding of the structure above.

### 4.1 Legacy documents

A document whose top-level value is a **bare JSON array** is a version 0
document. Version 0 predates provider neutrality; every record in it originated
from a single provider.

Readers MAY accept version 0 documents. A reader that does so MUST treat the
array as the `conversations` member, and MUST supply `"source": "claude"` for
any conversation that lacks a `source` member. Readers MUST NOT infer any other
default. Writers MUST NOT produce version 0 documents.

---

## 5. Conversation

| Member | Type | Required | Description |
|---|---|---|---|
| `source` | string | yes | Provider identifier. See §5.1. |
| `uuid` | string | yes | Provider-assigned identifier, unique within that provider. |
| `name` | string | yes | Human-readable title. See §5.2. |
| `summary` | string | yes | Short description. MUST be present; MAY be the empty string. |
| `created_at` | string | yes | Timestamp. See §11. |
| `updated_at` | string | yes | Timestamp. See §11. Used for conflict resolution (§9.2). |
| `messages` | array of Message | yes | The conversation body, in chronological order. MAY be empty. |

`messages` is ordered. Element order is significant and MUST be preserved.

### 5.1 The `source` registry

`source` is a lowercase ASCII identifier naming the provider a record came from.
It is not a display name, and it is not a product name; it is a stable key.

The following values are defined by this revision:

| Value | Provider |
|---|---|
| `claude` | Claude (Anthropic) |
| `deepseek` | DeepSeek |
| `gpt` | ChatGPT (OpenAI) |

Readers MUST accept `source` values not listed here and MUST NOT discard the
records that carry them. Implementations adding a provider SHOULD choose a short,
unambiguous identifier and SHOULD avoid reusing a value with different meaning.

### 5.2 Titles

`name` carries the title as the provider recorded it. It is arbitrary text: it
MAY contain newlines, colons, leading `#`, or characters that are not valid in a
filename. Readers that use `name` to construct filenames MUST sanitise it, and
MUST NOT assume it is unique.

Where a provider records no title, writers SHOULD supply a placeholder rather
than omit the member. The reference implementation uses the string `无标题`
("untitled"); this specific value is **not** normative and readers MUST NOT
treat it as a sentinel.

### 5.3 Summaries

Only some providers record a summary. Where none exists, `summary` MUST be
present and MUST be the empty string. Readers MUST NOT distinguish between
"no summary" and "empty summary".

---

## 6. Message

| Member | Type | Required | Description |
|---|---|---|---|
| `sender` | string | yes | See §6.1. |
| `created_at` | string | yes | Timestamp. See §11. MAY be the empty string. |
| `blocks` | array of Block | yes | Message content. See §7. MAY be empty. |
| `atts` | array of string | no | Attachment filenames. See §8. |

`blocks` is ordered. Element order is significant and MUST be preserved.

`atts` MUST be omitted entirely when the message has no attachments. Readers
MUST treat an absent `atts` and an empty `atts` as equivalent.

### 6.1 The `sender` registry

| Value | Meaning |
|---|---|
| `human` | The person using the assistant. |
| `assistant` | The assistant. |
| `unknown` | The provider's export did not record a sender. |

Readers MUST accept other values and SHOULD render them verbatim rather than
guessing. A message with an unrecognised sender MUST NOT be discarded.

---

## 7. Blocks

A block is an object with a REQUIRED member `t` naming its type. All other
members are determined by `t`.

Splitting message content into typed blocks — rather than into a single text
field — exists so that reasoning traces, tool invocations, and generated files
remain distinguishable after archiving, and can be shown, hidden, or exported
independently.

Five block types are defined by this revision.

### 7.1 `text`

Ordinary message content.

| Member | Type | Required |
|---|---|---|
| `t` | `"text"` | yes |
| `text` | string | yes |

The value is the content as the provider recorded it, commonly Markdown. It is
not sanitised, and readers that render it as HTML MUST sanitise it themselves.

Writers SHOULD NOT emit a `text` block whose `text` is empty.

### 7.2 `thinking`

Reasoning or intermediate output that the provider presented separately from the
answer.

| Member | Type | Required |
|---|---|---|
| `t` | `"thinking"` | yes |
| `text` | string | yes |

`thinking` blocks are part of the archival record and MUST be preserved by
writers. Readers MAY hide them by default; readers MUST NOT discard them.

### 7.3 `tool`

A record that the assistant invoked a tool. Only the fact and the name are
retained.

| Member | Type | Required |
|---|---|---|
| `t` | `"tool"` | yes |
| `name` | string | yes |

`name` is a normalised label, not necessarily a value that appeared in the
provider's export. Tool *results* are intermediate artifacts and are outside the
scope of the archival record: writers SHOULD discard them.

### 7.4 `created_file`

A file produced by the assistant during the conversation, whose contents were
present in the export.

| Member | Type | Required | Description |
|---|---|---|---|
| `t` | `"created_file"` | yes | |
| `path` | string | yes | Path or filename as the assistant named it. MAY be empty. |
| `description` | string | yes | Assistant-supplied description. MAY be empty. |
| `file_text` | string | yes | The file contents. MAY be empty. |
| `saved` | string | no | See §7.6. |

`file_text` holds the payload; this is the one block type that carries content
rather than a reference to it.

### 7.5 `artifact`

A structured artifact produced by the assistant.

| Member | Type | Required | Description |
|---|---|---|---|
| `t` | `"artifact"` | yes | |
| `name` | string | yes | The artifact tool's name. |
| `input` | object | yes | The artifact payload, as recorded. |
| `saved` | string | no | See §7.6. |

`input` is provider-shaped and this specification does not constrain it. Readers
MUST treat it as opaque.

### 7.6 The derived member `saved`

`created_file` and `artifact` blocks MAY carry a `saved` member: a filename
assigned when the block's payload was written to disk during an export.

`saved` is **derived, not archival**. It is a function of the document's contents
and of nothing else. Readers MUST NOT rely on it being present, MUST NOT treat
it as a stable identifier, and SHOULD recompute filenames rather than trust it.
Writers MAY omit it. A document without any `saved` member is fully conforming.

### 7.7 Extensibility

Readers MUST accept blocks whose `t` is not listed above. Such a block MUST be
preserved on any round-trip and SHOULD be surfaced to the user in some visible
form, however generic. It MUST NOT be silently dropped.

---

## 8. Attachments

`atts` is an array of **filenames only**. It records that files were attached and
what they were called. Munitas does not carry attachment payloads, and does not
reference their location.

This is deliberate. Provider exports vary widely in whether attachment contents
are included at all; a schema that promised payloads would be unimplementable
against half of them. Recording the filename preserves the fact of the
attachment without making a promise that cannot be kept.

Filenames MUST be recorded as the provider reported them. They are not paths, are
not guaranteed unique, and MUST NOT be used to locate a file without additional
context.

Note the asymmetry with §7.4: `created_file` carries content because the provider
supplied it inline; `atts` carries only names because the provider did not.

---

## 9. Identity and deduplication

### 9.1 The composite key

A conversation's identity is the pair:

```
(source, uuid)
```

Both members are REQUIRED for identity. `uuid` alone MUST NOT be used.

Providers assign identifiers independently and their namespaces are unrelated;
two providers may issue the same string. Scoping identity by `source` makes
collisions between providers structurally impossible rather than merely
unlikely.

### 9.2 Merging

When two records share a composite key, they describe the same conversation
exported at different times. A merging implementation MUST retain exactly one,
and MUST select the record with the greater `updated_at` (see §11 on comparison).
Where the two are equal, the incumbent record MUST be retained.

Merging is therefore idempotent: importing the same export twice changes
nothing, and importing a newer export of the same conversation replaces only what
is newer. An implementation MUST NOT merge at message level, and MUST NOT
attempt to reconcile divergent message lists — the newer record wins whole.

### 9.3 What identity is not

Conversations are not deduplicated by title, by content, or by similarity. Two
conversations with identical text and different keys are two conversations.

---

## 10. Ordering

`conversations` SHOULD be sorted by `created_at` in descending order — newest
first. This is the reference implementation's canonical form, and it makes
documents from the same inputs byte-comparable.

Readers MUST NOT depend on this order and MUST sort for themselves if order
matters to them. Order within `messages` and within `blocks`, by contrast, is
significant and MUST be preserved (§5, §6).

---

## 11. Time

All timestamps are strings in UTC, in the form:

```
YYYY-MM-DDTHH:MM:SS.ffffffZ
```

with six fractional digits and a literal trailing `Z`. Example:

```
2026-07-04T17:01:11.948550Z
```

**UTC is required, not preferred.** Timestamps in this schema are not local
times, and MUST NOT carry a numeric offset. A conforming writer converts to UTC
at the point of import and never stores anything else.

Consequences that follow, and are intended:

- Two timestamps can be compared by **string comparison**. No parsing is required
  to sort a document or to resolve a merge conflict (§9.2). This is why the
  format is fixed rather than merely "ISO 8601": ISO 8601 permits variations that
  break lexical ordering.
- Display is a reader's concern. A reader SHOULD present timestamps in the
  viewer's local time zone. What is stored does not change with who is reading.

A timestamp MAY be the empty string, meaning the provider recorded no time.
Readers MUST tolerate this. Writers MUST NOT substitute the current time for a
missing one — a fabricated timestamp is worse than an absent one.

Where a value cannot be parsed, a writer SHOULD preserve it verbatim rather than
discard it, and readers MUST tolerate a `created_at` that does not match the form
above.

---

## 12. Unknown data

> A writer that encounters input it does not understand MUST NOT write a partial
> document.

This is the schema's central integrity rule and it is stricter than it may first
appear. On encountering an unrecognised construct in provider input, a writer:

1. MUST NOT guess its meaning,
2. MUST NOT silently omit it,
3. MUST count the occurrences and report them to the operator,
4. MUST abort the entire operation, writing **no** file — not the document, not
   a partial document, not a log of what would have been written.

The reasoning is asymmetric cost. An archive that fails loudly can be retried
once the gap is understood. An archive that succeeded quietly while dropping
data is indistinguishable from a correct one, and the loss is discovered — if
ever — long after the source export is gone.

This rule binds writers. **Readers are governed by the opposite instinct**
(§3, §7.7): tolerate anything, discard nothing. A reader that refuses to open a
document it does not fully understand is a reader that abandons the archive at
the moment it is most needed.

---

## 13. Versioning

`schema_version` is an integer that increments only when a change would break a
conforming reader of the previous version.

Additive changes — new block types, new `source` values, new optional members —
do **not** increment it. §3 and §7.7 exist so that such changes are absorbable
without a version bump.

A reader encountering a `schema_version` greater than it supports SHOULD report
the mismatch and SHOULD NOT attempt to read the document. A reader encountering a
lower version MAY read it directly, subject to §4.1.

---

## 14. Non-goals

Stated explicitly, because each was considered and declined:

- **Munitas is not an interchange format for live conversations.** It describes
  what has already happened.
- **Munitas does not model conversation trees.** Provider exports frequently
  contain branches from edited or regenerated messages. `messages` is the single
  linear chain that was current at export time. Preserving every branch is a
  legitimate goal for a different format; it is not this one.
- **Munitas carries no user-supplied annotation.** No notes, no tags, no
  ratings, no folders. Every field originates from the provider's export. This
  keeps a Munitas document a faithful record of what a provider held, and keeps
  the format free of any one application's opinions about organisation.
- **Munitas does not model projects, folders, or workspaces.** Provider exports
  do not reliably record which conversation belonged to which grouping, so the
  relationship cannot be recovered from an export alone.

---

## 15. Reference implementation

[MultiChat Archive](https://github.com/stonehunter86/multichat-archive)
implements this specification. Its normalisation layer, merge layer, and export
layer correspond to §5–§8, §9, and §10 respectively.

The implementation is licensed GPL-3.0-or-later. **This specification is not**
(see §16). Implementing Munitas does not require using, copying, or being
compatible with that implementation, and carries no licensing obligation of any
kind. In particular, reading this document does not place any obligation on the
code you write after reading it.

---

## 16. License

This specification is licensed under the
[Creative Commons Attribution 4.0 International License](https://creativecommons.org/licenses/by/4.0/)
(CC BY 4.0).

You may copy, redistribute, translate, quote, and adapt this document, for any
purpose including commercial use, provided you give appropriate credit.

Three distinct things are licensed three different ways. They do not overlap:

| | Covers | License |
|---|---|---|
| The reference implementation | The program's source code | GPL-3.0-or-later |
| **This specification** | **The text of this document** | **CC BY 4.0** |
| The name *Munitas* | The identifier itself | Not licensed — see §17 |

CC BY 4.0 does not grant trademark rights, so nothing in §17 is weakened by it.

---

## 17. The name

*Munitas*, from the Latin *munire*: to fortify, to safeguard, to protect. The
schema is a fortification around conversations that would otherwise be lost.

The name **Munitas** is not licensed under the GPL, is not licensed under
CC BY 4.0, and is not granted by any license covering an implementation or this
document. Copying this text under CC BY 4.0 does not carry the name with it.

You are free to implement this schema independently, in any language, for any
purpose, commercial or otherwise. This document exists to make that possible.

The name is reserved so that it continues to identify **this specification**. An
implementation may state that it reads or writes the Munitas schema, and may cite
this document. It should not apply the name to a modified or incompatible format,
because a compatibility claim is only worth anything if the thing it points to is
fixed.

This follows the convention used by Pandoc and CommonMark.

---

## 18. Citation

```
Han, H. (2026). The Munitas Schema (Version 1). Zenodo.
https://doi.org/10.5281/zenodo.21755722
```

This specification is archived on Zenodo. Cite it via the concept DOI
[10.5281/zenodo.21755721](https://doi.org/10.5281/zenodo.21755721), which always
resolves to the latest revision; this revision is also archived as
[10.5281/zenodo.21755722](https://doi.org/10.5281/zenodo.21755722).

---

## Appendix A — A minimal document

Informative. The structure of §4–§7 in full, with one conversation.

```json
{
  "schema_version": 1,
  "conversations": [
    {
      "source": "claude",
      "uuid": "0f3a91c2-7b4e-4d18-9a52-1c8e6f0b3d47",
      "name": "Notes on the Munitas schema",
      "summary": "A short discussion of archival formats.",
      "created_at": "2026-01-01T09:14:22.104880Z",
      "updated_at": "2026-01-03T18:02:57.660120Z",
      "messages": [
        {
          "sender": "human",
          "created_at": "2026-01-01T09:14:22.104880Z",
          "blocks": [
            { "t": "text", "text": "What belongs in an archival record?" }
          ],
          "atts": ["outline.pdf"]
        },
        {
          "sender": "assistant",
          "created_at": "2026-01-01T09:14:31.882014Z",
          "blocks": [
            { "t": "thinking", "text": "Separate what is recorded from what is rendered." },
            { "t": "text", "text": "Only what the provider actually recorded." },
            { "t": "tool", "name": "web_search" },
            {
              "t": "created_file",
              "path": "outline.md",
              "description": "Draft outline",
              "file_text": "# Outline\n"
            }
          ]
        }
      ]
    }
  ]
}
```

## Appendix B — Revision history

Informative.

| Revision | Date | Schema version | Notes |
|---|---|---|---|
| 1.0 | 2026-08-01 | 1 | First published revision. |
| 1.1 | 2026-08-03 | 1 | Added the specification DOI to §18, completed the citation format, and clarified the revision statement in §1. No normative changes. |
