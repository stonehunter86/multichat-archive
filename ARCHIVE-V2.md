# Local archive v2 (development extension, 2026-10-17)

This documents the unreleased local application format. The published Munitas v1
specification in SPEC.md remains unchanged. Conversation-only archives without a
catalog continue to use schema_version 1; enabling accounts or supplemental material
uses schema_version 2. v0 arrays and v1 documents remain readable without writing.

```json
{
  "schema_version": 2,
  "conversations": [],
  "catalog": {"accounts": [], "projects": [], "memories": [], "links": {}}
}
```

Accounts contain a generated `id`, provider `source`, and editable `label`. They
are local organizational records, not credentials or provider identities. Missing
or empty conversation `account_id` means unmarked legacy data; it is never guessed.
New conversation identities include source, account_id and full provider UUID.
Legacy conversation IDs retain the previous source/UUID encoding.

Projects retain source/account_id/uuid, name, description, prompt_template,
created_at, updated_at and docs. Documents retain uuid, filename, content and
created_at. Text content is not a restored binary original. Creator and account
metadata from provider exports are excluded.

Memories retain source/account_id/uuid, path, content, updated_at, scope and
project_uuid. A recognized `/projects/<id>/...md` path determines project scope.
An explicit `scope: global` can identify global memory; unfamiliar paths without
an explicit scope are rejected, not guessed. The supplied real backup has only
project memory. Reflections, user profiles and login histories are not imported.
Unmatched project references are retained and reported. Missing incoming projects,
documents or memories do not delete stored records. At equal update times changed
supplemental text can update; older incoming records cannot replace newer ones.

`links` maps encoded conversation IDs to encoded project IDs, or null for an
explicit removal. Local overrides take precedence over a provider's explicit
`project_uuid`, including after reimport. Batch operations validate every row and
reject cross-account/source links before a single atomic archive commit.

The list-compatible Python `Archive` retains its catalog across core merges and
CLI saves. Writers refuse to discard an existing catalog, unknown versions, invalid
registries and duplicate identities. A changed save backs up exact prior bytes to
`library/backups/data-<sha256>.json`, then flushes and atomically replaces data.json.
The API cache changes only after a successful commit. Unchanged saves create no new
backup. Attachments may leave unreferenced files if a later archive commit fails;
the old archive remains valid. Backups and old attachments are not automatically
deleted.

To roll back: close the application, preserve the current vault, replace data.json
with the complete pre-upgrade backup, then start the old application. Do not let an
old executable write a v2 archive: old versions may ignore the catalog and lose it.

Export scopes: all includes all records; source includes all records for that
provider; account includes that account's conversations and material. Year/month
and selected conversations include only their associated projects/documents/project
memories, excluding unrelated material and global memory. Selected projects include
their conversations and project memory; selected memories include just that material.
Project indexes link only to conversations actually exported, without duplicate copies.
v2 layout is provider/account/对话/month, provider/account/项目 and provider/account/记忆.
Absent global memory does not generate an empty content file. Names are readable,
collision suffixes are allocated deterministically, and every batch is independent.

The sidebar has no separate all-accounts/add-account panel, project tree or memory
category tree. Numbered Claude account tabs and a plus share the original provider
heading. Empty libraries show Claude and the plus only. The central new-account
page asks only for a name (next number by default) and a backup. New-account metadata
and its imported records are committed together; cancel/error leaves no account.
Pending download batches carry a draft until explicit import. Existing tab IDs
remain stable; duplicate generic older labels receive presentation-only numbers.
The base Claude entry shows all Claude accounts plus unmarked legacy records. Numeric tabs filter one account, and opening a conversation does not narrow the all-account scope. Labels are displayed as plain digits; old IDs/labels are not rewritten. No guessed migration is performed.

Memory access lives in the settings modal with left feature navigation and right
content, with platform/account selection and the existing local read-only reader.
The main sidebar has no memory button. Source badges remain confined to conversation details.
Conversation dates, sorting, folding and title styles retain their existing form.

Catalog browsing is read-only Markdown. Raw HTML is escaped; embedded image URLs are
rendered as text instead of fetched. Links open only on explicit user action under
the existing external-link policy. Search results identify account, project and type
and use the conversation highlight/navigation component in the memory dialog.

## Grok development status (2026-10-18)

T3 supports offline ZIP/unpacked exports, existing reader/search, and explicit asset recovery.
Messages retain UUID/parent UUID, original text, selected reference metadata and attachment IDs.
Binary originals use `file` blocks with `name`, `asset_id`, `saved`, `sha256`, and `bytes` metadata.
(Historical 1.5–1.6.3 drafts embedded `data_b64` inline; as of 1.7.0+, binary originals from Grok, Claude, and Gemini are externalized under `library/attachments/` by content hash with zero inline `data_b64` in `data.json`, while legacy `data_b64` archives remain readable and migrate automatically on next save.)
Local read/open uses the existing safe attachment resolver.
Missing file blocks have no binary payload or clickable saved file.

Unassociated package assets are materialized separately under `library/attachments/unlinked/`.
They are not assigned to any conversation or exported under an invented owner. Preserve the full vault
and original ZIP when moving/backing up; these files have no conversation reference in data.json.
Profile pictures are excluded. Type extensions come from file signatures, not guessed original names.
Export writes binary originals unchanged alongside adjacent Markdown attachment notes; missing originals
receive explicit notes. Search references are explicit HTTP(S) links; previews/images never auto-fetch.

Equal-revision records imported by an earlier Grok parser can be enriched only when message IDs,
roles, times, text blocks and selected metadata match; recovered files cannot be removed by a later
incomplete export. Reimport once in the third-step test build to enrich an existing Grok library.
A detected Grok batch does not inherit an active Claude reimport tab. Source/session metadata stays out.
Full native user operation and Obsidian application inspection remain separate acceptance steps.

User-confirmed local links: a file block may carry `source_url` and `user_confirmed`. The original text remains unchanged in data.json; the reader retargets only that confirmed URL to the local attachment, and export rewrites its Markdown target to the binary original. Reimport carries the confirmation only when the same message ID and exact original link remain. No filename/semantic matching is performed. Individual confirmations live in the user vault and never in public code or empty-library ZIPs.

### Offline image reading (T7-18 / N-47, source only, 2026-10-19)

The shared conversation/thinking/Markdown-attachment renderer now turns Markdown
images into localized placeholders without attaching an image resource. Explicit
HTTP/HTTPS targets remain links opened only after a user click through the existing
external-link bridge; other unconfirmed Markdown image targets remain text. Confirmed
source URLs are still redirected to their archived local attachment, including a
Markdown image rendered as a placeholder link. The validated image-attachment reader
continues to display local pixels. Raw HTML escaping, archive content and Markdown
export contents are unchanged. This does not infer new local image relationships or
add the deferred generic image-confirmation UI. The existing t9-feedback2 EXE does
not include this source fix; a rebuilt test package belongs to the final delivery step.

### Search refresh after import (T7-17 / N-46, source only, 2026-10-20)

After a committed import, refreshing the archive invalidates older ordinary-search
replies and re-runs the current nonempty keyword against the refreshed data before
finishing the UI update. A later query supersedes both the result and the error of
an earlier one. The original input text, existing import-target selection behavior,
and reading route/position are preserved; project-search state remains independent.
A failed search refresh keeps the import successful and adds a localized retry
warning to its completion summary. Cancelled/failed imports do not perform this
refresh, and empty queries do not call the search API. No backend archive semantics
or file format changes are made. The existing t9-feedback2 EXE has not been rebuilt.

### Archive empty states (T7-10 / N-37, first part, source only, 2026-10-20)

Tree/home empty states consult the existing conversation list and loaded catalog
projects/memories; documents belong to projects. Empty accounts and sidebar groups
alone retain the first-import guide. Materials without conversations show a
no-conversations message; a filtered view with no conversations uses the current-view
message, while unmatched searches retain their own message. Unknown catalog contents
show loading rather than an empty-library claim, and read failures keep the error.
Import refresh, account selection and language changes reuse this same state without
writing statistics or changing archive formats. Ordinary export completion counts
are implemented below in step four; the t9-feedback2 EXE is unchanged.

### Ordinary export completion (T7-10 / N-37, second part, source only, 2026-10-20)

The ordinary completion summary displays the successful batch's conversations,
projects, documents, memories, attachment notes and original files, using the
existing API result rather than library totals or Markdown-file counts. Missing or
invalid counters display zero. Paths, current-folder opening and independent
operation-log/export-index warnings are preserved. The selected-conversation export
keeps its original conversation/attachment summary and excludes catalog materials.
Scope selection, preview validation, publication layout and backend counters are
unchanged. Combined validation and a rebuilt EXE remain step five.

### T7 fixes distribution (LOG-172, 2026-10-20)

The four fixes above are now included in `MultiChatArchive-Test-20261020-t7-fixes`.
Earlier source-only statements describe their individual development stages.
All 215 Python checks and seventeen frontend entries pass. Four added distribution
checks cover the new self-check vault boundary and the new-date preservation/refusal
paths. The rebuilt EXE passes T7 write/read, T9 write/read, T8 write/read and empty
startup under the normal Windows account. T7 uses synthetic materials and two actual
local imports, checks the retained keyword/results, image placeholders, material-only
completion and restart; T9/T8 retain their restricted real folder-open checks.

Build/preservation tools accept `t7-fixes` dated 20261020 and copy from the current
t9-feedback2 edition only after clean-ZIP verification. User acceptance, real download
workflows, Obsidian and final CC review remain separate.

## Settings overlay (T4)

Settings now uses a modal with General, Appearance and Memories sections, leaving the underlying route and reading position intact. Theme/font/language keys remain unchanged. Saves are queued in the frontend and atomically replaced under a separate backend lock. Memories mount the existing read-only Markdown/search component inside the settings content, including explicit unmarked legacy groups. No nested memory dialog or sidebar memory button is added. Old settings hashes remain compatible.


## 项目搜索导出（T5已完工，用户验收通过）

`Api.export_project_md(ids)`只导出用户勾选的复合对话ID。选目录后校验全部ID；任一失效则整批报错。`obsidian_export`新增可选`flat=True`，仅此入口使用，普通导出默认层级不变。新日期批次中各对话MD和附件说明同层、原件在`_files/`，文件头保留平台/账号ID及账号标签，路径冲突跨平台统一避让；不额外导出catalog项目或记忆。复用完整目录发布、失败清理、权限继承和不覆盖旧批次的机制，原库不改。项目搜索/阅读状态仅本次运行内存保留。

T5-03检查打包及原生project_search启动自检见LOG-082；实际选目录导出核对与界面细化见LOG-084，用户于LOG-085确认第五项完工，功能及界面验收通过，最终测试版为project-search-ui。此验收不代替其他任务的真实下载、复杂样本、Obsidian应用内检查或最终CC验证，也不表示已正式发布。

## Maintenance status (T7, 2026-10-18)

T7-01 updates the GUI API cache immediately after a successful archive commit. A subsequent merge-log write failure returns successful import statistics plus `changelog_warning`; the UI states that the archive was saved and no reimport is needed. An archive commit failure still reports an error and retains the previous cache. Source-level and browser checks passed (LOG-095); the maintenance test executable included this fix (LOG-101), and the newer sidebar-import test executable retains it (LOG-108). The previous project-search-ui executable remains available and does not include the fix.

T7-02 corrects a search test sampling race: an asynchronous search reply can replace a previously resolved highlight node. The test now reads current nodes and computed styles in one browser task, with detached-node and bad-style controls (LOG-097). Production search code and CSS were not changed; historical individual failures cannot all be reconstructed from the old evidence.

T6 sidebar management and unified import are implemented and packaged as the sidebar-import test edition (LOG-108), awaiting user trial. T7 documentation maintenance records current implementation and evidence; it does not complete native acceptance or authorize a release.

T7 delivery verification (LOG-101): 153 Python tests and all nine frontend scripts passed. The maintenance test package passed native isolated-empty-vault startup checks; its clean ZIP was verified before copying the existing local vault and settings byte-for-byte. This is a local test delivery awaiting user trial, not a formal release or full native/Obsidian/CC acceptance.

## Sidebar presentation (T6-01, packaged in sidebar-import)

`library/sidebar.json` stores local ordered groups (`source`, `label`, `hidden`) and account display overrides keyed by stable internal account IDs (`label`, `hidden`). It is separate from the archive catalog: management never changes data.json, account identities, memberships, memories or attachments. Preserve the complete library, including this display file, when migrating. Reads are non-writing; changes use the archive API lock and atomic replacement. Invalid display settings report errors and are not silently overwritten.

All existing providers show account tabs and a plus. Right-click blank sidebar space to add a supported provider, or a provider/account label to rename or remove its display after confirmation. Removed accounts and their conversation rows stay out of the sidebar but remain available to project search and export. Re-creating the same provider restores the original group and accounts, retaining IDs and custom display names; new groups append after existing ones. Existing hidden groups do not reappear on an ordinary refresh.

At the T6-01 stage only, non-Claude plus entries pointed to home import. T6-02 now provides the uniform existing/new-account choice, same-name confirmation and batch target coordination described below. T6-01 originally passed 158 Python tests and ten frontend checks; the complete T6 edition now passed 167 Python tests, eleven frontend scripts and native isolated restart/restore checks (LOG-108). The old maintenance EXE remains unchanged; use sidebar-import for T6.

## Unified import targets (T6-02, packaged in sidebar-import)

All provider plus entries accept an existing account (including empty or hidden accounts) or a new name. Display-name/original-label matches require confirmation of an existing ID; ambiguous display names require selecting the actual account. Precise imports reject backups from another provider before any archive writes. Hidden targets stay hidden after import.

Home import scans a total folder and asks for an explicit account per backup. An explicit unmarked-legacy option preserves the old identity when chosen; it is never guessed. Repeated new names within one provider require confirmation before sharing one draft ID. The transaction validates all selections and actual source data before a single commit; drafts are not saved on cancellation or failure. Import previews are memory-only, not a second data store.

Pending downloads retain the target IDs/drafts. All selected independent backups must be complete before the transaction commits; moving a download target retains the original mapping. Alternative manifests in one folder still require an explicit batch choice, and unselected alternatives are excluded. Conflicting account names or changed backup providers at final import reject the transaction. New scanning distinguishes a total folder from its nested Grok export while preserving direct-backup priority.

LOG-106 ran 167 Python tests and eleven frontend checks, including a real API/Python-to-frontend synthetic import suite. LOG-108 packages these changes in sidebar-import, with isolated native restart/restore and byte-identical user-vault/settings preservation checks. The old maintenance EXE remains unchanged; full native business workflows and user trial remain separate acceptance steps.

T6-03 delivery (LOG-108): 217 static-file hashes, 22 source hashes and the clean ZIP passed validation before copying the old vault/settings. A private isolated copy exported six selected real conversations with 34 valid local links and unchanged PDF/PNG bytes; the source vault was unchanged. This local test package is awaiting user trial, not a formal release, full business-flow acceptance or final CC review.

## Import presentation and navigation (T8-01, source only)

Import target options now show readable account names with whole-archive conversation counts, empty-account and hidden-state hints. Internal IDs appear only when those details cannot distinguish equal labels; all requests still carry full IDs. Precise, batch and existing-name confirmation controls share this presentation.

The precise import page keeps provider, mode, account ID, new name and pending confirmation in a draft separate from translated DOM rendering. Confirmation binds an existing ID; picker cancellation and failed imports retain it. Leaving the page resets the draft. Translation never silently falls back to a different target. Busy imports keep the page controls and return button disabled after translation.

The return button restores the explicit entry route, reader scroll, ordinary/project query context and attachment parent state; a directly opened page returns home. Async readers restore their saved position after content and search controls render. Attachment-to-conversation scroll restoration likewise runs after rebuilding search controls.

LOG-116 passed 167 Python tests and eleven frontend suites, including real API synthetic imports across all four providers in both language directions and reader/attachment return checks. At that stage T8-02 through T8-05 were still pending; T8-02 is described below. These are source changes: the existing sidebar-import executable is unchanged and still contains the language-reset bug. No native or user acceptance is claimed for T8-01.

## Account tab order (T8-02, source only)

Account tabs can be dragged within a provider, with insertion markers and edge scrolling for a clipped tab strip. Provider labels and plus buttons do not move. Stable display labels are computed before applying the saved order, so dragging legacy numbered accounts does not renumber their identities. Import targets continue using the same full account IDs.

`library/sidebar.json` accepts an optional `account_order` object mapping providers to arrays of IDs. Old two-key settings load without writes. Unlisted new IDs append in catalog order. Reorders must contain exactly the current visible IDs for one visible provider; hidden slots retain their positions and reappear in those positions on restoration. Invalid, foreign, partial, duplicate or stale orders fail before writing. Successful writes use the existing API lock and atomic replacement, leaving data.json and archive backups untouched.

The UI publishes the new order only after persistence succeeds, keeps the old order on failure, rejects another drag while saving, and suppresses accidental post-drag clicks. LOG-118 passed 171 Python tests and eleven frontend suites, including native mouse drags for all four providers with actual Python settings storage and fresh-process reloads. At that stage T8-03 through T8-05 were pending; the existing sidebar-import executable is unchanged and contains neither T8 step. Native restart and packaging validation remain separate.

## Markdown export locations (T8-03, source only)

Successful GUI archive/project exports record their actual planned directories in `library/export-history.json`, separately from archive data and future Markdown operation logs. Optional exporter location metadata identifies only accounts/providers that actually produced output, including materials-only and unmarked archives. Structured exports resolve their real account/provider subdirectories; flat project exports share the batch directory and flag other accounts/providers in the same location.

Provider/account context menus can open a single recorded directory or show recent batches with shared and unavailable markers. Lookups do not write or infer historical/CLI locations. Display renames retain identity-based links. A moved/deleted directory is unavailable; no source, parent or guessed replacement is opened. The bridge accepts provider/account/record IDs rather than arbitrary paths, checks directory existence and batch containment, and only launches directories.

Index saves use the existing API lock and atomic writes. A failed index write leaves the completed Markdown export successful with `export_history_warning` and its real output path; ordinary and project UI reports tell the user no re-export is needed. Corrupt indexes are reported and retained. Migrations must preserve the index and the actual export folders, including any folders outside the vault.

LOG-120 passed 181 Python tests and twelve frontend suites, including actual synthetic exporter/API/index integration. Tests substitute the system folder launcher and do not claim native Explorer/EXE acceptance. T8-04/05 remain pending; T8-05 must update packaging module/source/preservation lists before building. The existing sidebar-import executable is unchanged and includes none of the three T8 source steps.


## Monthly operation records (T8-04, source only)

`operation_log.py` stores controlled result summaries in `ROOT/operations/YYYY-MM.md`, using local timestamps with seconds and UTC offset. No automatic retention cleanup or historical/CLI backfill is performed. Preserve this directory on migration separately from the archive, export-history index and actual Markdown folders. Legacy CHANGELOG remains independent.

Audited bridge calls record completed imports, ordinary/project exports, catalog/sidebar management and ordering, including failures and picker/initiated-target cancellations. Pending account/download selections are not success. Reads, viewing, unsubmitted forms and deferred downloads do not generate final events. Batch-target cancellation validates its token and clears the pending plan. Records whitelist fixed action/outcome/platform, opaque 32-hex account IDs, integer counters and known error codes; they never serialize names, bodies, paths, URLs, tokens or raw exceptions.

A process-local independent lock serializes atomic monthly replacements and reads. Existing unrecognized files and redirected directories/files are preserved and reported. Reading the month list does not create a directory or read other months' bodies. This is ancillary history, not a transactional or cross-process audit: a crash between a primary commit and its log may leave no matching event. Log errors add `operation_log_warning` to the original result, preserving success/failure/cancellation; UI success messages explicitly say completed actions need not be repeated.

Settings now includes Operation records: month selection, refresh, selectable plain Markdown and a fixed-directory open button. No editable log control or HTML execution is available. Month/scroll state survives tabs, language and close/reopen; stale asynchronous reads are discarded. Hidden dialog scroll values cannot overwrite the saved position (N-32).

LOG-122 passed 192 Python tests and thirteen frontend suites, including real API/monthly-file integration, warning-only log failures and a real batch-target cancellation. Explorer calls are substituted with a target recorder. The existing sidebar-import executable is unchanged and contains none of T8's four source steps; T8-05 remains pending for module/source/preservation manifests, native checks and packaging.


## T8 test distribution (LOG-124, 2026-10-18)

The five T8 steps are implemented, checked and packaged in `MultiChatArchive-Test-20261018-t8-experience`. Earlier source-only/pending statements above describe their respective development stages. User acceptance, CC review, full native import/download workflows and Obsidian application checks remain separate.

The spec explicitly includes `export_history` and `operation_log`. The build/preservation scripts support the new edition without overwriting old packages; the source manifest covers 24 files. An empty-vault ZIP passes 217 static-file hashes, per-entry whitelist/hashes and CRC before any private vault is copied. The local package preserves the entire current sidebar-import vault (16 files, 11 conversations: Claude 6/Grok 5, 39 memories) and settings byte-for-byte; 241 protected old-package/ZIP files remain unchanged. No historical 9/26 snapshot is used to delete or revert newer data. Existing sidebar configuration is copied. The old vault has no T8 index/monthly logs to migrate; three synthetic tests cover preserving these when present.

195 Python tests and thirteen frontend suites pass. Normal Windows account native write/read/empty-vault runs exit zero, checking order/identity/labels/hidden state, settings, real ordinary/project exports, export index and operation-record view after a new process. Two fixture folders are opened through real ShellExecute. Native directory pickers are replaced with fixed fixture paths, and data writes stay in a separate synthetic vault. A sandbox-only WebView2 initialization failure remains an environment limitation. A first-candidate self-check call to an IIFE-private function was corrected in the check harness; the final rebuilt candidate passes all three phases without production frontend changes.

An isolated copy of the current private vault also passes six-conversation project export, eight attachment notes, seventeen generated navigation links, two original binaries and one confirmed local PNG read. Text checks normalize Windows newlines; PDF/PNG bytes match exactly. No private data/settings/logs/native fixtures enter the clean ZIP. The local folder contains private data and must not be directly repackaged for distribution.

### T7-19 / N-48: committed import and display refresh (source only)

The frontend retains the actual committed import report and collects list, catalog and search refresh failures independently. A failed refresh has a bilingual warning plus a display-only retry using read APIs; retry does not import, write archive/settings/logs or change the selected account/query/reader. A dismissed, replaced or navigated-away notice cannot be revived by a late retry. Partial-refresh imports retain the current import page/target. The existing tests exercise actual API commits and compare the complete synthetic file tree around retries. This source change is not yet in the t7-fixes EXE; sidebar-error presentation and normal automatic-navigation completion are separate pending steps.

### T7-20 / N-49: sidebar configuration read errors (source only)

Sidebar reads retain an explicit failure reason until a valid newer read succeeds. The tree shows a localized unavailable state, a read-only reload action and escaped expandable diagnostics; it never substitutes an empty-scope message or discards/resets the original config. Management stays blocked and recovered config keeps its hidden-account flags. Import refresh also collects a sidebar warning. Its sidebar reload action reuses the active import report's display retry when applicable; standalone startup recovery only rereads sidebar configuration. Older replies cannot clear a newer failure or overwrite newer valid state. Current tests use a physically corrupted synthetic file plus bridge rejection and compare archive/config bytes; t7-fixes EXE is unchanged and N-50 remains pending.

### T7-21 / N-50: automatic import navigation and visible completion (source only)

Successful precise imports finish the automatic home route synchronously, using a history entry without a later hashchange, before displaying the actual committed summary and auxiliary warnings. Manual routes keep their existing dismissal behavior. Each import result callback captures its originating route and notice version: closing the notice or navigating during the scan/refresh prevents a late result from navigating or reopening it, including navigating away and back to the same route. Archive refresh still completes and releases the busy lock. No timer is used to order navigation and notification. Browser back/forward retains normal history entries and hides old notices.

Existing actual-API frontend suites check existing/new accounts on all four providers, actual visibility after home routing and rendered frames, bilingual 480px summaries and injected auxiliary warnings, pending-scan/refresh navigation/dismissal and unchanged synthetic files after commit. This completes the third source step (LOG-185, Codex, model/reasoning unconfirmed, 2026-10-20, conversation v6 / 01a15511-14fc-7982-b782-81750a693386); earlier pending statements above are historical. The t7-fixes EXE is unchanged; combined native checks and packaging remain step 4.
### T7 feedback distribution (LOG-187, 2026-10-20)

The new `t7-feedback` edition includes N-48/49/50 together. Packaging and preservation use fresh destinations; the entire current `20261020-t7-fixes` vault and settings are copied only after clean-ZIP verification. The real preservation suite adds the new edition's success, changed-ZIP refusal and existing-target refusal checks. Frozen self-checks cover real import commits with visible completion after automatic home routing, injected bridge list/catalog/sidebar read failures, protected sidebar errors and read-only retry without reimport, followed by a fresh process. Corrupt-file/rejected-read, late responses, bilingual narrow layouts and complete fixture hash comparisons remain in the actual-API frontend suites. Native bridge failures are explicitly simulated, not described as physical disk faults.

Executor Codex; model/reasoning unconfirmed; conversation v6 / 01a15511-14fc-7982-b782-81750a693386. Final counts, native outcomes, artifact checksums and preservation evidence are recorded in LOG-187 and the workspace delivery report. Earlier source-only statements describe their respective stages. User/Obsidian/real-download/CC acceptance remain separate.

## T10 external vault and program replacement (2026-10-20, v7)

Daily test startup no longer forces a per-program archive. The current Windows user's `LOCALAPPDATA/MultiChatArchive/vaults.json` stores versioned stable registration IDs, display names, canonical paths and an optional current ID. Settings live beside it. Existing valid shared configuration wins; only absence permits one-time adoption of this program's valid legacy config/adjacent existing test vault and legacy settings. Missing/corrupt registration or an unavailable current archive does not trigger silent replacement. Opening validates supported archive formats and reads without migrating or adding archive identity files. Creation exclusively creates a new folder with the existing data writer. This task adds no main archive format migration.

Advisory OS handle leases and registration transaction locks live outside archives. Only participating instances sharing the same user config location are covered; old EXEs/CLI, other Windows users and computers do not follow this protocol. All data bridge requests hold the full context lock, including operation logs. Switching validates and acquires the target before committing registration and releasing the previous lease. Busy work and pending import plans block context changes. A new context clears backend capabilities/caches and reloads the frontend document; stale success/error replies and cross-vault history cannot reuse old archive IDs.

Management offers only display rename, move, show in Explorer, and remove registration. Rename preserves the folder path. Removal preserves files, and current/last removal returns to selection without automatically picking another vault. Move uses exclusive target creation, verified whole-tree copying, allowed auxiliary mapping, then registration commit. Only `library/export-history.json` rows whose `path` is inside the old vault are mapped to the corresponding new path. External paths and all other content remain unchanged. Full empty-directory inventories and file hashes are verified. Symlinks/junctions and nested/existing targets are rejected.

The original source remains a complete recovery copy after success. External phase journals prevent it and incomplete targets from becoming a second active vault in participating instances. Precommit interruption continues the source; postcommit recovery validates the registered target and never silently falls back to the old source. Any postcommit journal error must retain committed-success semantics and recovery information; a failed integrity check blocks use. No automatic recursive deletion of recovery or partial folders occurs. Exported Markdown outside a vault and external original backups do not move with it.

Clean distribution contains no invalid precreated empty test vault and no private/machine config. A local-only legacy pointer may reference the verified previous test archive unchanged, added after clean ZIP verification; shared user registration still wins. Replacing the complete program folder resumes the same external archive and settings, without reimporting. Explicit frozen checks isolate configuration before app import and use independent copies. User trial, original-directory workflows, real downloads, Obsidian and final CC validation remain independent.

Maintained by Codex; model/reasoning unconfirmed; conversation v7 (multichat archive-v7), ID 01a15777-ebfb-7693-b974-dadbca1c03ff. Formal scope and execution evidence remain in the shared root plan/log.

T10 display feedback (2026-10-20, v7): the automatic legacy folder name 测试库 is displayed as `multichat vault`; the physical folder/path stays unchanged. Previous uncustomized matching registrations are corrected during activation. New explicit creation or later display rename records an optional `name_customized` flag so even an explicit rename back to 测试库 survives future startup. Other chosen names remain. The compact switcher contains only the name/current marker; path text/title belongs to the full manager. Manager buttons remain disabled while its current list read is pending, preventing a delayed render from discarding a just-opened action menu. Registration IDs and archive contents do not change.

T10 capitalization and full recheck (LOG-208, 2026-10-20): the user specifies `Multichat Vault` as the canonical default. Automatically derived previous lowercase names are corrected on activation while explicit custom names remain. Folder names/paths/IDs remain unchanged. The same compatibility applies to the previous automatic 测试库 label. Default creation input/API and startup/native assertions use the canonical capitalization. Other T10 behavior is unchanged; full current recheck evidence is in root LOG-208 and the task report. Codex; model/reasoning unconfirmed; conversation v7 (multichat archive-v7), ID 01a15777-ebfb-7693-b974-dadbca1c03ff.

## 1.7.x storage slimming & clean schema 2 (2026-11-27)

Starting with `1.7.0` (and finalized in `1.7.1`):

- `library/data.json` is written as compact schema 2 JSON with zero embedded `data_b64` binary payloads. Binary originals from Grok, Claude, and Gemini are externalized under `library/attachments/` by content hash (deduplicated across conversations), with `saved`, `sha256`, and `bytes` metadata retained in `file` blocks.
- Historical backups are written as gzip-compressed `.json.gz` snapshots under `library/backups/` (default retention for new vaults: 5 snapshots; pure account renames skip redundant full-archive snapshots). Legacy 1.6.3 schema 3 vaults and inline `data_b64` archives remain readable and migrate automatically to compact schema 2 on next save after writing a protected pre-upgrade `.json.gz` snapshot.
- Gemini Takeout prompt activities merge directly into clean schema 2 conversations without retaining a separate raw HTML activity ledger.
- Claude imports additionally support newer `Write(file_path, content)` document attachments and `SendUserFile` / `present_files` delivery labels, with idempotent re-import enrichment for previously imported archives.
