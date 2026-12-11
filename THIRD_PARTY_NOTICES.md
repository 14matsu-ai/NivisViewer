# Third-Party Notices

NivisViewer's current project license is **AGPL-3.0-or-later**.
See `PROJECT_LICENSE.md` and the full GNU text in `LICENSE`. Dependency license
choices and original copyright notices are retained, not relicensed en masse.
The 2026-09-10 installed-versus-pinned and existing-portable inventory review,
official source links, and remaining public-release blockers are recorded in
`docs/RELEASE_LICENSE_AUDIT.md`. This supplements the provenance below; it does
not certify a distributable release.

The installed PySide6/shiboken6 6.11.2 metadata declares open-source alternatives
`LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only` even though its wheel contains only
`LicenseRef-Qt-Commercial.txt`. That missing-file situation is not evidence that
a commercial license is required. Official version-matched GPL/LGPL texts are
retained in `licenses/Qt/6.11.2/` with source URLs and hashes. These texts alone
do not fulfill the source, module-specific, or third-party attribution duties.
In particular, the inspected portable folder also contains GPLv3-only Qt Virtual
Keyboard and Qt PDF's separate native dependency tree; it is not all LGPL Qt.

## JPEG XL decoder

The JPEG XL decoder dependency added for TODO 6 is `pillow-jxl-plugin 1.3.8`
(https://github.com/Isotr0py/pillow-jpegxl-plugin/tree/v1.3.8), by Isotr0py.
Its installed Windows CPython 3.11 wheel declares `GPL-3.0-or-later`.
The original wheel license is retained at `licenses/pillow-jxl-plugin/LICENSE`.
The existing `packaging 26.3` package is now also a runtime dependency of the
codec; its Apache-2.0 OR BSD-2-Clause license texts are in `licenses/packaging/`.
Exact wheel hash, bundled-DLL limitations and integration are recorded in
`licenses/pillow-jxl-plugin/LICENSE`. No dependency is relicensed by this notice.

## PSD / PSB decoder

PSD and PSB read-only viewing uses `psd-tools 1.19.0`
(https://github.com/psd-tools/psd-tools/tree/v1.19.0).
The package declares the MIT license. Its original license text is retained at
`licenses/psd-tools/LICENSE`.

NivisViewer uses the saved merged document preview for Viewer rendering and the
embedded PSD thumbnail for Browser thumbnails when it is large enough for the
requested Browser render size. Layer editing is not implemented. The optional
`psd-tools[composite]` dependency set is deliberately not included in this
phase, so a document saved without a readable merged preview is reported as
undecodable instead of being reconstructed with potentially different layer
effects.

## Creative project formats

KRA and OpenRaster support use only Python's standard ZIP reader and Pillow to
read the formats' saved preview/composite PNG members.

CLIP STUDIO `.clip` preview support is an independent, minimal Python reader of
the `CSFCHUNK` envelope and embedded SQLite `CanvasPreview`. The container
layout and validation boundary were checked against:

- upstream: <https://github.com/Aodaruma/clipfile-rs>
- inspected revision: `bd88467fa80e63ad48c6c713fbfb5a8a116d798a`
- upstream license: MIT
- inspected files: `src/container.rs`, `src/model.rs`

NivisViewer does not bundle or link the Rust crate in Phase 2. The Python code
reimplements only the validated root/chunk framing, the `CHNKSQLi` location,
and the `CanvasPreview` read-only query needed for preview display. The
upstream MIT text used for provenance is retained at
`licenses/clipfile-rs/LICENSE`.

Limited legacy XCF layer decoding uses `gimpformats 2025`, which declares
`LGPL-3.0-only`. Compositing and newer XCF files are rendered by a separately installed GIMP 3.x
through its non-interactive batch interface; GIMP is not downloaded or bundled
by NivisViewer. The installed Python distributions and their transitive
dependencies remain part of the normal license-collection audit.

CLIP STUDIO PAINT is a product of CELSYS, Inc. This implementation is
independent and unofficial and is not affiliated with or endorsed by CELSYS.


## ZipPlaFork-derived Viewer scheduling and raster-loading structure

This notice supersedes any earlier description that treated ZipPlaFork only as
design inspiration or stated that its Viewer processing structure was not
ported.

- Upstream repository: <https://github.com/himamon/ZipPlaFork>
- Fixed revision: `07955f5267e2fb92d6fc6e40fde2507d8fb07b3b`
- Upstream license: GNU Affero General Public License v3.0 or later
  (`AGPL-3.0-or-later`)
- Preserved license and upstream notice: `licenses/ZipPlaFork/AGPL.txt` and
  `licenses/ZipPlaFork/About.txt`

The following fixed-revision upstream files, methods, and processing structures
were examined and used for the book-scoped ZIP raster Viewer runtime:

- `source/ZipPla/ImageLoader.cs`:
  `ImageLoader.GetJpegOrientation(Stream)`,
  `ImageLoader.LoadRotateBitmap(Stream)`,
  the private
  `ImageLoader.GetFullBitmap(Stream, bool, out ImageInfo, string, bool)`, and
  its public `ImageLoader.GetFullBitmap(Stream, string, bool)` wrapper. The
  traced JPEG path uses `SeekableStream.Seekablize(...)`, `Exif.GetAll(...)`,
  `StopBuffering()`, `new Bitmap(seekable)`, and
  `ViewerFormImageFilter.Rotate(...)`.
- `source/ZipPla/ImageLoader.cs`: `VirtualBitmapEx`,
  `VirtualBitmapEx.DataSizeInBytes`, and
  `BitmapEx.GetDataSizeInBytes()`. The accounting includes both other/display
  data and the retained source bitmap.
- `source/ZipPla/PackedImageLoader.cs`: `PackedImageLoader` and
  `ReadOnMemoryMode` (normally `None`), including the retained archive
  reader/entry index and the physical-entry stream passed to
  `ImageLoader.GetFullBitmap(Stream, ...)`.
- `source/ZipPla/ViewerForm.cs`: the one-page-at-a-time worker, current-first
  and nearby work selection, UI completion callback, completed-bitmap
  replacement, loading-mask regions, `priorityLevel` full-page ranking, and
  `ReduceUsingMemory` work-order-based disposal traced end to end.
- `source/ZipPla/GenerarClasses.cs`:
  `BackgroundMultiWorker.SetWorksOrder` and its completion-time selection of
  the first unfinished item from the latest order.
- `source/ZipPla/ViewerFormImageFilter.cs`:
  `ViewerFormImageFilter.GetOrientation(int)` and
  `ViewerFormImageFilter.Rotate(...)`.
- `source/ZipPla/Exif.cs`: `Exif.GetAll(Stream)`.

NivisViewer's `app/zip_raster_book_runtime.py`, especially
`ZipRasterBookRuntime`, `_ZipRasterUnitJob`, and `_ZipRasterFrameStore`,
is a **direct structural translation/port** of that worker ownership and
work-order control flow: one active display-unit job, entry read through
display-ready image preparation in that job, current completion before ordered
prefetch, completed-artifact retention until real unit/byte pressure,
current/next/previous protection, work-order/distance eviction, and
cancellation or rejection of obsolete work. The active three-unit scheduling
frontier is not used as cache membership. It is not a verbatim or line-for-line
translation of the upstream C# source.

The same fixed revision's page-indexed `PreFilteredImageArray`,
`OriginalImageInfoArray`, `ResizedSizeArray`, and `ResizedImageArray` informed
the decision to give decoded sources a longer lifetime than layout-specific
display artifacts.  NivisViewer's `_ZipRasterSourceStore`, preview/full
resolution-sufficiency keys, paired source/frame validity, combined Qt byte
ledger, and direct-mode magnifier projection are new Python/Qt designs rather
than line-for-line translations.  They retain the AGPL provenance notice for
the surrounding runtime while avoiding the upstream WinForms/GDI ownership.

NivisViewer's `app/viewer_presentation_state.py` and the corresponding
integration in `app/viewer_window.py` and `app/viewer_widget.py` also adopt the
single-owner completed-artifact publication structure traced through
`source/ZipPla/ViewerForm.cs` methods
`bmwLoadEachPage_EachRunWorkerCompleted`, `SetNewResizedImage`,
`showCurrentPage`, and `pbView_Paint` / `pbView_PaintToCanvas`. In NivisViewer,
the accepted complete frame, displayed page, slider, status, page history, and
reading progress are published from one presentation commit instead of being
updated independently. This processing organization is treated as a direct
structural port and as AGPL-3.0-or-later-derived. It is not a verbatim or
line-for-line translation of the upstream C# source.

`app/browser_book_preparation.py` and its `BookSession` / application-controller
integration also structurally translate the selected-book prepare-before-open
mechanism from the original ZipPla 1.7.2.9 import, fixed revision
`5e942ef0006decf01c21d9dbe037dba50e763420` of the same repository.
The reference methods are `CatalogForm.tvCatalog_SelectedIndexChanged`,
`SetLookAheadArchive`, `PrepareLookAheadProcess`, `OpenWaitingProcess`, and
`ViewerForm.tmWatchIpc_Tick` / `OpenFile(..., forLookAhead: true)`.
This is AGPL-3.0-or-later-derived structure, Copyright (C) 2016-2017 Rio's
Toolbox. NivisViewer transfers its existing Qt source/runtime owner and prepared
frames instead of starting a hidden external process. The fixed-source mapping
and ownership adaptations are recorded in `docs/ZIPPLAFORK_COMPARISON.md`.

NivisViewer's `app/viewer_page_list_runtime.py` and its integration in
`app/book_session.py` and `app/viewer_window.py` adopt the visible-only
thumbnail ownership structure from `source/ZipPla/CatalogForm.cs`:
`CatalogForm.bmwMakePreview_RunWorkerStarting` (lightweight item creation),
`ThumbViewerItem`, `ThumbViewerItem.LoadAsync`, `ThumbViewerItem.Clear`,
`ThumbViewer.SilentSet`, the data/show-index mappings,
`ThumbViewer.OnPaint` / `PaintPart`, `DrawItem`, `preRenderScroll`,
`OnMouseWheel`, and `ThumbViewer.Clear`.  The structure was introduced in
upstream commit `8ea492821efa95ac66483246c5b17fa71b400f0e` and its thumbnail
concurrency was reduced to one worker by the fixed/head commit
`07955f5267e2fb92d6fc6e40fde2507d8fb07b3b`.

The adopted structure is: lightweight virtual rows, direct page/row mapping,
thumbnail requests only for the visible range plus a small margin, one
low-priority thumbnail job, explicit disposal outside that range, and local
publication of only the completed item.  This is treated as a direct
structural port and as AGPL-3.0-or-later-derived.  The Qt model/view classes,
book/spec generations, cooperative cancellation, separate read-only source
sessions, target-sized `QImage` byte budget, GUI-thread-only accepted
`QPixmap/QIcon` upload, current-Viewer pause/paint-resume gate, and queued
callback/source drainage are independent NivisViewer implementations.  The
upstream paint-time task start, static process-wide semaphore, incomplete
cancellation, 33 ms sleep, GDI bitmap/canvas code, and NTFS alternate-data-
stream thumbnail cache were not copied.

The following are independent NivisViewer Qt/Python implementations, not
literal ZipPlaFork translations:

- `app/image_source.py`: the persistent Python `ZipFile`/entry index,
  request-local cancellation, deferred ZIP close, Pillow decode adapter,
  Qt JPEG decoder-sized adapter, and WebP adapter used by the book runtime.
  The reserved-`QByteArray` and sequential-`QIODevice` JPEG adapters were
  measured for the earlier compatible-path A/B and remain regression/profiling
  code; neither defines the current runtime architecture.
- GUI-thread-only `QPixmap.fromImage`, immutable
  source/layout/request-generation checks, book-epoch and DPR tokens,
  immutable presentation snapshots, committed history/progress policy,
  byte-budgeted page records, and atomic single/spread/wide-split ViewerWidget
  frame replacement.
- NivisViewer-specific Browser-lane gating, render-spec adaptation for
  page-list-independent single/spread/rotation/filter/magnifier behavior,
  stale-result rejection, and BookSession-owned shutdown.

Those Qt/Python mechanisms implement the same performance objective but were
written independently for NivisViewer. The structural portions identified
above remain documented as ZipPlaFork-derived and
AGPL-3.0-or-later-derived. See `docs/ZIPPLAFORK_COMPARISON.md` for the current method-level mapping and
adoption decision. 

NivisViewerは現在、次のソフトウェアを直接依存として使用しています。

- PySide6 / Qt：GUI
- Pillow：画像デコードと画像処理
- natsort：ファイル名の自然順ソート
- pypdfium2 / PDFium：PDFページの読み取り専用レンダリング

Viewer性能設計の比較と構造移植には、AGPL-3.0-or-laterのZipPlaFork
（https://github.com/himamon/ZipPlaFork、固定revision
`07955f5267e2fb92d6fc6e40fde2507d8fb07b3b`）を使用しています。
固定snapshotで確認したupstreamの表示は、`license/About.txt`の
`Copyright ©  2016 Rio's Toolbox`と、
`source/ZipPla/Properties/AssemblyInfo.cs`の
`Copyright © 2016-2017 Rio's Toolbox`です。

NivisViewerはZIP／CBZ book全体について、単一display-unit job、current中心の
work order再構築、current完成後のnext／previous dispatch、完成frameのatomic
publish、近傍page record保持をZipPlaFork由来の構造として直接移植しています。
single／spread、rotation、filter、page-list表示、magnifierなどの機能を理由に
従来のdecode task、render task、prepared/source cache経路へfallbackしません。
NivisViewer独自の拡張は、移動方向を反映した近傍順、
request/generation/source/layout検証、協調cancel、decoder-sized JPEGを同一job
内のdecoder strategyとして使うこと、GUI-thread QPixmap化、完成前の旧frame
保持、全page配列をwheelごとに生成しないdistance rank、decode前のmemory
admission、およびBookSessionによるruntime／archive lifetime所有です。

C#ソースの逐語・行単位コピー、GDI固有処理、binary、upstream source fileの
同梱は行わず、ZipPlaForkをruntime／build依存にもしていません。ただし、
上記worker ownershipとwork-order control flowは直接的な構造翻訳であり、
AGPL-3.0-or-later由来として扱います。固定revision、元file／class／method、
処理内容、NivisViewer側の対応箇所、移植境界、cache accountingの相違は
`docs/ZIPPLAFORK_COMPARISON.md`と
`docs/ZIPPLAFORK_COMPARISON.md`に記録しています。upstreamの完全な
AGPL本文は`licenses/ZipPlaFork/AGPL.txt`、正式通知は
`licenses/ZipPlaFork/About.txt`として、固定revisionの内容を変更せず保持して
います。

RAR／7z／CBR／CB7閲覧では、利用者環境のWindows関連付け、標準インストール先、PATH、または設定画面で指定されたWinRAR／7-Zipの認識済みCLIを任意で呼び出します。

- WinRARはNivisViewerとは別の第三者ソフトウェアです。現在の配布物へWinRAR、UnRAR、RARのバイナリを同梱しません。
- ポータブル版には公式 7-Zip Extra 26.06 から取得した未改変の `x64/7za.exe` を同梱します。主なライセンスは LGPL-2.1-or-later で、一部のコードには BSD 3-clause と BSD 2-clause が適用されます。Copyright (C) 1999-2026 Igor Pavlov. [7-Zip 公式配布元](https://www.7-zip.org/download.html)
- 同梱のCLIは `.7z`／`.cb7` 用で、利用可能な外部CLIがない場合に使用します。ライセンス本文、著作権表示、対応する公式ソースアーカイブと入手案内は、配布物の `_internal/licenses/7-Zip/26.06/` に含まれます。[7-Zip 26.06 公式ソース](https://github.com/ip7z/7zip/releases/download/26.06/7z2606-src.tar.xz)

動画サムネイルではWindows Shellを優先し、利用者が別途用意したFFmpegを任意で呼び出せます。NivisViewerはFFmpegを自動取得・自動インストールせず、現在の配布物へFFmpeg binaryを同梱しません。将来同梱する場合は、採用するbuildと含まれるcodecごとの公式ライセンスおよび再配布条件を改めて監査し、必要な文書を`licenses/`へ追加します。

各依存ソフトウェアのライセンス名や配布条件は、採用するバージョン、配布形態、同梱物によって確認すべき内容が変わるため、この文書では推測による断定を行いません。

正式公開前に、実際に採用する固定バージョン（pypdfium2と同梱PDFiumを含む）の公式配布物および公式ライセンス文書を監査します。pypdfium2については採用wheelへ同梱された正式なライセンスファイルを基準にします。必要な著作権表示、ライセンス本文、NOTICEなどを収集し、`licenses/`ディレクトリへ同梱した上で、この文書に採用バージョンと確認結果を記録します。

frozen配布では、実際に含まれるPySide6／Qt DLLとplugin、shiboken6、Pillowのnative component、pypdfium2／PDFium native binary、PyInstaller bootloaderを監査対象にします。`scripts/collect_licenses.py`はインストール済みdistributionの正式なLICENSE／COPYING／NOTICE等だけを収集し、バージョンmanifestを生成します。自動収集結果は正式公開前に必ず人手で監査します。PyInstallerはビルドツールである一方、生成物にはbootloaderが含まれるためruntime componentとは区別して記録します。

外部書庫用CLIの同梱内容を変更する場合は、その版の公式ライセンス、構成要素ごとの条件、著作権表示および再配布条件を確認し、必要な文書を`licenses/`へ追加します。

## Original ZipPla 1.7.2.9 Browser thumbnail residency

The Browser completed-image residency and direct-redisplay structure derives
from `source/ZipPla/CatalogForm.cs` in <https://github.com/himamon/ZipPlaFork>,
fixed import revision `5e942ef0006decf01c21d9dbe037dba50e763420` (`ZipPla 1.7.2.9`).
License: **AGPL-3.0-or-later**. Copyright: Rio's Toolbox, 2016;
source assembly copyright 2016-2017. The full license and upstream notice are
preserved in `licenses/ZipPlaFork/AGPL.txt` and `licenses/ZipPlaFork/About.txt`.
This is a separate Browser provenance entry; existing Viewer fixed revisions
remain as documented above. The translated methods, Qt ownership/budget
extensions, and boundaries are recorded in `docs/ZIPPLAFORK_COMPARISON.md`.
