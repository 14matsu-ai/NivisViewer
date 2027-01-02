"""English UI catalog keyed by original Japanese source strings.

Keep placeholder names/format specs intact. Do not put paths, user labels,
search queries, persisted identifiers or other runtime user data here.
"""

ENGLISH: dict[str, str] = {
    '同名の項目が既に存在するため変更できません: {p0}': 'Cannot change the name because an item already exists: {p0}',
    'ファイルが使用中のため変更できません。Viewerや他のアプリで閉じてから再試行してください。': 'The file is in use. Close it in the Viewer or other apps and try again.',
    '画像や書庫の読み込み終了を待機中です。少し待ってから再試行してください。': 'Waiting for image or archive reads to finish. Please wait a moment and try again.',
    'ごみ箱への移動待ちのため開けません。操作をキャンセルすると開けます。': 'This item is waiting to move to the Recycle Bin. Cancel the operation to open it.',
    'Viewerや書庫の解放後にごみ箱への移動を続けます。': 'Moving to the Recycle Bin will resume when the Viewer and archive resources are released.',
    'Viewerや書庫の解放を待機中です。少し待ってから再試行してください。': 'Waiting for Viewer or archive resources to be released. Please wait a moment and try again.',
    "オンラインのみの項目です。Dropboxなどの同期アプリでダウンロードしてから、一覧を更新してください。": "This item is online-only. Download it using Dropbox or your sync app, then refresh the list.",
    "GIMP（XCF画像）": "GIMP (XCF images)",
    "XCFには、CLIPやPSDのように取り出して表示できるプレビュー画像がないため、読み込み・表示に時間がかかります。": "Unlike CLIP or PSD, XCF has no saved preview image that can be extracted for display, so loading and displaying it takes longer.",
    "XCF画像の読み込みを有効にする（再起動後に反映）": "Enable XCF images (restart required)",
    "GIMPを確認": "Check GIMP",
    "GIMP：未確認": "GIMP: not checked",
    "GIMP：確認中…": "GIMP: checking…",
    "GIMP：検出済み {p0}\n{p1}": "GIMP: detected {p0}\n{p1}",
    "GIMP 3が見つからないか、指定した実行ファイルを利用できません。": "GIMP 3 was not found or the selected executable is unavailable.",
    "GIMP実行ファイルを選択": "Select GIMP executable",
    "実行ファイル (*.exe);;すべてのファイル (*.*)": "Executables (*.exe);;All files (*.*)",
    "XCFの読み込みにGIMP 3を使用します。CLIPには不要です。空欄は自動検出、指定した場合はその実行ファイルを使用します。": "GIMP 3 is used to read XCF files. CLIP does not need it. Leave blank for automatic detection, or select the executable to use.",
    ('ファイル数の多いフォルダの再表示を高速化します。\n'
     '前回の一覧をメモリから先に表示し、あとで変更を確認します。\n'
     '保存した一覧を使い、検索・タグ・レートの絞り込みと解除も高速化します。\n'
     'HDDや大量ファイルのフォルダで特に効果的です。'):
        'Speeds up returning to folders with many files.\nShows the previous listing from memory first, then checks for changes.\nReuses saved listings to speed up applying and clearing search, tag and rating filters.\nEspecially useful for HDDs or folders with many files.',
    ('この設定は、ファイル数の多いフォルダを戻る・進むなどで再表示するときの待ち時間を短くするためのものです。'
     'HDDや大量ファイルのフォルダで特に効果的です。\n\n'
     '保存した一覧と並び順を再利用して、検索・タグ・レートの絞り込みと解除も高速化します。'
     'タグ・レートの変更やファイルの移動・追加・削除は一覧へ反映します。'
     '一覧が保存上限を超える場合や更新中は、通常の処理を使います。\n\n'
     '画像サムネイルではなく、フォルダ一覧のメタデータだけを現在のセッション中メモリに一時保存します。'
     '戻る・進むなどでは前回の一覧を先に表示し、バックグラウンドで追加・削除・変更を確認します。'
     '上限に達すると古い一覧から解放します。無効にすると保存しません。場所の履歴件数とは別の設定です。'):
        'This option shortens the wait when returning to folders with many files using Back or Forward. It is especially useful for HDDs or folders with many files.\n\nReusing saved listings and their order also speeds up applying and clearing search, tag and rating filters. Tag and rating edits, moves, additions and deletions are reflected in the listing. Listings above the storage limit or being updated use normal processing.\n\nIt temporarily stores folder-list metadata in memory for the current session; it does not store image thumbnails. Back and Forward show the previous listing first, then check additions, deletions and changes in the background. Older listings are released at the limit. Disable it to keep nothing. It is independent of the location-history count.',
    "ショートカット": "Shortcuts",
    "Browser ショートカット": "Browser shortcuts",
    "Viewer ショートカット": "Viewer shortcuts",
    "Browser の入力コンテキスト": "Browser input context",
    "Viewer の入力コンテキスト": "Viewer input context",
    "選択中の項目やジェスチャー操作の途中では、キャンセルキーが先に操作を解除します。": "Cancel first dismisses an active selection or gesture.",
    "絞り込み解除はコピー／切り取り候補解除より先に行います。": "Filters are cleared before copy/cut candidates.",
    "アドレス欄や文字入力中は、Escapeを編集操作に使います。": "Escape edits text first in the address bar and text inputs.",
    "お気に入り切替は、右クリックした項目ではなく現在開いているフォルダを対象にします。": "Favorites toggle the currently open folder, not the right-clicked item.",
    "選択操作を先に解除し、次に絞り込み、最後にコピー／切り取り候補を解除します。": "Cancel active selection first, then filters, then copy/cut candidates.",
    "拡大・原寸表示では矢印キーで画像を移動し、Shiftで移動量を増やします。": "When zoomed or at actual size, arrow keys pan the image; Shift increases the step.",
    "数字キー＋Sの間隔指定は、キーを押す順序を問いません。": "Number-key + S interval selection works in either key order.",
    "数字キー＋Sの間隔指定: 有効": "Number-key + S interval selection: Enabled",
    "数字キー＋Sの間隔指定: 無効": "Number-key + S interval selection: Disabled",
    "一時状態の解除は拡大鏡・ジェスチャーを優先し、なければ全画面を解除します。": "Cancel temporary state first dismisses the magnifier or gesture, then exits fullscreen if needed.",
    "下へドラッグ (D):": "Drag down (D):",
    "上へドラッグ (U):": "Drag up (U):",
    "左へドラッグ (L):": "Drag left (L):",
    "右へドラッグ (R):": "Drag right (R):",
    "機能名またはキーを検索": "Search by function or key",
    "キーの組み合わせで検索（1つのキーまたは同時押し）": "Search by one key or simultaneous key combination",
    "キーの組み合わせを入力すると、そのキーを割り当てた機能を表示します。": "Enter a key or simultaneous combination to show its assigned actions.",
    "検索をクリア": "Clear search",
    "検索・評価・タグ絞り込みを解除も含める": "Also clear search, rating, and tag filters",
    "無効（操作をキャンセルに含む）": "Disabled (included in Cancel operation)",
    "空欄は未割り当て。1つのキーまたは同時押しのみ。": "Blank means unassigned. Use one key or a simultaneous key combination.",
    "競合を移動": "Move conflict",
    "既定に戻す": "Reset to default",
    "数字キー＋Sでスライドショーを開始": "Start slideshow with a number key + S",
    "有効時は未修飾の1〜9とSをこの機能が予約します。Ctrl付きは利用できます。": "When enabled, this feature reserves unmodified 1–9 and S. Ctrl combinations remain available.",
    "このタブのすべての設定を既定に戻す": "Reset all settings in this tab",
    "ショートカットは1つのキーまたは同時押しで指定してください": "Use one key or a simultaneous key combination for each shortcut",
    "Ctrl・Shift・Altだけでは登録できません。ほかのキーと組み合わせてください": "Ctrl, Shift, or Alt alone cannot be assigned. Combine it with another key.",
    "3欄を超える保存済みショートカットも保持します: {p0}件": "Saved shortcuts beyond the three visible fields are preserved: {p0}",
    "数字キー＋Sのスライドショー機能が予約しているキーです。機能を無効にするか、割り当てを変更してください: {p0}": "This key is reserved by the number key + S slideshow feature. Disable it or change the assignment: {p0}",
    "数字キー＋Sのスライドショー機能が予約しているキーです。機能を無効にするか、割り当てを変更してください: {p0}（{p1}）": "This key is reserved by the number key + S slideshow feature. Disable it or change the assignment: {p0} ({p1})",
    "同じショートカットが複数の機能に割り当てられています: {p0}": "The same shortcut is assigned to multiple functions: {p0}",
    "同じショートカットが複数の機能に割り当てられています: {p0}（{p1} / {p2}）": "The same shortcut is assigned to multiple functions: {p0} ({p1} / {p2})",
    "戻る": "Back",
    "進む": "Forward",
    "上へ": "Up",
    "更新": "Refresh",
    "アドレス欄へ移動": "Focus address bar",
    "名前の変更": "Rename",
    "削除": "Delete",
    "コピー": "Copy",
    "切り取り": "Cut",
    "貼り付け": "Paste",
    "新しいフォルダ": "New folder",
    "現在のフォルダをお気に入りに登録／解除": "Add/remove current folder from favorites",
    "右クリックした項目ではなく、現在開いているフォルダをお気に入りに登録／解除します。": "Adds or removes the currently open folder, not the right-clicked item, from favorites.",
    "履歴を戻る": "Back in history",
    "検索・評価・タグ絞り込みを解除": "Clear search, rating and tag filters",
    "選択項目を開く": "Open selected item",
    "操作をキャンセル": "Cancel operation",
    "Browser操作をキャンセル（絞り込み・コピー候補など）": "Cancel Browser operation (filters, copy/cut candidates, and more)",
    "次ページ": "Next page",
    "前ページ": "Previous page",
    "下スクロール／次ページ": "Scroll down / next page",
    "上スクロール／前ページ": "Scroll up / previous page",
    "1ページ進む": "Advance one page",
    "1ページ戻る": "Go back one page",
    "先頭ページ": "First page",
    "最終ページ": "Last page",
    "次の本": "Next book",
    "前の本": "Previous book",
    "ページ指定": "Go to page",
    "単ページ／見開き切替": "Toggle single / spread",
    "読み方向切替": "Toggle reading direction",
    "全画面切替": "Toggle fullscreen",
    "一時状態を解除": "Cancel temporary state",
    "拡大": "Zoom in",
    "縮小": "Zoom out",
    "ウィンドウに合わせる": "Fit to window",
    "拡大鏡切替": "Toggle magnifier",
    "ブックマーク切替": "Toggle bookmark",
    "現在画像のパスをコピー": "Copy current image path",
    "現在画像をコピー": "Copy current image",
    "現在の表示をコピー": "Copy current view",
    "ページ情報": "Page information",
    "開く": "Open",
    "再読み込み": "Reload",
    "Viewerを終了": "Quit Viewer",
    "左に回転": "Rotate left",
    "右に回転": "Rotate right",
    "回転を解除": "Reset rotation",
    "スライドショー開始／停止": "Start / stop slideshow",
    "スライドショー間隔を選択": "Choose slideshow interval",
    "Viewerを閉じる": "Close Viewer",
    "表示履歴を戻る / 進む": "Back / Forward in viewing history",
    "下スクロールまたは次ページ": "Scroll down or next page",
    "上スクロールまたは前ページ": "Scroll up or previous page",
    "先頭 / 最後": "First / Last",
    "単ページ / 見開き切替": "Toggle single-page / spread view",
    "拡大鏡・ジェスチャー解除（なければ全画面解除）": "Cancel magnifier or gesture; otherwise exit fullscreen",
    "スライドショー開始/停止（キーを離したとき）": "Start / stop slideshow on key release",
    "間隔を選択し、Enterでスライドショー開始": "Choose interval, then Enter to start slideshow",
    "次 / 前の本": "Next / Previous book",
    "Viewerを閉じるキー": "Viewer close key",
    "フォルダ一覧をメモリに一時保存する": "Keep folder listings in memory",
    "ファイル数の多いフォルダの再表示を高速化します。\n前回の一覧をメモリから先に表示し、あとで変更を確認します。\nHDDや大量ファイルのフォルダで特に効果的です。": "Speeds up returning to folders with many files.\nShows the previous listing from memory first, then checks for changes.\nEspecially useful for HDDs or folders with many files.",
    "メモリに保存する最大項目数": "Maximum items to keep in memory",
    "メモリに一時保存する一覧の合計項目数です。上限に達すると古い一覧から解放します。表示のメモリ量は保守的な概算で、推定96MiBの安全上限により先に解放される場合があります。": "Total item limit for temporary in-memory listings. Older listings are released at the limit. The displayed memory amount is a conservative estimate; the estimated 96 MiB safety limit may release listings sooner.",
    "{p0}項目（推定約{p1}MiB）": "{p0} items (approximately {p1} MiB)",
    "フォルダ一覧メモリ保存の説明": "Folder listing memory cache help",
    "この設定は、ファイル数の多いフォルダを戻る・進むなどで再表示するときの待ち時間を短くするためのものです。HDDや大量ファイルのフォルダで特に効果的です。\n\n画像サムネイルではなく、フォルダ一覧のメタデータだけを現在のセッション中メモリに一時保存します。戻る・進むなどでは前回の一覧を先に表示し、バックグラウンドで追加・削除・変更を確認します。上限に達すると古い一覧から解放します。無効にすると保存しません。場所の履歴件数とは別の設定です。": "This option shortens the wait when returning to folders with many files using Back or Forward. It is especially useful for HDDs or folders with many files.\n\nIt temporarily stores folder-list metadata in memory for the current session; it does not store image thumbnails. Back and Forward show the previous listing first, then check additions, deletions and changes in the background. Older listings are released at the limit. Disable it to keep nothing. It is independent of the location-history count.",
    "一覧を更新中のため操作できません": "File operations are unavailable while the listing is being refreshed",
    "タグの管理": "Manage tags",
    "登録名の変更・削除ではファイルのタグは変わりません。同じ名前を登録すると、既存の一致するタグも表示されます。": "Renaming or removing a registered name does not change file tags. Registering a name also shows existing matching tags.",
    "タグ名": "Tag name",
    "色": "Color",
    "追加": "Add",
    "下へ": "Move down",
    "タグ名が空、使用できない文字を含む、または重複しています。": "A tag name is empty, contains invalid characters, or is duplicated.",
    "選択項目のタグ": "Tags for selected items",
    "適用すると選択項目のファイル名が変わります。混在のままのタグは変更しません。": "Apply renames the selected items. Tags left in the mixed state stay unchanged.",
    "タグ": "Tags",
    "{p0}（未登録）": "{p0} (unregistered)",
    "タグで絞り込み": "Filter by tags",
    "含むタグすべてに一致（AND）": "Match all included tags (AND)",
    "含むタグのいずれかに一致（OR）": "Match any included tag (OR)",
    "条件": "Condition",
    "指定なし": "Any",
    "含む": "Include",
    "除外": "Exclude",
    "タグ ({p0})": "Tags ({p0})",
    "タグボタンをまとめる": "Group tag buttons",
    "登録タグの絞り込みを「タグ」ボタンのメニューへまとめます。": "Put registered tag filters in the Tags button menu.",
    "選択の解除": "Clear tag selection",
    "登録タグをすべて表示": "Show all registered tags",
    "クリックでタグ絞り込み: {p0}": "Click to filter by tag: {p0}",
    "タグを除外中: {p0}": "Excluding tag: {p0}",
    "タグ変更: {p0}件成功、{p1}件失敗": "Tag changes: {p0} succeeded, {p1} failed",
    "{p0}件のタグを変更しました": "Changed tags for {p0} items",
    "移動元のBrowser一覧がありません": "The originating Browser list is unavailable",
    "移動できるフォルダーがありません": "No adjacent folder is available",
    "画像がないためBrowserでフォルダーを表示しました": "No images; the folder is shown in Browser",
    "画像表示中はサイドボタンでフォルダー間を移動": "Side buttons navigate folders for images",
    "サイドボタンでフォルダー・書庫間を移動（画像のないフォルダーは飛ばす）": "Side buttons: folders and archives\n(skip folders without images)",
    "最後のページで先頭に戻って繰り返す": "Repeat from the first page at the end",
    "{seconds}秒": "{seconds} seconds",
    "S: スライドショー開始/停止（キーを離したとき）": "S: Start / stop slideshow on key release",
    "1〜9を押しながらS（逆順も可）: 指定秒数でスライドショー開始": "Hold 1–9 and S (either order): Start slideshow at that interval in seconds",
    "Shift+S: 間隔を選択し、Enterでスライドショー開始": "Shift+S: Choose interval, then Enter to start slideshow",
    "ルーペを画像の外側にも移動できる": "Allow magnifier outside the image",
    "ZIPに圧縮する準備をしています…": "Preparing ZIP compression…",
    "ZIPに圧縮中": "Compressing to ZIP",
    "ZIPに圧縮中… {p0}\n{p1:.1f} MiB 処理済み": "Compressing to ZIP… {p0}\n{p1:.1f} MiB processed",
    "zipに圧縮": "Compress to ZIP",
    "ZIPファイル名:": "ZIP filename:",
    "未完了の一時ファイルはZIPに含められません": "Incomplete temporary files cannot be included in a ZIP.",
    "リンクやジャンクションはZIPに含められません": "Links and junctions cannot be included in a ZIP.",
    "通常のファイルまたはフォルダだけをZIPにできます": "Only regular files and folders can be compressed to ZIP.",
    "圧縮する項目が選択されていません": "No items selected for compression.",
    "現在のフォルダ内の項目を選択してください": "Select items in the current folder.",
    "RAR／7zを扱えるWinRARまたは7-Zipが見つかりません。設定から外部書庫バックエンドを確認してください。": "WinRAR or 7-Zip was not found. Check the external archive backend in Settings.",
    "書庫が見つかりません。": "Archive not found.",
    "この書庫形式には対応していません。": "This archive format is not supported.",
    "書庫を開けません。壊れている可能性があります。": "Cannot open the archive. It may be corrupt.",
    "パスワード付き書庫は現在開けません。": "Password-protected archives are not currently supported.",
    "書庫内の項目数が多すぎます。": "The archive contains too many entries.",
    "外部書庫処理がタイムアウトしました。": "External archive processing timed out.",
    "外部書庫処理をキャンセルしました。": "External archive processing was cancelled.",
    "外部バックエンドで書庫を処理できませんでした。": "The external backend could not process the archive.",
    "外部バックエンドの書庫情報を解析できませんでした。": "Could not parse archive information from the external backend.",
    "画像フォルダ": "Image folder",
    "画像": "Image",
    "その他": "Other",
    "種類": "Type",
    "名前": "Name",
    "作成日時": "Created",
    "アクセス日時": "Accessed",
    "更新日時": "Modified",
    "サイズ": "Size",
    "ランダム": "Random",
    "昇順": "Ascending",
    "降順": "Descending",
    "極小": "Extra compact",
    "コンパクト": "Compact",
    "中": "Medium",
    "ゆったり": "Comfortable",
    "大": "Large",
    "起動時検出を使用": "Use startup detection",
    "設定画面で確認": "Check in Settings",
    "コピー元": "Source",
    "元種別": "Source type",
    "先種別": "Destination type",
    "衝突": "Conflict",
    "処理": "Action",
    "PDF表示機能を利用できません。pypdfium2がインストールされているか確認してください。": "PDF viewing is unavailable. Check that pypdfium2 is installed.",
    "PDFが見つかりません。": "PDF not found.",
    "このPDFはパスワードで保護されています。現在のバージョンでは開けません。": "This PDF is password-protected and cannot be opened in this version.",
    "PDFのパスワードが正しくありません。": "Incorrect PDF password.",
    "PDFを開けません。壊れている可能性があります。": "Cannot open the PDF. It may be corrupt.",
    "このPDFのセキュリティ方式には対応していません。": "This PDF security method is not supported.",
    "PDFに表示可能なページがありません。": "The PDF has no viewable pages.",
    "PDFのページ数が上限を超えています。": "The PDF exceeds the page limit.",
    "PDFページの寸法が不正です。": "Invalid PDF page dimensions.",
    "PDFのレンダリング解像度が上限を超えています。": "PDF render resolution exceeds the limit.",
    "PDFページを表示できません。": "Cannot display the PDF page.",
    "PDF処理をキャンセルしました。": "PDF processing was cancelled.",
    "PDF処理中に内部エラーが発生しました。": "An internal error occurred while processing the PDF.",
    "レターボックス（全体を表示）": "Letterbox (whole image)",
    "パンスキャン（中央部分）": "Pan and scan (center)",
    "スマートクリップ（自動検出）": "Smart clip (automatic)",
    "全体表示": "Fit whole image",
    "中央クロップ": "Center crop",
    "3:2 横": "3:2 landscape",
    "2:3 縦": "2:3 portrait",
    "4:3 横": "4:3 landscape",
    "3:4 縦": "3:4 portrait",
    "16:9 横": "16:9 landscape",
    "9:16 縦": "9:16 portrait",
    "√2:1 横": "√2:1 landscape",
    "1:√2 縦": "1:√2 portrait",
    "何もしない": "Do nothing",
    "前のページ": "Previous page",
    "次のページ": "Next page",
    "先頭ページ": "First page",
    "最終ページ": "Last page",
    "全画面表示を切り替え": "Toggle fullscreen",
    "Viewerを閉じる": "Close Viewer",
    "単ページ／見開きを切り替え": "Toggle single-page / spread view",
    "読み方向を切り替え": "Toggle reading direction",
    "最小限": "Minimal",
    "256 MB前後": "About 256 MB",
    "512 MB前後": "About 512 MB",
    "1 GB前後": "About 1 GB",
    "2 GB前後": "About 2 GB",
    "4 GB前後": "About 4 GB",
    "8 GB前後": "About 8 GB",
    "16 GB前後": "About 16 GB",
    "32 GB前後": "About 32 GB",
    "自動": "Automatic",
    "モアレ低減": "Reduce moiré",
    "高品質": "High quality",
    "滑らか": "Smooth",
    "ドット保持": "Preserve pixels",
    "高速": "Fast",
    "シャープ": "Sharp",
    "面積平均": "Area averaging",
    "最近傍": "Nearest neighbor",
    "バイリニア": "Bilinear",
    "バイキュービック": "Bicubic",
    "ファイル操作を実行中": "File operation in progress",
    "ファイル操作を実行中です。\n［はい］: 操作を続けてウィンドウを閉じる\n［いいえ］: 操作をキャンセルして閉じる\n［キャンセル］: ウィンドウを閉じない": "A file operation is in progress.\n[Yes]: Finish the operation, then close\n[No]: Cancel the operation and close\n[Cancel]: Keep the window open",
    "ファイル操作をキャンセルして終了しています…": "Cancelling the file operation before closing…",
    "ファイル操作の完了後にウィンドウを閉じます…": "The window will close when the file operation finishes…",
    "ファイル操作を中止しています…": "Stopping the file operation…",
    "ファイル操作が完了していません。どうしますか？": "A file operation is still running. What would you like to do?",
    "完了後に閉じる": "Close when finished",
    "操作を中止して閉じる": "Stop operation and close",
    "閉じない": "Keep open",
    "NivisViewer - ファイル操作": "NivisViewer - File Operations",
    " — 確認中": " — Checking",
    " — 見つかりません": " — Not found",
    " — 現在確認できません": " — Currently unavailable",
    "確認中": "Checking",
    "見つかりません": "Not found",
    "現在確認できません": "Currently unavailable",
    "本を開けません: {p0}": "Cannot open book: {p0}",
    "表示可能な画像がありません。": "No viewable images found.",
    "画像ソースを閉じられません: {p0}": "Cannot close image source: {p0}",
    "省略した上位階層": "Hidden parent folders",
    "{p0} 直下のフォルダ": "Folders directly inside {p0}",
    "フォルダを読み込めません: {p0} ({p1})": "Cannot read folder: {p0} ({p1})",
    "★{p0}以上": "★{p0} or higher",
    "★{p0}のみ": "★{p0} only",
    "未評価": "Unrated",
    "フィルタ解除": "Clear filter",
    "現在: ★{p0}以上": "Current: ★{p0} or higher",
    "現在: ★{p0}のみ": "Current: ★{p0} only",
    "現在: 未評価": "Current: Unrated",
    "現在: 絞り込みなし": "Current: No filter",
    "{p0}\nクリック: ★X以上で絞り込み（同じ条件で解除）\n右クリック: ★Xのみ／未評価／解除": "{p0}\nClick: Filter by ★X or higher (click again to clear)\nRight-click: ★X only / Unrated / Clear",
    "ファイル名（読み取り専用）": "Filename (read-only)",
    "NivisViewer - ブラウザ": "NivisViewer - Browser",
    "フォルダへアクセスできません": "Cannot access folder",
    "フォルダを更新しました": "Folder refreshed",
    "フォルダが見つかりません": "Folder not found",
    "このファイル形式は表示できません": "This file type cannot be displayed",
    "現在: {p0}": "Current: {p0}",
    "フォルダを読み込めません": "Cannot read folder",
    "子フォルダはありません": "No subfolders",
    "NivisViewerでは表示できません。既定のアプリで開きました": "Opened in the default app; NivisViewer cannot display this file",
    "NivisViewerでは表示できません。": "NivisViewer cannot display this file.",
    " 関連付けアプリで開けませんでした": " Could not open the associated app",
    "関連付けで開く対象が見つかりません": "File to open with another app was not found",
    "アプリ選択画面を開きました": "App chooser opened",
    "アプリ選択画面を開けませんでした": "Could not open the app chooser",
    "Explorerを開けませんでした": "Could not open Explorer",
    "{p0}項目をコピー候補にしました": "{p0} items ready to copy",
    "{p0}項目の名前をコピーしました": "Copied {p0} item names",
    "{p0}項目を切り取り候補にしました": "{p0} items ready to move",
    "貼り付けるファイルがありません": "No files to paste",
    "同じフォルダへの移動は行いません": "Items will not be moved to the same folder",
    "名前の変更": "Rename",
    "新しい名前:": "New name:",
    "拡張子の変更": "Change extension",
    "拡張子を変更すると項目を開けなくなる場合があります。続行しますか？": "Changing the extension may make this item unreadable. Continue?",
    "「{p0}」をごみ箱へ移動しますか？": "Move “{p0}” to the Recycle Bin?",
    "{p0}項目をごみ箱へ移動しますか？": "Move {p0} items to the Recycle Bin?",
    "削除": "Delete",
    "名前が無効です": "Invalid name",
    "名前変更を開始できませんでした": "Could not start rename",
    "コピー先を選択": "Choose copy destination",
    "移動先を選択": "Choose move destination",
    "新しいフォルダ": "New Folder",
    "新しいフォルダ名を生成できません": "Could not generate a new folder name",
    "フォルダ名:": "Folder name:",
    "安全な境界でキャンセルしています…": "Cancelling at a safe stopping point…",
    "NivisViewerの未完了一時ファイルは操作できません": "Incomplete NivisViewer temporary files cannot be modified",
    "別のファイル操作を実行中です": "Another file operation is in progress",
    "ファイル操作を開始できません": "Cannot start file operation",
    "ViewerWindowで使用中": "In use by Viewer",
    "この項目はViewerWindowで開かれています。\n対象Viewerを閉じて操作を続けますか？": "This item is open in a Viewer window.\nClose that Viewer and continue?",
    "PDFの解放を待機中のためファイル操作を開始できません": "Cannot start file operation while waiting for PDF resources to be released",
    "名前を使用できません": "Name unavailable",
    "最近使った移動先": "Recent destinations",
    "（履歴なし）": "(No history)",
    "お気に入り": "Favorites",
    "（お気に入りなし）": "(No favorites)",
    "指定先...": "Choose destination...",
    "{p0}中… 0 / {p1}": "{p0}… 0 / {p1}",
    "{p0}中… {p1} / {p2}": "{p0}… {p1} / {p2}",
    "{p0}をキャンセルしました": "{p0} cancelled",
    "{p0}完了: 成功{p1}件、スキップ{p2}件、失敗{p3}件": "{p0} complete: {p1} succeeded, {p2} skipped, {p3} failed",
    "（元項目残留{p0}件）": " ({p0} source items retained)",
    "ファイル操作の一部を完了できませんでした": "Some file operations could not be completed",
    "成功: {p0}件\n失敗: {p1}件\nエラー種別: {p2}\n同名項目は上書きせずスキップします。": "Succeeded: {p0}\nFailed: {p1}\nError type: {p2}\nItems with matching names are skipped, not overwritten.",
    "{p0}が完了しました": "{p0} completed",
    "名前を変更できませんでした": "Could not rename",
    "名前変更": "Rename",
    "コピー": "Copy",
    "移動": "Move",
    "フォルダ作成": "Create folder",
    "現在のフォルダをお気に入りへ追加しました": "Current folder added to favorites",
    "このフォルダは登録済みです": "This folder is already in favorites",
    "フォルダをお気に入りへ追加しました": "Folder added to favorites",
    "現在のフォルダをお気に入りから削除しました": "Current folder removed from favorites",
    "お気に入りの表示名": "Favorite display name",
    "表示名:": "Display name:",
    "ブックマーク先が見つかりません": "Bookmark target not found",
    "履歴の項目が見つかりません": "History item not found",
    "閲覧履歴を消去": "Clear browsing history",
    "閲覧履歴をすべて消去しますか？": "Clear all browsing history?",
    "検索履歴を表示（{p0}件）": "Show search history ({p0} entries)",
    "検索履歴を消去": "Clear search history",
    "検索履歴をすべて消去": "Clear all search history",
    '前のNivisViewerが終了処理中か、このプロファイルを使用しています。終了を待ってから、もう一度開いてください。':
        'Another NivisViewer instance is shutting down or using this profile. Wait for it to exit, then open NivisViewer again.',
    "変更できません": "Cannot change",
    "{p0}: 名前変更を開始できませんでした": "{p0}: Could not start rename",
    "フォルダ": "Folder",
    "レート変更: {p0}件成功、{p1}件失敗": "Rating changes: {p0} succeeded, {p1} failed",
    "{p0}件のレートを変更しました": "Changed ratings for {p0} items",
    "{p0} ページ": "{p0} pages",
    "切り取り／コピー候補を解除しました": "Cleared cut/copy selection",
    "ナビゲーション": "Navigation",
    "戻る": "Back",
    "前に表示していたフォルダへ戻る (Alt+Left)": "Go back to the previous folder (Alt+Left)",
    "進む": "Forward",
    "戻る前のフォルダへ進む (Alt+Right)": "Go forward to the next folder (Alt+Right)",
    "上へ": "Up",
    "ひとつ上の階層へ移動 (Alt+Up)": "Go to the parent folder (Alt+Up)",
    "更新": "Refresh",
    "現在のフォルダを更新 (F5)": "Refresh current folder (F5)",
    "フォルダ、画像、ZIP/CBZのパス": "Folder, image, or ZIP/CBZ path",
    "パスを入力してEnterで移動。相対パスは現在のフォルダ基準です。": "Enter a path and press Enter. Relative paths start from the current folder.",
    "最近表示したフォルダ": "Recent folders",
    "一覧の並び替え（ランダムを選び直すと並び直します）": "Sort items (select Random again to reshuffle)",
    "ファイル名を検索": "Search filenames",
    "ファイル": "File",
    "切り取り": "Cut",
    "貼り付け": "Paste",
    "指定先へコピー...": "Copy to...",
    "指定先へ移動...": "Move to...",
    "コピー先": "Copy to",
    "移動先": "Move to",
    "表示": "View",
    "サイドバーを表示": "Show sidebar",
    "お気に入りを表示": "Show favorites",
    "フォルダツリーを表示": "Show folder tree",
    "履歴を表示": "Show history",
    "サイドバーレイアウト": "Sidebar layout",
    "お気に入り上／ツリー下": "Favorites above / Tree below",
    "ツリー上／お気に入り下": "Tree above / Favorites below",
    "タブ": "Tabs",
    "お気に入りのみ": "Favorites only",
    "ツリーのみ": "Tree only",
    "フォルダツリー同期": "Folder tree synchronization",
    "同期しない": "Do not synchronize",
    "現在フォルダを選択": "Select current folder",
    "現在フォルダへフォーカス": "Focus on current folder",
    "無関係な自動展開を折りたたむ": "Auto-collapse unrelated folders",
    "ブックマーク": "Bookmarks",
    "現在のフォルダを追加": "Add current folder",
    "履歴": "History",
    "閲覧履歴をすべて消去...": "Clear all browsing history...",
    "設定": "Settings",
    "0 個の項目": "0 items",
    "選択項目のパス": "Selected item path",
    "999999 ページ": "999999 pages",
    "キャンセル": "Cancel",
    "{p0} — 読み込み中… {p1}項目": "{p0} — Loading… {p1} items",
    "{p0} 個を選択": "{p0} selected",
    "{p0} 個の項目": "{p0} items",
    "先頭のフォルダを使用します（ほか{p0}件）": "Using the first folder ({p0} more)",
    "ドロップした項目は現在の一覧に表示されません": "The dropped item is not visible in the current list",
    "この場所にはドロップできません": "Cannot drop items here",
    "{p0}件をお気に入りへ追加しました": "Added {p0} folders to favorites",
    "選択文字をコピー": "Copy selected text",
    "選択文字で検索": "Search selected text",
    "開く": "Open",
    "関連付けで開く...": "Open with...",
    "エクスプローラーで開く": "Open in Explorer",
    "現在の階層をエクスプローラーで開く": "Open current folder in Explorer",
    "名前をコピー": "Copy name",
    "レート": "Rating",
    "ファイル操作は完了しましたが、メタデータ同期の確認が必要です": "The file operation completed, but metadata synchronization needs attention.",
    "（ファイル操作は完了しました。メタデータ同期の確認が必要です）": "(The file operation completed. Check metadata synchronization.)",
    "なし": "None",
    "プロパティ": "Properties",
    "新しいViewerWindowで開く": "Open in a new Viewer",
    "ブックマークから削除": "Remove bookmark",
    "エクスプローラーで場所を開く": "Open location in Explorer",
    "表示名を変更": "Change display name",
    "上へ移動": "Move up",
    "下へ移動": "Move down",
    "お気に入りから削除": "Remove from favorites",
    "選択項目をここへコピー": "Copy selected items here",
    "選択項目をここへ移動": "Move selected items here",
    "ツリーのルートを戻す": "Reset tree root",
    "親フォルダを表示": "Show parent folder",
    "この履歴を削除": "Remove from history",
    "内部一時ファイルを最終destinationに指定できません": "An internal temporary file cannot be the final destination",
    "コピー公開後の事後条件を満たしていません": "Post-copy validation failed",
    "コピーサイズが一致しません: expected={p0}, copied={p1}": "Copy size mismatch: expected={p0}, copied={p1}",
    "プロファイルは読み取り専用です。": "The profile is read-only.",
    "未確認": "Not checked",
    "利用可能": "Available",
    "利用不可": "Unavailable",
    "エラー": "Error",
    "停止済み": "Stopped",
    "NivisViewerについて／診断情報": "About NivisViewer / Diagnostics",
    "診断情報をコピー": "Copy diagnostics",
    "ログフォルダを開く": "Open log folder",
    "ライセンス情報を開く": "Open license information",
    "カスタム色": "Custom color",
    "色を選択…": "Choose color…",
    "代替サムネイル背景色": "Fallback thumbnail background",
    "動画フレームを読み込めません: {p0}": "Cannot read video frame: {p0}",
    "動画フレームを描画できません": "Cannot render video frame",
    "動画サムネイルの出力が大きすぎます": "Video thumbnail output is too large",
    "(不明)": "(Unknown)",
    "不明": "Unknown",
    "フォルダ（サイズ不明）": "Folder (size unknown)",
    "{p0}\n元: {p1}\n先: {p2}": "{p0}\nFrom: {p1}\nTo: {p2}",
    "ファイル名の衝突": "Filename conflict",
    "同じ種類の衝突へ適用": "Apply to conflicts of the same type",
    "現在の処理": "Current operation",
    "同名ファイル名": "Conflicting filename",
    "コピー元／移動元": "Source",
    "元のサイズ／更新日時": "Source size / Modified",
    "コピー先／移動先": "Destination",
    "先のサイズ／更新日時": "Destination size / Modified",
    "種別": "Type",
    "選択中の処理": "Selected action",
    "スキップ": "Skip",
    "両方残す": "Keep both",
    "置き換え": "Replace",
    "マージ": "Merge",
    "処理を選択してください。既定では安全のためスキップします。": "Choose an action. Skip is the safe default.",
    "内部一時ファイルではないため削除しません": "Not deleted: this is not an internal temporary file",
    "未完了のファイル操作一時データを検出しました artifact=%s final=%s nested=%s size=%s mtime_ns=%s final_exists=%s source_known=%s": "Incomplete file-operation data found artifact=%s final=%s nested=%s size=%s mtime_ns=%s final_exists=%s source_known=%s",
    "詳細": "Details",
    "待機 {p0}": "Queued: {p0}",
    "  残り約{p0}秒": "  About {p0} seconds remaining",
    "失敗": "Failed",
    "\n  未回収artifact: {p0}": "\n  Unremoved temporary artifact: {p0}",
    "キャンセルしました": "Cancelled",
    "完了: 成功 {p0} / スキップ {p1} / 失敗 {p2}": "Complete: {p0} succeeded / {p1} skipped / {p2} failed",
    "（元項目残留 {p0}）": " ({p0} source items retained)",
    "完了": "Complete",
    "INTERNAL_STAGING_ARTIFACT: NivisViewerの未完了一時ファイルは通常のファイル操作対象にできません: {p0}": "INTERNAL_STAGING_ARTIFACT: Incomplete NivisViewer temporary files cannot be used in normal file operations: {p0}",
    "対象が見つかりません: {p0}": "Item not found: {p0}",
    "アクセスできません: {p0}": "Cannot access: {p0}",
    "確認できません: {p0}: {p1}": "Cannot check: {p0}: {p1}",
    "コピー先の空き容量が不足しています（必要 {p0} bytes / 空き {p1} bytes）": "Not enough free space at the destination (required: {p0} bytes / available: {p1} bytes)",
    "コピー先の空き容量を確認できません: {p0}": "Cannot check free space at the destination: {p0}",
    "名前が変更されていません": "The name has not changed",
    "大文字／小文字だけが異なる名前です": "The name differs only in letter case",
    "同名項目が存在します": "An item with this name already exists",
    "再解析ポイントは再帰しません: {p0}": "Reparse points are not traversed: {p0}",
    "項目を確認できません: {p0}: {p1}": "Cannot check item: {p0}: {p1}",
    "移動先フォルダが存在しません": "Destination folder does not exist",
    "移動先へ書き込めません": "Cannot write to the destination",
    "移動先の名前が無効です": "Invalid destination name",
    "コピー元と移動先が同じです": "Source and destination are the same",
    "フォルダ自身の子階層へコピー／移動できません": "Cannot copy or move a folder into its own subfolder",
    "同名項目が移動先に存在します": "An item with this name exists at the destination",
    "統合先に同名の子項目があります": "The merge destination contains a child with the same name",
    "子項目の衝突を確認できません: {p0}: {p1}": "Cannot check child conflicts: {p0}: {p1}",
    "フォルダ統合の衝突を確認できません: {p0}: {p1}": "Cannot check folder merge conflicts: {p0}: {p1}",
    "事前確認に失敗しました: {p0}": "Preflight check failed: {p0}",
    "操作がキャンセルされました": "Operation cancelled",
    "ファイル操作の終了を待機中です: {p0}": "Waiting for file operation to finish: {p0}",
    "NivisViewerの未完了一時ファイルは通常のファイル操作対象にできません。": "Incomplete NivisViewer temporary files cannot be used in normal file operations.",
    "対象が見つかりません": "Item not found",
    "再解析ポイントはファイル操作の再帰対象にしません": "Reparse points are not traversed during file operations",
    "未対応のファイル操作です": "Unsupported file operation",
    "大文字／小文字だけの名前変更をスキップしました": "Skipped a case-only rename",
    "同じ名前の項目が存在します": "An item with the same name exists",
    "コピー／移動先がフォルダではありません": "The copy/move destination is not a folder",
    "衝突しない名前を生成できません": "Could not generate a non-conflicting name",
    "コピー元とコピー先が同じです": "Copy source and destination are the same",
    "同名項目があるためスキップしました": "Skipped because an item with the same name exists",
    "ごみ箱へ移動できません": "Cannot move to the Recycle Bin",
    "操作前に元項目が変更されました": "The source item changed before the operation",
    "ごみ箱への移動: 成功{p0}件、失敗{p1}件": "Recycle Bin operation: {p0} succeeded, {p1} failed",
    "作成先がフォルダではありません": "The creation destination is not a folder",
    "stagingの完成を確認できません": "Could not verify staged data",
    "親フォルダの同一性を確認できません": "Could not verify the parent folder.",
    "一時項目の同一性を確認できません": "Could not verify the temporary item.",
    "コピー先の同一性を確認できないため、処理を中止しました": "Stopped because the destination could not be verified.",
    "publish後の事後条件を満たしていません": "Post-publication validation failed",
    "キャンセル後にstagingを回収できません": "Could not remove staged data after cancellation",
    "publishに失敗し、stagingも回収できません: {p0}": "Publication failed and staged data could not be removed: {p0}",
    "置換後のbackup artifactを回収できません": "Could not remove the backup artifact after replacement",
    "置換publish後の事後条件を満たしていません": "Post-replacement publication validation failed",
    "backup復元に失敗しました: {p0}": "Could not restore backup: {p0}",
    "backup復元後の事後条件を満たしていません": "Validation failed after restoring backup",
    "置換publishに失敗し、backupを復元できません: {p0}": "Replacement publication failed and backup could not be restored: {p0}",
    "置換に失敗し、stagingも回収できません: {p0}": "Replacement failed and staged data could not be removed: {p0}",
    "再解析ポイントはコピーできません": "Cannot copy reparse points",
    "再解析ポイントはマージできません": "Cannot merge reparse points",
    "フォルダの一部だけを処理しました": "Only part of the folder was processed",
    "フォルダを統合できませんでした": "Could not merge folders",
    "移動後の事後条件を満たしていません": "Post-move validation failed",
    "移動先は完成しましたが、キャンセルにより元項目を残しました": "The destination is complete; the source was retained after cancellation",
    "コピーは完了しましたがコピー元を削除できませんでした: {p0}": "Copy completed, but the source could not be deleted: {p0}",
    "コピーは完了しましたがコピー元が残っています": "Copy completed, but the source remains",
    "移動先の完成を確認できません": "Could not verify the completed destination",
    "置換後の事後条件を満たしていません": "Post-replacement validation failed",
    "置換は完了しましたがコピー元を削除できませんでした: {p0}": "Replacement completed, but the source could not be deleted: {p0}",
    "置換は完了しましたがコピー元が残っています": "Replacement completed, but the source remains",
    "置換先の完成を確認できません": "Could not verify the replacement destination",
    "移動先は完成しましたが、元項目が残っています": "The destination is complete, but the source remains",
    "移動後のファイル状態を確認できません": "Could not verify file state after the move",
    "名前:": "Name:",
    "種類:": "Type:",
    "場所:": "Location:",
    "サイズ:": "Size:",
    "更新日時:": "Modified:",
    "フォルダー": "Folder",
    "{p0:,} バイト": "{p0:,} bytes",
    "画像を開けません: {p0}": "Cannot open image: {p0}",
    "フォルダが見つかりません: {p0}": "Folder not found: {p0}",
    "フォルダを読み込めません: {p0}": "Cannot read folder: {p0}",
    "画像を読み込めません: {p0}": "Cannot load image: {p0}",
    "書庫が見つかりません: {p0}": "Archive not found: {p0}",
    "ZIP/CBZとして開けません: {p0}": "Cannot open as ZIP/CBZ: {p0}",
    "書庫を開けません: {p0}": "Cannot open archive: {p0}",
    "書庫内の画像を読み込めません: {p0}": "Cannot load image from archive: {p0}",
    "書庫内の画像が見つかりません: {p0}": "Image not found in archive: {p0}",
    "書庫内の画像が大きすぎます。": "The image in the archive is too large.",
    "書庫内のJPEGが破損しています: {p0}": "The JPEG in the archive is corrupt: {p0}",
    "ZIP画像の読み込みを中止しました。": "ZIP image loading cancelled.",
    "書庫が変更されました。開き直してください。": "The archive has changed. Please reopen it.",
    "読み込みを中止しました。": "Loading cancelled.",
    "書庫内の画像が見つかりません。": "Image not found in archive.",
    "書庫内の画像データが不完全です。": "The image data in the archive is incomplete.",
    "JPEGを読み込めません: {p0}": "Cannot read JPEG: {p0}",
    "画像ヘッダーを読み込めません: {p0}": "Cannot read image header: {p0}",
    "PDFレンダリング機能を利用できません。": "PDF rendering is unavailable.",
    "RAR／7zの閲覧には7-Zipが必要です。設定から実行ファイルを指定してください。": "7-Zip is required to view RAR/7z archives. Choose its executable in Settings.",
    "対応していない形式です: {p0}": "Unsupported format: {p0}",
    "予期しないエラーが発生しました。詳細はローカルのログを確認してください。": "An unexpected error occurred. See the local log for details.",
    "画像が選択されていません。": "No image is selected.",
    "PDFページが範囲外です。": "PDF page is out of range.",
    "同名の項目が既に存在します。": "An item with the same name already exists.",
    "書庫": "Archives",
    "Windows連携": "Windows Integration",
    "一般": "General",
    "表示言語:": "UI language:",
    "言語の変更はNivisViewerの再起動後に反映されます。": "Language changes take effect after restarting NivisViewer.",
    "画像を登録": "Register images",
    "漫画書庫を登録": "Register comic archives",
    "PDFを登録": "Register PDF",
    "「NivisViewerで開く」を右クリックメニューへ追加": "Add “Open with NivisViewer” context action",
    "登録は「プログラムから開く」と既定アプリ候補を追加するだけで、既定アプリを強制変更しません。": "Registration only adds Open With and default-app choices. It does not force a change to your default app.",
    "Windowsへ登録": "Register with Windows",
    "登録を解除": "Unregister",
    "Windowsの既定のアプリ設定を開く": "Open Windows default-app settings",
    "アクティブなViewerを再利用": "Reuse the active Viewer",
    "常に新しいViewerを開く": "Always open a new Viewer",
    "Viewerがあれば再利用し、なければ作成": "Reuse a Viewer, or create one if needed",
    "ファイルを開く方法:": "Open files using:",
    "本を開いたときViewerWindowを一度だけ前面へ出す": "Raise Viewer once per book",
    "最後の書庫から先頭へループする": "Loop from the last archive to the first",
    "ページ表示": "Page display",
    "見開きページを中央で密着表示": "Join spread pages at the center",
    "密着表示時はページ間隔を使用しません。": "Page spacing is ignored when spread pages are joined.",
    "通常時のページ間隔:": "Normal page spacing:",
    "表紙を単独表示": "Show cover as a single page",
    "横長画像を単独表示": "Show wide images as single pages",
    "常に先頭ページから開く": "Always start at the first page",
    "前回閉じたページから再開": "Resume from the last closed page",
    "書庫・PDF・フォルダーを開く位置:": "Archive / PDF / folder opening position:",
    "右側で次へ／左側で前へ": "Right: next / Left: previous",
    "左側で次へ／右側で前へ": "Left: next / Right: previous",
    "綴じ方向に合わせる（自動）": "Follow reading direction (automatic)",
    "左右クリックのページ送り方向:": "Side-click page direction:",
    "クリックでページ移動しない": "Do not turn pages on click",
    "1ページずつ移動": "Move one page at a time",
    "現在のページ送り単位で移動": "Move by the current display unit",
    "左右クリックのページ移動量:": "Side-click page step:",
    "下部UI上のマウスホイールで1ページずつ移動する": "Bottom wheel: single-page steps",
    "Viewerメモリ": "Viewer memory",
    "ビューワーのメモリ使用量:": "Viewer memory usage:",
    "画像の拡大縮小": "Image scaling",
    "通常表示": "Normal view",
    "縮小方式:": "Downscaling:",
    "拡大方式:": "Upscaling:",
    "拡大鏡": "Magnifier",
    "自動は倍率に応じて方式を選びます。設定の適用後は、開いている画像を再読込せずに表示用フレームだけを作り直します。": "Auto selects a method based on the scale. Applying changes rebuilds display frames without reloading the open images.",
    "PDF・旧形式の先読み": "PDF and legacy-format read-ahead",
    "無効": "Disabled",
    "省メモリ": "Memory saver",
    "標準": "Standard",
    "多め": "More",
    "カスタム": "Custom",
    "先読みプリセット:": "Read-ahead preset:",
    "進行方向を優先する": "Prioritize the navigation direction",
    "カスタム設定": "Custom settings",
    " 表示単位": " display units",
    "ZIP・Folder以外 進行方向:": "Other than ZIP/folder, forward:",
    "ZIP・Folder以外 逆方向:": "Other than ZIP/folder, backward:",
    "PDF 進行方向:": "PDF, forward:",
    "PDF 逆方向:": "PDF, backward:",
    "ZIP・Folderは上のメモリ量だけで保持量を決めます。この先読み設定はPDFと旧pipeline形式だけに適用されます。\n単ページ表示では1表示単位＝1ページ、見開き表示では1表示単位＝1見開きです。": "ZIP and folder retention is controlled only by the memory limit above. These read-ahead settings apply to PDF and legacy formats.\nOne display unit is one page in single-page view or one spread in spread view.",
    "全画面UI": "Fullscreen UI",
    "全画面時にUIを隠す": "Hide UI in fullscreen",
    "全画面時にカーソルを隠す": "Hide cursor in fullscreen",
    "全画面時、画面端でUIを表示": "Reveal UI at screen edges",
    "上端の反応範囲:": "Top-edge trigger:",
    "下端の反応範囲:": "Bottom-edge trigger:",
    "自動的に隠すまで:": "Auto-hide delay:",
    "外部書庫バックエンド": "External archive backend",
    "自動（Windowsの関連付けを優先）": "Automatic (prefer Windows file associations)",
    "使用するバックエンド:": "Backend:",
    "空欄の場合は自動検出": "Leave blank for automatic detection",
    "参照…": "Browse…",
    "実行ファイル:": "Executable:",
    "自動検出へ戻す": "Use automatic detection",
    "再検出": "Detect",
    "WinRAR：未確認": "WinRAR: Not checked",
    "現在の状態:": "Current status:",
    "7-Zip実行ファイル:": "7-Zip executable:",
    "7-Zip：未確認": "7-Zip: Not checked",
    "WinRARと7-Zipは第三者ソフトウェアです。Windowsの関連付けと利用者が指定した実行ファイルだけを検証し、自動ダウンロードや自動インストールは行いません。": "WinRAR and 7-Zip are third-party software. Only Windows associations and executables you specify are checked. Nothing is downloaded or installed automatically.",
    "Browser マウスホイール": "Browser mouse wheel",
    "標準ホイール1目盛りあたりの移動量です。System / DefaultではQtとWindowsの現在の動作をそのまま使用します。": "Scroll distance per standard wheel notch. System / Default preserves the current Qt and Windows behavior.",
    "スクロール量:": "Scroll amount:",
    " 行／1目盛り": " rows per notch",
    "Customの行数:": "Custom rows:",
    "固定距離:": "Fixed distance:",
    " 論理px／1目盛り": " logical px per notch",
    "表示領域の割合:": "Viewport percentage:",
    " %／1目盛り": "% per notch",
    "既定に戻す": "Reset",
    "Smallは1行、Mediumは2行、Largeは3行を移動します。": "Small moves 1 row, Medium 2 rows, and Large 3 rows.",
    "Smallは1行、Mediumは2行、Largeは3行を移動します。表示領域の割合はファイル一覧の高さを基準にします。": "Small moves 1 row, Medium 2 rows, and Large 3 rows. Viewport percentages use the file-list height.",
    "ファイル操作": "File operations",
    "削除確認を表示せずゴミ箱へ移動": "Recycle without confirmation",
    "削除確認で「はい」を初期選択": "Default to Yes when deleting",
    "どちらの設定でも削除先はWindowsのゴミ箱です。": "Both settings still send deleted items to the Windows Recycle Bin.",
    "一覧表示": "Item list",
    "一覧プリセット:": "List preset:",
    "表示密度:": "Display density:",
    "サムネイルの並べ方:": "Thumbnail arrangement:",
    "均一": "Uniform",
    "両端揃え": "Justified",
    "左揃え": "Left aligned",
    "中央揃え": "Centered",
    "並び替え:": "Sort by:",
    "フォルダを常に先頭へ表示": "Always show folders first",
    " 件": " entries",
    "場所の履歴を保持する件数:": "Location history limit:",
    "保存しない": "Do not save",
    "検索履歴の保持件数:": "Search history limit:",
    "検索結果からViewerを開いたとき、戻るまで検索を維持": "Keep search on Viewer return",
    "密度プリセットに従う": "Follow the density preset",
    "サムネイル間隔:": "Thumbnail spacing:",
    "セル内余白:": "Cell padding:",
    "非表示": "Hidden",
    "1行": "One line",
    "2行": "Two lines",
    "ファイル名:": "Filename:",
    "画像との間隔:": "Gap from image:",
    "ファイル名上下余白:": "Filename vertical padding:",
    "項目の横間隔:": "Horizontal item gap:",
    "項目の縦間隔:": "Vertical item gap:",
    "項目内余白（全辺）:": "Item padding (all sides):",
    "画像とファイル名の間隔:": "Image-to-filename gap:",
    "ファイル名内余白（上下）:": "Filename padding (top/bottom):",
    "ファイル名の拡張子を表示": "Show filename extensions",
    "長いファイル名:": "Long filename elision:",
    "ファイル名フォントサイズ:": "Filename font size:",
    "先頭を優先（後方を省略）": "Keep the beginning; elide the end",
    "中央を省略": "Elide the middle",
    "自動（密度に合わせる）": "Automatic (follow display density)",
    "1行表示と2行表示の末尾行で使う省略方式です。先頭優先は先頭側を残し、後方に省略記号を表示します。2行表示の折り返し位置は変えません。": "Elision mode for one-line filenames and the last line in two-line mode. Keeping the beginning leaves the starting characters and an ellipsis at the end. Two-line wrapping is unchanged.",
    "ファイル名の文字サイズです。表示領域の高さも文字に合わせて変わり、画像サイズは変わりません。自動は密度ごとの既定サイズを使います。": "Filename text size. The title area's height follows the font while image size stays the same. Automatic uses the default for each display density.",
    "ファイル名の表示だけを変えます。既定では拡張子を表示します。実際の名前、検索・並び替え・開く・コピーなどの動作や、ファイル種類のアイコンは変わりません。フォルダ名と拡張子がない名前はそのままです。": "Affects filename presentation only; extensions are shown by default. It does not change actual names, search, sorting, opening or copying, or file-type icons. Folder names and names without an extension are left unchanged.",
    "隣り合う項目の間に追加する横方向の空白です。画像やファイル名の幅は変えません。0で最小間隔。": "Extra horizontal space between items. Image and filename widths stay unchanged. Use 0 for the smallest gap.",
    "ファイル名領域の下から次の行までに追加する空白です。0で最小間隔。": "Extra space below the filename region before the next row. Use 0 for the smallest gap.",
    "各項目の内側に確保する余白です。画像サイズは変えず、横幅と高さをそれぞれ値の2倍だけ増やします。": "Space inside each item. Adds twice this value to the item width and height without resizing the image.",
    "画像枠の下端とファイル名領域の間の空白です。ファイル名非表示時は使いません。": "Space between the image frame and the filename region. Unused when filenames are hidden.",
    "ファイル名領域の内側で、文字の上と下にそれぞれ追加する余白です。0で文字の行高のみ。非表示時は使いません。": "Space inside the filename region, added above and below the text. Use 0 for the text line height only. Unused when filenames are hidden.",
    "隠しファイルとフォルダを表示": "Show hidden files and folders",
    "非対応ファイルも表示": "Show unsupported files",
    "保護されたシステム項目を表示": "Show protected system items",
    "Windowsの保護されたシステム項目を表示します。操作時は注意してください。": "Shows Windows protected system items. Use caution when modifying them.",
    "サムネイル": "Thumbnails",
    "サムネイル情報": "Thumbnail information",
    "アイコンを表示": "Show icon",
    "ファイル名を表示": "Show filename",
    "サムネイル左下の小さなファイル種別アイコンを表示します。": "Show the small file type icon at the lower left of the thumbnail.",
    "サムネイルの下にファイル名を表示します。表示する行数は「ファイル名」で設定します。": "Show the filename below the thumbnail. Set the number of lines with Filename.",
    "レートを表示する": "Show ratings",
    "タグを表示する": "Show tags",
    "レート背景の不透明度:": "Rating background opacity:",
    "タグ背景の不透明度:": "Tag background opacity:",
    "タグ文字色を背景色に合わせて自動調整": "Auto-adjust tag text color",
    "文字色の切替しきい値:": "Text color switch threshold:",
    "レート・タグ表示を既定に戻す": "Reset rating/tag display to defaults",
    "サムネイルサイズ:": "Thumbnail size:",
    "画像枠の比率:": "Image frame ratio:",
    "全体表示は画像全体を枠内へ収めます。中央クロップは縦横比を保ったまま画像中央で枠を埋めます。": "Fit shows the whole image inside the frame. Center crop fills the frame from the image center while preserving its aspect ratio.",
    "Browser表示方式:": "Browser display mode:",
    "ファイル種別アイコンの大きさ": "File-type icon sizes",
    "中央・フォルダ": "Center · folders",
    "中央・それ以外": "Center · other files",
    "左下・フォルダ": "Lower-left · folders",
    "左下・それ以外": "Lower-left · other files",
    "小（75%）": "Small (75%)",
    "中（100%）": "Medium (100%)",
    "大（150%）": "Large (150%)",
    "カスタム": "Custom",
    "中（100%）は現在の表示サイズです。中央と左下、フォルダとそれ以外を個別に設定できます。": "Medium (100%) keeps the current size. Center and lower-left icons can be configured independently for folders and other files.",
    "自動（薄い黄色）": "Auto (light yellow)",
    "自動（グレー）": "Auto (gray)",
    "フォルダの代替サムネイル背景:": "Folder fallback background:",
    "ファイルの代替サムネイル背景:": "File fallback background:",
    "切り抜き:": "Crop mode:",
    "容量優先": "Smaller size",
    "自動・推奨": "Automatic (recommended)",
    "高画質": "High quality",
    "容量優先: 表示に近い解像度。自動: 高DPIと再縮小を考慮。高画質: より大きなキャッシュを使用します。": "Smaller size: near display resolution. Auto: accounts for high DPI and rescaling. High quality: uses larger cached images.",
    "生成品質:": "Generation quality:",
    "生成最大辺:": "Maximum generated edge:",
    "生成最大辺の説明": "Maximum generated edge help",
    "サムネイル生成時の長辺上限を設定します。\n表示サイズや高DPIに合わせた物理解像度を調整できます。": "Sets the long-edge limit when generating thumbnails.\nAdjusts physical resolution for the display size and high DPI.",
    "論理表示サイズと画面DPIから物理解像度を選び、複数のbucketを再利用します。\n設定変更後も互換キャッシュは再利用されます。\n完全に作り直す場合だけ「キャッシュを削除」を使用してください。": "Physical resolution is selected from logical display size and screen DPI, reusing multiple size buckets.\nCompatible cached images remain reusable after settings changes.\nUse Clear cache only when a complete rebuild is needed.",
    "保存サムネイルの圧縮品質:": "Saved thumbnail quality:",
    "保存サムネイルの圧縮品質の説明": "Saved thumbnail quality help",
    "保存サムネイルの圧縮品質です（1～100）。\n高いほど画質は上がりますが、ファイルサイズも大きくなります。": "Saved thumbnail quality (1–100).\nHigher values improve quality but also increase file size.",
    "保存サムネイルの圧縮品質は1～100（既定値60）です。\n高いほど画質は上がりますが、ファイルサイズも大きくなります。WebP非対応時はPNG（可逆圧縮）で保存します。\n新しく生成するサムネイルに適用され、既存キャッシュは順次更新されます。": "Saved thumbnail quality ranges from 1 to 100 (default 60).\nHigher values improve quality but also increase file size. If WebP is unavailable, thumbnails use lossless PNG.\nThe setting applies to newly generated thumbnails; existing cache entries are updated gradually.",
    "保存サムネイルの透明度を保持": "Keep thumbnail transparency",
    "保存サムネイルの透明度の説明": "Saved thumbnail transparency help",
    "保存時の透明度を保持するか選びます。\n既定はオフで、オンにするとアルファを保持します。": "Choose whether to keep transparency when saving.\nOff by default; turning it on preserves the alpha channel.",
    "保存サムネイルの透明度保持は既定ではオフです。\nオフ: Browserの背景色で透明部分を埋め、透明度を破棄してRGBを指定品質の非可逆WebPで保存します。\nオン: 透明度（アルファ）をそのまま保持し、RGBは指定品質で非可逆圧縮します。\nWebP非対応時はPNG（可逆圧縮）を使用します。": "Saved thumbnail transparency is off by default.\nOff: fills transparent areas with the Browser background, discards alpha and saves RGB as lossy WebP at the selected quality.\nOn: preserves the alpha channel and compresses RGB at the selected lossy quality.\nIf WebP is unavailable, lossless PNG is used.",
    "ディスクサムネイルキャッシュを使用する": "Use the disk thumbnail cache",
    "キャッシュ最大容量:": "Maximum cache size:",
    "使用しない": "Do not use",
    "30日": "30 days",
    "90日（推奨）": "90 days (recommended)",
    "180日": "180 days",
    "365日": "365 days",
    " 日": " days",
    "未使用期間の整理:": "Clean up unused entries after:",
    "カスタム日数:": "Custom days:",
    "短い期間では再生成とSSD書き込みが増える可能性があります。": "Short periods may increase thumbnail regeneration and SSD writes.",
    "キャッシュを削除": "Clear cache",
    "現在の使用量:": "Current usage:",
    "汎用ファイルプレビュー": "General file previews",
    "テキストファイルの内容をプレビューする": "Preview text file contents",
    "動画のサムネイルを表示する": "Show video thumbnails",
    "Windows Shellのみ": "Windows Shell only",
    "FFmpegのみ": "FFmpeg only",
    "動画バックエンド:": "Video backend:",
    "代表フレーム（推奨）": "Representative frame (recommended)",
    "再生時間の1/3": "One-third of the duration",
    "Windows Shellの選択": "Windows Shell choice",
    "動画フレーム:": "Video frame:",
    "FFmpeg結果までShell画像を一時表示する": "Use Shell preview while FFmpeg loads",
    "参照...": "Browse...",
    "FFmpeg：未確認": "FFmpeg: Not checked",
    "FFmpegは任意です。自動ダウンロードや自動同梱は行いません。": "FFmpeg is optional. It is not downloaded or bundled automatically.",
    "一覧で選択・中央表示のみ": "Select and center in the list only",
    "選択後に対応ファイルを開く": "Select, then open supported files",
    "Browser中央への外部ドロップ:": "External drops onto the Browser:",
    "サイドバー": "Sidebar",
    "レイアウト:": "Layout:",
    "フォルダツリー同期:": "Folder tree synchronization:",
    "現在フォルダを基準にツリーの表示ルートを絞る": "Limit tree root around current folder",
    "現在フォルダの上位階層:": "Parent levels above current folder:",
    "お気に入り上下余白:": "Favorite row vertical padding:",
    "お気に入り行間隔:": "Favorite row spacing:",
    "お気に入りアイコン:": "Favorite icon size:",
    "深いフォルダでインデントが増えすぎないよう、現在フォルダから指定した階層だけ上をツリーの表示基準にします。": "Use the specified number of levels above the current folder as the tree root to avoid excessive indentation in deep folders.",
    "Viewer画像表示領域": "Viewer image area",
    "Viewer画像表示領域でマウスジェスチャーを使用する": "Enable Viewer mouse gestures",
    "操作中に軌跡を表示する（Viewer・Browser共通）": "Show gesture trail (both views)",
    "認識最小距離:": "Minimum gesture distance:",
    "下へドラッグ (D):": "Drag down (D):",
    "上へドラッグ (U):": "Drag up (U):",
    "Browserサムネイル一覧領域": "Browser thumbnail area",
    "Browserのサムネイル一覧でフォルダージェスチャーを使用する": "Enable Browser folder gestures",
    "上：上の階層へ移動　左：前のフォルダー　右：次のフォルダー　下：フォルダーを更新": "Up: parent folder   Left: previous folder   Right: next folder   Down: refresh folder",
    "マウス追加ボタン": "Extra mouse buttons",
    "戻る / XButton1:": "Back / XButton1:",
    "進む / XButton2:": "Forward / XButton2:",
    "Windows関連付けはこの起動環境では利用できません。": "Windows file registration is unavailable in this environment.",
    "現在の実行ファイルと一致": "Matches the current executable",
    "現在の実行ファイルと不一致（移動後は再登録が必要）": "Does not match the current executable (register again after moving)",
    "登録済み: {p0}\n{p1}\n{p2}": "Registered: {p0}\n{p1}\n{p2}",
    "未登録{p0}": "Not registered{p0}",
    "登録する形式を選択してください。": "Select the file types to register.",
    "選択した形式の「プログラムから開く」候補へNivisViewerを登録しますか？": "Add NivisViewer to Open With for the selected file types?",
    "NivisViewerが作成したWindows関連付け情報を解除しますか？": "Remove the Windows file registrations created by NivisViewer?",
    "Windowsの既定のアプリ設定を開けませんでした。": "Could not open Windows default-app settings.",
    "FFmpeg実行ファイルを選択": "Choose FFmpeg executable",
    "FFmpeg executable (ffmpeg.exe);;実行ファイル (*.exe);;すべてのファイル (*.*)": "FFmpeg executable (ffmpeg.exe);;Executables (*.exe);;All files (*.*)",
    "FFmpeg：確認中…": "FFmpeg: Checking…",
    "FFmpeg：見つかりません（動画はWindows Shellを使用します）": "FFmpeg: Not found (Windows Shell will be used for videos)",
    "FFmpeg：検出済み\n{p0}": "FFmpeg: Found\n{p0}",
    "WinRAR実行ファイルを選択": "Choose WinRAR executable",
    "WinRAR executable (WinRAR.exe UnRAR.exe Rar.exe);;実行ファイル (*.exe);;すべてのファイル (*.*)": "WinRAR executable (WinRAR.exe UnRAR.exe Rar.exe);;Executables (*.exe);;All files (*.*)",
    "WinRAR：確認中…": "WinRAR: Checking…",
    "\nWindows関連付けから検出": "\nDetected from Windows file associations",
    "WinRAR：検出済み{p0}\n{p1}{p2}": "WinRAR: Found{p0}\n{p1}{p2}",
    "WinRAR：見つかりません{p0}": "WinRAR: Not found{p0}",
    "7-Zip実行ファイルを選択": "Choose 7-Zip executable",
    "7-Zip executable (7z.exe 7zz.exe);;実行ファイル (*.exe);;すべてのファイル (*.*)": "7-Zip executable (7z.exe 7zz.exe);;Executables (*.exe);;All files (*.*)",
    "7-Zip：確認中…": "7-Zip: Checking…",
    "7-Zip：検出済み\n{p0}{p1}": "7-Zip: Found\n{p0}{p1}",
    "7-Zip：見つかりません{p0}": "7-Zip: Not found{p0}",
    "サムネイルキャッシュを削除": "Clear thumbnail cache",
    "保存済みのサムネイルキャッシュを削除しますか？": "Delete the saved thumbnail cache?",
    "削除処理を要求しました。": "Cache deletion requested.",
    "未実行": "Not run",
    "{p0} / {p1}件（今回 +{p2}）": "{p0} / {p1} entries (+{p2} this time)",
    "最後の整理: {p0}": "Last cleanup: {p0}",
    "取得できません": "Unavailable",
    "取得中…": "Retrieving…",
    "設定を保存できません": "Cannot save settings",
    "設定ファイルへ保存できませんでした。\n{p0}": "Could not save the settings file.\n{p0}",
    "実行ファイルではありません: {p0}": "Not an executable: {p0}",
    "7-Zipが見つかりません": "7-Zip not found",
    "7-Zipの情報取得コマンドを確認できませんでした": "Could not verify the 7-Zip information command",
    "本": "Books",
    "単一インスタンス用サーバーを開始できません: {p0}": "Cannot start single-instance server: {p0}",
    "前回開いていた項目が見つかりません": "The previously opened item was not found",
    "前回開いていた項目へ現在アクセスできません": "The previously opened item is currently inaccessible",
    "前回開いていた項目を確認できません": "Cannot check the previously opened item",
    "前回開いていた項目を復元できません": "Cannot restore the previously opened item",
    "NivisViewerの未完了一時ファイルは開けません": "Incomplete NivisViewer temporary files cannot be opened",
    "Windowsの関連付け機能を利用できません": "Windows file associations are unavailable",
    "関連付けアプリを起動できませんでした (Shell error {p0})": "Could not open the associated app (Shell error {p0})",
    "Windowsのアプリ選択画面を利用できません": "The Windows app chooser is unavailable",
    "アプリ選択画面を開けませんでした (HRESULT {p0})": "Could not open the app chooser (HRESULT {p0})",
    "Windows Explorerを利用できません": "Windows Explorer is unavailable",
    "Explorerを開けませんでした (error {p0})": "Could not open Explorer (error {p0})",
    "テキストを読み込めません: {p0}": "Cannot read text: {p0}",
    "テキストプレビューを描画できません": "Cannot render text preview",
    "サムネイルを生成できませんでした": "Could not generate thumbnail",
    "画像を表示できません。": "Cannot display image.",
    "画像を開いてください": "Open an image to begin",
    "画像を開けませんでした": "Could not open image",
    "読み込み中…": "Loading…",
    "画像の表示準備に失敗しました。": "Could not prepare the image for display.",
    "読み込みエラー\nPage {p0}": "Loading error\nPage {p0}",
    "読み込み中...\nPage {p0}": "Loading...\nPage {p0}",
    "ページ名で絞り込み": "Filter by page name",
    "ページ一覧": "Page list",
    "再読み込み": "Reload",
    "現在の表示をPNG保存": "Save current view as PNG",
    "現在画像のパスをコピー": "Copy current image path",
    "現在画像をコピー": "Copy current image",
    "現在の表示をコピー": "Copy current view",
    "ページ情報": "Page information",
    "現在の場所を開く": "Open current location",
    "終了": "Exit",
    "起動時に前回の本を開く": "Reopen the last book on startup",
    "サブフォルダも読み込む": "Include subfolders",
    "逆順で読む": "Read in reverse order",
    "終端で隣の本へ移動": "Open the adjacent book at the end",
    "最近開いたもの": "Recent files",
    "単ページ表示": "Single-page view",
    "見開き表示": "Spread view",
    "左綴じ": "Left binding",
    "右綴じ": "Right binding",
    "横長画像を左右分割": "Split wide images into left/right pages",
    "ウィンドウに合わせる": "Fit to window",
    "ウィンドウに合わせる（拡大しない）": "Fit to window (no upscaling)",
    "幅に合わせる": "Fit to width",
    "高さに合わせる": "Fit to height",
    "原寸表示": "Actual size",
    "リサンプリング（通常表示）": "Resampling (normal view)",
    "縮小": "Zoom out",
    "拡大": "Zoom in",
    "リサンプリング（拡大鏡）": "Resampling (magnifier)",
    "横位置": "Horizontal alignment",
    "左寄せ": "Left",
    "中央": "Center",
    "右寄せ": "Right",
    "全画面": "Fullscreen",
    "左に回転": "Rotate left",
    "右に回転": "Rotate right",
    "回転を解除": "Reset rotation",
    "拡大鏡の切り替え": "Toggle magnifier",
    "拡大鏡の設定": "Magnifier settings",
    "部分拡大倍率": "Loupe magnification",
    "{p0:g}倍": "{p0:g}×",
    "スライドショー": "Slideshow",
    "開始/停止": "Start / Stop",
    "間隔を設定": "Set interval",
    "画像間の余白": "Image spacing",
    "背景色": "Background color",
    "サムネイルサイズ": "Thumbnail size",
    "明るさ": "Brightness",
    "コントラスト": "Contrast",
    "ガンマ": "Gamma",
    "画像補正をリセット": "Reset image adjustments",
    "表示履歴を戻る": "Back in viewing history",
    "表示履歴を進む": "Forward in viewing history",
    "次ページ": "Next page",
    "前ページ": "Previous page",
    "1ページ進む": "Next single page",
    "1ページ戻る": "Previous single page",
    "次の本": "Next book",
    "前の本": "Previous book",
    "ページ指定": "Go to page",
    "先頭": "First",
    "最後": "Last",
    "ヘルプ": "Help",
    "ファイル操作（Browser）": "File operations (Browser)",
    "ファイル操作（Viewer）": "File operations (Viewer)",
    "Deleteキーの動作:": "Delete key action:",
    "1枚表示時のみ削除": "Delete only when one image is shown",
    "1枚表示＋見開き時はソート順の前方側を削除": "Delete one image; in spreads delete the earlier sorted image",
    "1枚表示＋見開き時はソート順の後方側を削除": "Delete one image; in spreads delete the later sorted image",
    "1枚表示＋見開き時はマウスカーソルがある画像を削除": "Delete one image; in spreads delete the image under the cursor",
    "PDF内のページなので削除キーは無効になっています": "Delete is disabled for pages inside a PDF.",
    "書庫ファイルなので削除キーは無効になっています": "Delete is disabled for pages inside an archive.",
    "アプリの更新": "App updates",
    "更新を確認": "Check for updates",
    "GitHubページを開く": "Open GitHub page",
    "リリースページを開く": "Open release page",
    "更新を確認しています…": "Checking for updates…",
    "更新を確認できませんでした。ネットワーク接続を確認して再試行してください。": "Could not check for updates. Check your connection and try again.",
    "更新を確認できませんでした。リリース情報が不正です。": "Could not check for updates. The release information is invalid.",
    "新しいバージョン {p0} が公開されています。": "Version {p0} is available.",
    "現在のバージョンは最新版です（{p0}）。": "You have the latest version ({p0}).",
    "インストール済みのバージョン（{p0}）は公開版より新しいです。": "The installed version ({p0}) is newer than the public release.",
    "ページを開けませんでした。": "Could not open the page.",
    "ショートカット一覧": "Keyboard shortcuts",
    "画像/書庫 ({p0});;すべてのファイル (*.*)": "Images / Archives ({p0});;All files (*.*)",
    "画像、ZIP/CBZ、またはフォルダを開く": "Open an image, ZIP/CBZ, or folder",
    "フォルダを開く": "Open folder",
    "PDFを読み込んでいます…": "Loading PDF…",
    "書庫を読み込んでいます…": "Loading archive…",
    "画像なし": "No images",
    "対応画像が見つかりませんでした。": "No supported images found.",
    "表示可能な画像がありません": "No viewable images found",
    "書庫を開けません": "Cannot open archive",
    "履歴なし": "No history",
    "履歴をクリア": "Clear history",
    "読み込みエラー: {p0}": "Loading error: {p0}",
    "ページ: {p0} / {p1}": "Page: {p0} / {p1}",
    "パス: {p0}": "Path: {p0}",
    "サイズ: {p0}": "Size: {p0}",
    "解像度: {p0}": "Resolution: {p0}",
    "表示モード: {p0}": "View mode: {p0}",
    "綴じ方向: {p0}": "Binding: {p0}",
    "画像補正: 明るさ {p0:.2f} / コントラスト {p1:.2f} / ガンマ {p2:.2f}": "Image adjustments: Brightness {p0:.2f} / Contrast {p1:.2f} / Gamma {p2:.2f}",
    "場所を確認しています…": "Checking location…",
    "現在アクセスできません": "Currently inaccessible",
    "確認できません": "Cannot verify",
    "PNG画像 (*.png)": "PNG image (*.png)",
    "保存エラー": "Save error",
    "現在の表示を保存できませんでした。": "Could not save the current view.",
    "ピクセル:": "Pixels:",
    "倍率:": "Magnification:",
    "値:": "Value:",
    "1.5倍": "1.5×",
    "2倍": "2×",
    "3倍": "3×",
    "4倍": "4×",
    "拡大鏡の倍率": "Magnifier zoom",
    "倍": "×",
    "移動できる書庫がありません": "No adjacent archive available",
    "前の書庫はありません": "No previous archive",
    "次の書庫はありません": "No next archive",
    "前": "previous",
    "次": "next",
    "{p0}の本を検索中…": "Searching for the {p0} book…",
    "現在ページをブックマーク": "Bookmark current page",
    "現在ページのブックマークを解除": "Remove current page bookmark",
    "次のブックマーク": "Next bookmark",
    "前のブックマーク": "Previous bookmark",
    "ブックマークなし": "No bookmarks",
    "この本のブックマークをクリア": "Clear bookmarks for this book",
    "Raster Viewer runtimeは要求を受け付けられません。": "The raster Viewer runtime cannot accept requests.",
    "Raster Viewer runtimeを初期化できません。": "Cannot initialize the raster Viewer runtime.",
    "画像ソースを利用できません。": "Image source is unavailable.",
    "パスをコピー": "Copy path",
    "画像をコピー": "Copy image",
    "表示をコピー": "Copy view",
    "場所を開く": "Open location",
    "全画面切替": "Toggle fullscreen",
    "Right: 次ページ": "Right: Next page",
    "Left: 前ページ": "Left: Previous page",
    "Alt+Left / Alt+Right: 表示履歴を戻る / 進む": "Alt+Left / Alt+Right: Back / Forward in viewing history",
    "Space / PageDown: 下スクロールまたは次ページ": "Space / PageDown: Scroll down or next page",
    "Backspace / PageUp: 上スクロールまたは前ページ": "Backspace / PageUp: Scroll up or previous page",
    "Shift+Right: 1ページ進む": "Shift+Right: Next single page",
    "Shift+Left: 1ページ戻る": "Shift+Left: Previous single page",
    "矢印キー: 拡大・原寸表示では画像の移動を優先（Shiftで大きく移動）": "Arrow keys: Pan first when zoomed or at actual size (Shift for larger steps)",
    "Home / End: 先頭 / 最後": "Home / End: First / Last",
    "G: ページ指定": "G: Go to page",
    "D: 単ページ / 見開き切替": "D: Toggle single-page / spread view",
    "Shift+R: 左綴じ / 右綴じ切替": "Shift+R: Toggle left / right binding",
    "F: 全画面切替": "F: Toggle fullscreen",
    "Esc: 拡大鏡・ジェスチャー解除（なければ全画面解除）": "Esc: Cancel magnifier or gesture; otherwise exit fullscreen",
    "Viewerを閉じるキー: {p0}": "Close Viewer key: {p0}",
    "未設定": "Unassigned",
    "Viewerを閉じるキー:": "Close Viewer key:",
    "割り当てなし": "Unassigned",
    "このキーは既存のViewerショートカットと重複しています: {p0}": "This key conflicts with an existing Viewer shortcut: {p0}",
    "Viewerを閉じるキーは1つのキー組み合わせで指定してください": "Specify the close Viewer key as one key combination.",
    "Escは一時状態の解除専用です。割り当てなしにするとキーでViewerを閉じません。": "Esc only cancels temporary Viewer states. With no key assigned, the Viewer is not closed by a key.",
    "Z: 拡大鏡の切り替え": "Z: Toggle magnifier",
    "+ / - / Ctrl+Wheel: ズーム": "+ / - / Ctrl+Wheel: Zoom",
    "0: ウィンドウに合わせる": "0: Fit to window",
    "S: スライドショー": "S: Slideshow",
    "B / Ctrl+B: ブックマーク切替": "B / Ctrl+B: Toggle bookmark",
    "Ctrl+PageDown / Ctrl+PageUp: 次 / 前の本": "Ctrl+PageDown / Ctrl+PageUp: Next / Previous book",
    "Ctrl+C: 現在画像をコピー": "Ctrl+C: Copy current image",
    "Ctrl+Shift+C: 現在画像のパスをコピー": "Ctrl+Shift+C: Copy current image path",
    "Ctrl+Alt+C: 現在の表示をコピー": "Ctrl+Alt+C: Copy current view",
    "Ctrl+I: ページ情報": "Ctrl+I: Page information",
    "Double Click: 全画面切替": "Double-click: Toggle fullscreen",
    "ドロップした項目はNivisViewerで表示できません": "NivisViewer cannot display the dropped item",
    "{p0}件を開けませんでした": "Could not open {p0} items",
    "画像が読み込まれていません": "No image loaded",
    "スライドショー間隔": "Slideshow interval",
    "秒数:": "Seconds:",
    "ページ番号:": "Page number:",
    "名前を入力してください": "Enter a name",
    "「.」と「..」は使用できません": "“.” and “..” cannot be used",
    "名前の末尾に空白またはピリオドは使用できません": "Names cannot end with a space or period",
    "名前に < > : \" / \\ | ? * は使用できません": "Names cannot contain < > : \" / \\ | ? *",
    "名前に制御文字は使用できません": "Names cannot contain control characters",
    "Windowsの予約名「{p0}」は使用できません": "“{p0}” is a reserved Windows name",
    "名前が長すぎます": "The name is too long",
    "Windowsでのみ利用できます。": "Available on Windows only.",
    "漫画・画像ビューア": "Comic and image viewer",
    "NivisViewerで開く": "Open with NivisViewer",
    "Windowsのごみ箱APIを利用できません": "Windows Recycle Bin API is unavailable",
    "ごみ箱への移動がキャンセルされました": "Moving to the Recycle Bin was cancelled",
    "ごみ箱APIエラー: {p0}": "Recycle Bin API error: {p0}",
    "ごみ箱への移動後も元の項目が残っています": "The original item still exists after moving to the Recycle Bin",
    "WinRARの公式コンソールCLIが見つかりません: {p0}": "Official WinRAR console CLI not found: {p0}",
    "WinRARの公式コンソールCLIが見つかりません": "Official WinRAR console CLI not found",
    "WinRAR公式CLIのバージョンを確認できませんでした": "Could not verify the official WinRAR CLI version",
    "画像decoderが結果を返しませんでした。": "The image decoder returned no result.",
    "{p0} Viewer workerを開始できませんでした。": "Could not start the {p0} Viewer worker.",
    "QPixmapを作成できませんでした。": "Could not create QPixmap.",
    "読み取り専用プロファイル": "Read-only profile",
    "設定、履歴、サムネイルキャッシュ、ログを保存できません。\n使用中のプロファイル: {p0}": "Settings, history, thumbnail cache and logs cannot be saved.\nCurrent profile: {p0}",
    "JPEG XLは利用できません。このPython環境のpillow-jxl-pluginが未導入、または読み込めません。": "JPEG XL is unavailable. pillow-jxl-plugin is missing or could not be loaded in this Python environment.",
}

# The authoritative sort catalog composes these source labels at import time.
# Translate its display strings at the UI boundary; never its key/order IDs.
ENGLISH.update({
    '適用すると選択項目のファイル名が変わります。チェックは全項目に付ける、空欄は全項目から外す、－は混在した状態を保ちます。': 'Apply renames the selected items. Checked adds the tag to all, empty removes it from all, and a dash preserves mixed membership.',
    'チェックは全項目に付ける、空欄は外す、－は混在を保ちます。右クリックは開いたまま変更、閉じると適用、Escで取り消します。': 'Checked adds to all, empty removes, and a dash preserves mixed membership. Right-click keeps the menu open; closing applies; Esc cancels.',
    'すべて外す': 'Uncheck all',
    'ファイル名の未登録タグを登録…': 'Register unknown tags from filenames…',
})
ENGLISH.update({
    f"{label}（{order}）": f"{ENGLISH[label]} ({ENGLISH[order]})"
    for label in ("種類", "名前", "レート", "作成日時", "アクセス日時", "更新日時", "サイズ")
    for order in ("昇順", "降順")
})

ENGLISH.update({
    '左下アイコン：左端から': 'Lower-left icon: from left edge',
    'ファイル種別アイコン': 'File type icons',
    '左下アイコン：下端から': 'Lower-left icon: from bottom edge',
    '自動（既定の位置）': 'Auto (default position)',
    'サムネイル枠の端から、見えるアイコンまでの距離です。\n画面倍率に応じて拡大されます。自動では従来の位置を保ちます。': 'Distance from the thumbnail frame edge to the visible icon.\nScales with display scaling. Auto preserves the original position.',
    'ドライブを選択': 'Select a drive',
})

ENGLISH.update({
    "サムネイル生成・選択表示": "Thumbnail Generation and Selection Display",
    "表示範囲のみ": "Visible items only",
    "画面数を指定": "Specify screen count",
    "無制限（現在の一覧全体）": "Unlimited (current listing)",
    " 画面分": " screens",
    "サムネイルの先読み範囲:": "Thumbnail prefetch range:",
    "サムネイルの先読み範囲の説明": "About thumbnail prefetch range",
    "表示中の項目を優先し、スクロール停止後に画面外のサムネイルを指定範囲まで作ります。": (
        "Prioritize visible items, then generate offscreen thumbnails within the selected range after scrolling stops."
    ),
    (
        "表示中のサムネイルを優先して作ります。スクロールが止まると、選んだ範囲の未作成サムネイルを順に作ります。\n"
        "「表示範囲のみ」は画面外を先読みしません。「画面数を指定」は現在位置の前後に指定した画面数、"
        "「無制限」は現在の一覧全体が対象です。メモリとディスクの上限はどの設定でも守ります。"
    ): (
        "Visible thumbnails are generated first. After scrolling stops, missing thumbnails in the selected range are generated in turn.\n"
        "Visible items only does not prefetch offscreen items. Specify screen count covers the chosen number of screens before and after the current position; Unlimited covers the entire current listing. Memory and disk limits apply in every mode."
    ),
    (
        "画面内を最優先し、停止後に前後の指定画面数を生成します。"
        "無制限でも待機ジョブ・メモリ・ディスクの上限は維持します。"
        "画像・フォルダ・書庫・PDFが対象です。"
    ): (
        "Prioritize visible items, then generate the specified screens before "
        "and after scrolling stops. Unlimited mode still obeys pending-job, "
        "memory, and disk limits. Applies to images, folders, archives, and PDFs."
    ),
    "ファイル名の選択色の不透明度:": "Filename selection color opacity:",
    "ファイル名にかかる選択色の不透明度。0%で透明、100%で不透明です。": (
        "Opacity of the selection color behind filenames. 0% is transparent; "
        "100% is opaque."
    ),
    "選択帯（外枠）の太さ:": "Selection frame width:",
    "サムネイルとファイル名を囲む選択枠の太さ。画面倍率に追従します。": (
        "Width of the frame around the thumbnail and filename. Follows display scaling."
    ),
    "選択色を変更": "Change selection color",
    "システムの選択色を使う": "Use system selection color",
    "選択色:": "Selection color:",
    "大量の操作を元に戻す": "Undo a large operation",
    (
        "{count}項目を元に戻します。\n"
        "操作後に変更された項目はスキップされる場合があります。"
        "処理をキャンセルすると一部だけ元に戻ることがあります。\n"
        "続行しますか？"
    ): (
        "Undo {count} items.\nItems changed since the operation may be skipped. "
        "Cancelling can leave the batch partially undone.\nContinue?"
    ),
    "選択中のファイル名の文字色を自動調整する": (
        "Auto-adjust selected filename color"
    ),
    "選択枠の角を丸くする": "Round selection frame corners",
})

ENGLISH_DISAMBIGUATED = {
    ("縮小", "resampling"): "Downscaling",
    ("拡大", "resampling"): "Upscaling",
    ("移動", "navigation"): "Go",
}

ENGLISH.update({
    '1（推奨）': '1 (recommended)',
    '1': '1',
    '2': '2',
    '画像の同時読み込み数:': 'Concurrent image loads:',
    'ZIPの次ページ展開を並列処理する（推奨）': 'Parallel ZIP page extraction (recommended)',
    '同時読み込み数は画像フォルダとZIPに適用します。ZIPの並列展開は最大1ページ分です。読み込み数を増やすと、ページを戻す操作が遅くなる場合があります。変更は次にファイルを開いたときから適用します。':
        'Applies to image folders and ZIP files. ZIP extraction runs at most one page ahead. More concurrent loads can slow backward navigation. Changes apply the next time you open a file.',
})

ENGLISH.update({'AI・SVG画像': 'AI / SVG images', 'AI画像の読み込みを有効にする（再起動後に反映）': 'Enable AI image loading (restart required)', 'SVG画像の読み込みを有効にする（再起動後に反映）': 'Enable SVG image loading (restart required)', 'PDF互換で保存されたAIの先頭ページだけを表示します。非互換AIはIllustratorで「PDF互換ファイルを作成」を有効にして再保存してください。編集データや全アートボードを再現する機能ではありません。': 'Displays only the first page of PDF-compatible AI files. For other AI files, save again in Illustrator with Create PDF Compatible File enabled. Editing data and all artboards are not reproduced.', '外部参照を含まない静止画SVGを表示します。外部ファイル参照・アニメーション・一部の効果は非対応です。フォントや描画結果が元のアプリと異なる場合があります。': 'Displays static SVG files without external references. External files, animation and some effects are unsupported. Fonts and rendering may differ from the original application.'})
ENGLISH_ADDITIONS = {
    'ZipPlaの表紙補助ファイルを利用する': 'Use ZipPla cover files',
    'フォルダの表紙の自動選択:': 'Automatic folder cover selection:',
    '画像優先': 'Prefer images',
    '画像と動画を同等に扱う': 'Treat images and videos equally',
    '動画優先': 'Prefer videos',
    '動画を使わない': 'Never use videos',
    '指定した表紙がある場合は常に優先します。同等に扱う場合はファイル名の自然順で選びます。': 'A manually selected cover always takes priority. Equal priority uses natural filename order.',
    'ON: ZipPlaの表紙補助ファイルを一覧から隠し、NivisViewerの表紙がない場合に使用します。OFF: ZipPlaの補助ファイルを通常の隠し画像として表示します。': 'On: hide ZipPla cover files and use them when there is no NivisViewer cover. Off: show them as ordinary hidden images.',
    '選択文字でフィルタリング': 'Filter by selected text',
    'ファイルのフルパスをコピー': 'Copy full file path',
    '{p0}項目のフルパスをコピーしました': 'Copied full paths for {p0} items',
    'Illustrator（.ai）画像の読み込みを有効にする（再起動後に反映）': 'Illustrator (.ai) images (restart)',
    'タグ文字の大きさ:': 'Tag text size:',
    'タグの最大表示文字数:': 'Maximum tag characters:',
    'タグ文字色:': 'Tag text color:',
    '自動調整をOFFにしたときの文字色。#RRGGBB形式で指定します。': 'Text color when automatic contrast is off. Enter #RRGGBB.',
    '色を選択…': 'Choose color…',
    '制限なし': 'No limit',
    'タグ文字色': 'Tag text color',
    'これを親フォルダーの表紙に設定': 'Set as parent folder cover',
    '親フォルダーの表紙に設定しました': 'Set as parent folder cover',
    '表紙を保存できませんでした': 'Could not save the folder cover',
    '表紙設定を削除': 'Remove folder cover setting',
    '表紙設定を削除しました': 'Removed the folder cover setting',
    '表紙設定を削除できませんでした': 'Could not remove the folder cover setting',
    '"{p0}"をコピー': 'Copy "{p0}"',
    '"{p0}"でフィルタリング': 'Filter by "{p0}"',
}
ENGLISH.update(ENGLISH_ADDITIONS)

ENGLISH.update({'PDF互換で保存されたAIに対応しています。非互換または破損したAIは表示できません。': 'PDF-compatible AI files are supported. Incompatible or damaged AI files cannot be displayed.', '外部参照を含まない静止画SVGに対応しています。': 'Only static SVG files without external references are supported.'})

# Labels and errors added by the tag, sidebar, and asynchronous file workflows.
ENGLISH_RECENT_ADDITIONS = {
    '画像のコピーに失敗しました: {p0}': 'Could not copy image: {p0}',
    'タブ文字の上余白:': 'Tab label top padding:',
    'タブ文字の下余白:': 'Tab label bottom padding:',
    'タブ文字の左余白:': 'Tab label left padding:',
    'タブ文字の右余白:': 'Tab label right padding:',
    '検索欄へ移動': 'Focus search field',
    '直前のファイル操作を元に戻す': 'Undo last file operation',
    '自動（必要量と空きメモリに追従）': 'Automatic (adjust to demand and available memory)',
    'ファイル内の未登録タグをすべて外す': 'Remove all unregistered tags from files',
    'タグ文字列の管理': 'Manage tag strings',
    '表示名の変更ではファイル名は変わりません。ここで文字列を削除すると、その文字列が残るファイルは未登録タグになります。物理変換は未登録タグ画面から行えます。': 'Changing the display name does not rename files. If you remove a string here, files that still contain it will have an unregistered tag. You can convert those files from the unregistered tags screen.',
    '文字列を追加': 'Add string',
    '標準文字列にする': 'Set as canonical string',
    'タグ文字列を追加': 'Add tag string',
    'ファイル名で使用するタグ文字列:': 'Tag strings used in file names:',
    'タグ文字列を削除': 'Remove tag string',
    '「{p0}」が残っているファイルは未登録タグになります。削除しますか？': 'Files that still contain “{p0}” will have an unregistered tag. Remove this string?',
    'フォルダ内の未登録タグ': 'Unregistered tags in folder',
    '現在のフォルダで見つかった未登録タグを絞り込み・登録・統合・削除できます。': 'Filter, register, merge, or remove unregistered tags found in the current folder.',
    'この未登録タグで絞り込み': 'Filter by this unregistered tag',
    '新しい登録タグとして追加': 'Add as a new registered tag',
    'ファイルからこの未登録タグを削除': 'Remove this unregistered tag from files',
    '表示名は自由に変更でき、ファイル名のタグ文字列は変わりません。実タグ文字列の変更・統合は専用操作で行います。': 'You can change the display name without changing tag strings in file names. Use the dedicated commands to change or merge those strings.',
    'フォルダ内の未登録タグ…': 'Unregistered tags in folder…',
    '{p0}件…': '{p0} items…',
    'タグを追加': 'Add tag',
    '新しいタグの標準文字列:': 'Canonical string for the new tag:',
    '複数のタグを続けて変更できます。閉じると適用、Escで取り消します。': 'You can change multiple tags in sequence. Close to apply, or press Esc to cancel.',
    '{p0}  （標準）': '{p0}  (canonical)',
    'タグ文字列が空、または使用できない文字を含みます。': 'The tag string is empty or contains invalid characters.',
    'その文字列は別の登録タグで使用されています。': 'That string is used by another registered tag.',
    'その文字列はこのタグに既に登録されています。': 'That string is already registered for this tag.',
    '登録タグには最低1つのタグ文字列が必要です。': 'A registered tag needs at least one tag string.',
    '{p0}  ({p1}件)': '{p0}  ({p1} items)',
    '登録タグの対応文字列として追加（ファイル名変更なし）': 'Add as an alias of a registered tag (do not rename files)',
    '登録タグの標準文字列へ変換（ファイル名を変更）': 'Convert to the canonical string (rename files)',
    '対象ファイル名を書き換えます。同名衝突や使用中ファイルは既存の安全処理で停止します。': 'This renames the affected files. Existing safety checks stop on name conflicts or files in use.',
    '表示名': 'Display name',
    '標準タグ文字列': 'Canonical tag string',
    '対応文字列': 'Alias strings',
    'そのタグ文字列は既に使用されています。': 'That tag string is already in use.',
    '先に表示名へ有効な初期タグ文字列を入力してください。': 'Enter a valid initial tag string in the display name field first.',
    '表示名が空、長すぎる、または制御文字を含みます。': 'The display name is empty, too long, or contains control characters.',
    '同じ表示名の登録タグが重複しています。': 'Registered tags have duplicate display names.',
    '各登録タグには最低1つのタグ文字列が必要です。': 'Each registered tag needs at least one tag string.',
    'タグ文字列が不正、または別の登録タグと競合しています。': 'A tag string is invalid or conflicts with another registered tag.',
    '対象ファイル名からこのタグ文字列を削除します。': 'Remove this tag string from the affected file names.',
    'ファイル名は変更せず、同じ論理タグとして認識します。': 'Keep file names unchanged and recognize this as the same logical tag.',
    'ドライブの応答を待っています…': 'Waiting for the drive to respond…',
    '場所を確認できません': 'Could not verify the location',
    'クリップボードが変更されたため貼り付けを中止しました': 'Paste was cancelled because the clipboard changed',
    '元に戻す': 'Undo',
    '右クリックを押したままマウスを動かし、右ボタンを離すと実行します。': 'Hold the right mouse button and move the pointer, then release it to run the gesture.',
    'マウスジェスチャーの使い方': 'How to use mouse gestures',
    'BrowserのサムネイルRAMキャッシュ上限です。実際の使用量は表示範囲や空きメモリに応じて調整されます。この値はBrowserのプロバイダーキャッシュだけを対象とし、表示中の画像やViewerなどの使用量は含みません。': 'Browser thumbnail RAM cache limit. Actual use depends on the visible range and available memory. This covers only the Browser provider cache, not displayed images or Viewer memory.',
    'サムネイルのメモリ上限:': 'Thumbnail memory limit:',
    '選択色': 'Selection color',
    'Browserプロバイダーキャッシュ: {used:.0f} / {limit:.0f} MiB（{state}）': 'Browser provider cache: {used:.0f} / {limit:.0f} MiB ({state})',
    '現在のBrowserキャッシュ使用量を取得できません。': 'Could not read current Browser cache usage.',
    '設定ファイルをUTF-8として読めません。元ファイルを保護し、既定値で起動します: {p0}': 'Could not read the settings file as UTF-8. The original file is preserved and defaults will be used: {p0}',
    '設定ファイルのJSONを読み取れません。元ファイルを保護し、既定値で起動します: {p0}': 'Could not parse the settings JSON. The original file is preserved and defaults will be used: {p0}',
    '設定ファイルのJSONがオブジェクトではありません。元ファイルを保護し、既定値で起動します。': 'The settings JSON is not an object. The original file is preserved and defaults will be used.',
    '設定ファイルを読み取れません。元ファイルを保護し、既定値で起動します: {p0}': 'Could not read the settings file. The original file is preserved and defaults will be used: {p0}',
    '設定ファイルの元データを保護中のため保存していません。ファイルを確認してください。': 'Settings were not saved to protect the original data. Check the file.',
    'お気に入りタブを追加': 'Add favorites tab',
    'フォルダ{p0}': 'Folders {p0}',
    '名前を変更': 'Rename',
    'タブを削除': 'Delete tab',
    'タブの名前': 'Tab name',
    'このタブとタブ内のお気に入り登録を削除します。実際のファイルやフォルダは削除しません。': 'Delete this tab and its favorite entries. The actual files and folders will remain.',
    'メタデータ同期の確認が必要です: {p0}': 'Metadata synchronization needs attention: {p0}',
    '詳細を隠す': 'Hide details',
    '閉じる': 'Close',
    '（メタデータ同期の確認が必要です）': '(metadata synchronization needs attention)',
    '詳細を表示': 'Show details',
    '完了（メタデータ同期の確認が必要です）': 'Completed (metadata synchronization needs attention)',
    '統合先の再解析ポイントは再帰しません: {p0}': 'Destination reparse points are not traversed recursively: {p0}',
    '統合先の再解析ポイントはマージできません': 'Destination reparse points cannot be merged',
    '置換先は公開済みですが、キャンセルにより元項目を残しました': 'The replacement was published, but cancellation left the source item in place',
    'コピー中に元項目が変更されたため残しました': 'The source item changed during copying and was left in place',
    'コピー元に未確認の項目が残っています': 'Unverified items remain at the source',
    '再解析ポイントの移動は安全に確認できません': 'The reparse point move could not be verified safely',
    '元項目の同一性を確認できません': 'Could not verify the identity of the source item',
    'キャンセルにより元項目を残しました': 'Cancellation left the source item in place',
    'コピー元の項目が置き換わったため残しました': 'The source item was replaced and was left in place',
    '元フォルダが置き換わったため残しました': 'The source folder was replaced and was left in place',
    'メタデータDBが使用中のため、進捗保存を再試行します: {p0}': 'The metadata database is busy; retrying progress save: {p0}',
    '進捗の保存を保留しています。DBロック解除後に再試行してください: {p0}': 'Progress save is pending. Retry after the database lock is released: {p0}',
    'メタデータDBの形式が新しいため、より新しいNivisViewerが必要です: {p0}': 'The metadata database uses a newer format and requires a newer NivisViewer: {p0}',
    'お気に入りタブのホイール切替を循環させる': 'Wrap favorites tabs with mouse wheel',
    'OFFでは最初と最後のタブで止まります。ONでは端から反対側のタブへ移動します。': 'Off stops at the first and last tabs. On wraps from one end to the other.',
    '履歴をダブルクリックで開く': 'Open history items with a double-click',
    'OFFではシングルクリックで開きます。': 'Off opens items with a single click.',
    '「＋」ボタン全体の透明度です。0%で不透明、100%で完全に透明になります。透明でもクリックできます。': 'Opacity of the entire “+” button. 0% is opaque and 100% is fully transparent. The button remains clickable when transparent.',
    '「＋」ボタンの透明度:': '“+” button transparency:',
    'この項目を既定に戻す': 'Reset these settings to defaults',
    'サイドバー欄の設定だけを既定に戻します。タブの余白は「標準」になります。「適用」または「OK」で反映します。お気に入りの登録は削除しません。': 'Reset only the sidebar settings. Tab spacing returns to Standard. Apply or OK saves the changes. Favorite entries are not deleted.',
    'サイドバーのタブ文字まわりの余白です。「標準」は以前の標準表示、0は最小の余白です。': 'Spacing around sidebar tab labels. Standard uses the previous default appearance; 0 is the minimum spacing.',
    'お気に入りへのドラッグ＆ドロップ': 'Drag and drop to favorites',
    'お気に入りフォルダーへの既定操作:': 'Default action for favorite folders:',
    'Ctrlキーでコピー／移動を一時的に切り替える': 'Temporarily switch copy/move with Ctrl',
    'ドラッグ中にCtrlキーを押すと、設定した既定操作とは逆の操作へ\n一時的に切り替えます。': 'Hold Ctrl while dragging to temporarily use the opposite of the configured default action.',
    '移動する前に確認する': 'Confirm before moving',
    '移動確認で「はい」を初期選択': 'Preselect Yes in move confirmation',
    'サイドバーへのフォルダードロップをお気に入り追加として扱う': 'Add dropped folders to favorites',
    'ONにすると、Browser一覧や外部からサイドバーへフォルダーを\nドロップした場合、お気に入りへの追加として扱います。\n既存のお気に入りフォルダー上では、そのフォルダーへの\nコピー／移動を優先します。': 'When enabled, dropping folders from the Browser list or externally onto the sidebar adds them to favorites.\nDropping onto an existing favorite folder still performs copy/move into that folder.',
    '「{p0}」を「{p1}」へ移動します。よろしいですか？': 'Move “{p0}” to “{p1}”?',
    '{p0}項目を「{p1}」へ移動します。よろしいですか？': 'Move {p0} items to “{p1}”?',
    'JPEGの縮小読み込みに失敗し、安全な元画像サイズを確認できません。': 'Reduced JPEG decoding failed and the original image size could not be verified safely.',
    '画像が大きすぎるため、安全な縮小読み込みに失敗しました。': 'The image is too large for safe reduced-size decoding.',
}
ENGLISH.update(ENGLISH_RECENT_ADDITIONS)
ENGLISH['SVG画像の読み込みを有効にする（再起動後に反映）'] = 'SVG images (restart required)'

ENGLISH.update({'Shiftキーでサイドバーへのフォルダードロップをお気に入り追加にする': 'Shift+drop adds folders to favorites'})

ENGLISH.update({'サイドバーへのドロップではファイルやフォルダーをコピー／移動しない': 'Disable sidebar drop copy and move'})

ENGLISH.update({'コピー／移動禁止がONの場合は、既存のお気に入り行でも追加を優先します。': 'When copy/move is disabled, adding to favorites takes priority even on an existing favorite row.'})

ENGLISH.update({
    'お気に入りを編集…': 'Edit favorites…',
    'お気に入りを編集': 'Edit favorites',
    'お気に入り先が見つかりません': 'Favorite location not found',
    'Ctrl/Shiftクリックまたは空白部分のドラッグで複数選択できます。項目をドラッグすると並び替えできます。': 'Use Ctrl/Shift-click or drag across blank space to select multiple items. Drag items to reorder them.',
    '色を設定…': 'Set color…',
    '色を解除': 'Clear color',
    '区切りを追加': 'Add separator',
    '選択項目を削除': 'Remove selected',
    '区切り': 'Separator',
    '区切り名:': 'Separator label:',
    '区切り名': 'Separator label',
    '位置:': 'Position:',
    '左端': 'Left edge',
    '中央': 'Center',
    '右端': 'Right edge',
    '色アクセントの表示': 'Color accent display',
    'アイコン': 'Icon',
    '左端バー': 'Left bar',
    '背景': 'Background',
    '文字': 'Text',
    'お気に入りの色': 'Favorite color',
    '表示形式:': 'Display style:',
    '標準（文字付き）': 'Standard (with label)',
    'コンパクト（線のみ）': 'Compact (line only)',
    '適用': 'Apply',
    'お気に入りフォルダの色表示（全体）': 'Favorite folder color display (global)',
    '背景の透明度:': 'Background transparency:',
    '0%で不透明、100%で完全に透明になります。': '0% is opaque; 100% is fully transparent.',
    '区切り線の色は、区切り線を選択して「色を設定…」で変更できます。': 'Select a separator and use “Set color…” to change its color.',
})

ENGLISH.update({
    '並び順変更指定…': 'Folder sort rules…',
    'このフォルダは移動中です。完了までお待ちください。': 'This folder is being moved. Please wait until it finishes.',
    'この項目は移動中です。完了までお待ちください。': 'This item is being moved. Please wait until it finishes.',
    'このフォルダはファイル操作中です。完了までお待ちください。': 'A file operation is in progress on this folder. Please wait until it finishes.',
    'この項目はファイル操作中です。完了までお待ちください。': 'A file operation is in progress on this item. Please wait until it finishes.',
    '並び順変更指定': 'Folder sort rules',
    '指定が適用されるフォルダでは、一覧上部の並び替えは一時変更です。保存するにはこの画面で編集してください。':
        'In folders with an active rule, sorting from the list toolbar is temporary. Edit here to save a rule.',
    '並び順': 'Sort order',
    '並び指定を編集': 'Edit folder sort rule',
    '対象フォルダ:': 'Target folder:',
    '対象フォルダ': 'Target folder',
    '対象フォルダを選択': 'Select target folder',
    '対象フォルダを絶対パスで指定してください。': 'Enter an absolute path for the target folder.',
    '普段の並び順を使う': 'Use default sort order',
    '適用範囲:': 'Scope:',
    '適用範囲': 'Scope',
    'このフォルダのみ': 'This folder only',
    'このフォルダと階下': 'This folder and descendants',
    'このフォルダを除いた階下': 'Descendants only',
    'フォルダごとの並び順を指定します。指定が重なる場合は、近いフォルダの指定を優先します。お気に入りへの登録は不要です。':
        'Set sort orders for folders. When rules overlap, the closest folder takes priority. Favorites registration is not required.',
    '現在のフォルダを追加…': 'Add current folder…',
    'フォルダを選んで追加…': 'Choose folder to add…',
    '編集…': 'Edit…',
    '{p0}〈一時変更〉': '{p0} (temporary)',
    '{p0}<指定>': '{p0}<rule>',
})

ENGLISH.update({
    'ZIP・CBZの優先先読み': 'Priority prefetch for ZIP and CBZ',
    '進行方向に優先して準備する画面数:': 'Screens to prepare first in the reading direction:',
    'PDFの先読み': 'PDF prefetch',
    '進行方向:': 'Reading direction:',
    '逆方向:': 'Opposite direction:',
    '単ページでは1画面＝1ページ、見開きでは1画面＝実際の1見開きです。戻る操作では戻る方向を優先します。指定した範囲を遠方より先に準備し、その先もメモリ上限内で先読みを続けます。総保持枚数や同時読み込み数ではなく、メモリ不足時には指定分を準備できない場合があります。適用すると、開いているZIP・CBZにも反映します。':
        'One screen is one page in single-page mode or one actual spread in spread mode. Going back prioritizes the backward direction. This range is prepared before distant screens; prefetch continues beyond it within the memory limit. This is not the total cache size or concurrent read count. Insufficient memory may prevent preparing the entire range. Apply also updates the open ZIP or CBZ.',
    'この設定はPDFだけに適用します。単ページでは1画面＝1ページ、見開きでは1画面＝実際の1見開きです。\nZIP・CBZの優先範囲とは別の設定です。ZIP・フォルダーなどの総保持量はビューワーのメモリ使用量で決まります。':
        'This setting applies only to PDF. One screen is one page in single-page mode or one actual spread in spread mode.\nIt is separate from the ZIP/CBZ priority range. Total cache capacity for ZIP, folders and other image archives is set by the viewer memory limit.',
})

ENGLISH.update({'先読み設定': 'Prefetch settings',
 '逆方向に優先して準備する画面数:': 'Screens to prepare first in the opposite direction:',
 'PDFは個別に設定する': 'Use separate settings for PDF',
 'PDFの進行方向:': 'PDF reading direction:',
 'PDFの逆方向:': 'PDF opposite direction:',
 'フォルダー・ZIP／CBZ・RAR／7zに共通です。単ページでは1画面＝1ページ、見開きでは実際の1見開きです。戻る操作では進行方向と逆方向を入れ替えます。指定範囲を遠方より先に準備し、その先もメモリ上限内で先読みを続けます。メモリ使用量は総保持量、同時読み込み数は並列処理数を決めます。メモリ不足時は指定範囲をすべて準備できない場合があります。変更は開いている本にも適用します。': 'Shared '
                                                                                                                                                                                                   'by '
                                                                                                                                                                                                   'folders, '
                                                                                                                                                                                                   'ZIP/CBZ '
                                                                                                                                                                                                   'and '
                                                                                                                                                                                                   'RAR/7z. '
                                                                                                                                                                                                   'One '
                                                                                                                                                                                                   'screen '
                                                                                                                                                                                                   'is '
                                                                                                                                                                                                   'one '
                                                                                                                                                                                                   'page '
                                                                                                                                                                                                   'or '
                                                                                                                                                                                                   'one '
                                                                                                                                                                                                   'actual '
                                                                                                                                                                                                   'spread. '
                                                                                                                                                                                                   'Going '
                                                                                                                                                                                                   'back '
                                                                                                                                                                                                   'swaps '
                                                                                                                                                                                                   'the '
                                                                                                                                                                                                   'reading '
                                                                                                                                                                                                   'and '
                                                                                                                                                                                                   'opposite '
                                                                                                                                                                                                   'directions. '
                                                                                                                                                                                                   'This '
                                                                                                                                                                                                   'range '
                                                                                                                                                                                                   'is '
                                                                                                                                                                                                   'prepared '
                                                                                                                                                                                                   'before '
                                                                                                                                                                                                   'distant '
                                                                                                                                                                                                   'screens; '
                                                                                                                                                                                                   'prefetch '
                                                                                                                                                                                                   'continues '
                                                                                                                                                                                                   'within '
                                                                                                                                                                                                   'the '
                                                                                                                                                                                                   'memory '
                                                                                                                                                                                                   'limit. '
                                                                                                                                                                                                   'Memory '
                                                                                                                                                                                                   'usage '
                                                                                                                                                                                                   'controls '
                                                                                                                                                                                                   'total '
                                                                                                                                                                                                   'cache '
                                                                                                                                                                                                   'capacity; '
                                                                                                                                                                                                   'concurrent '
                                                                                                                                                                                                   'reads '
                                                                                                                                                                                                   'control '
                                                                                                                                                                                                   'parallel '
                                                                                                                                                                                                   'work. '
                                                                                                                                                                                                   'Insufficient '
                                                                                                                                                                                                   'memory '
                                                                                                                                                                                                   'may '
                                                                                                                                                                                                   'prevent '
                                                                                                                                                                                                   'preparing '
                                                                                                                                                                                                   'the '
                                                                                                                                                                                                   'entire '
                                                                                                                                                                                                   'range. '
                                                                                                                                                                                                   'Changes '
                                                                                                                                                                                                   'apply '
                                                                                                                                                                                                   'to '
                                                                                                                                                                                                   'the '
                                                                                                                                                                                                   'open '
                                                                                                                                                                                                   'book.',
 'PDFはページによって読み込みに時間がかかります。先読み範囲を広げるとCPU・メモリの使用量が増えるため、初期設定では控えめにしています。': 'Some PDF pages take '
                                                                          'longer to load. A wider '
                                                                          'prefetch range uses '
                                                                          'more CPU and memory, so '
                                                                          'the defaults are '
                                                                          'conservative.',
 '個別設定ONでは指定範囲だけを先読みします（初期値は進行方向1画面・逆方向0画面、両方0で無効）。OFFでは上の共通優先範囲に従い、その先もメモリ上限内で少量ずつ準備します。PDFの読み込み中は新しい操作への応答が遅れる場合があります。': 'Separate '
                                                                                                                           'settings '
                                                                                                                           'ON: '
                                                                                                                           'prefetch '
                                                                                                                           'only '
                                                                                                                           'this '
                                                                                                                           'range '
                                                                                                                           '(defaults: '
                                                                                                                           '1 '
                                                                                                                           'screen '
                                                                                                                           'in '
                                                                                                                           'the '
                                                                                                                           'reading '
                                                                                                                           'direction, '
                                                                                                                           '0 '
                                                                                                                           'in '
                                                                                                                           'the '
                                                                                                                           'opposite; '
                                                                                                                           'both '
                                                                                                                           '0 '
                                                                                                                           'disables '
                                                                                                                           'prefetch). '
                                                                                                                           'OFF: '
                                                                                                                           'follow '
                                                                                                                           'the '
                                                                                                                           'shared '
                                                                                                                           'priority '
                                                                                                                           'range '
                                                                                                                           'above, '
                                                                                                                           'then '
                                                                                                                           'prepare '
                                                                                                                           'distant '
                                                                                                                           'screens '
                                                                                                                           'a '
                                                                                                                           'little '
                                                                                                                           'at '
                                                                                                                           'a '
                                                                                                                           'time '
                                                                                                                           'within '
                                                                                                                           'the '
                                                                                                                           'memory '
                                                                                                                           'limit. '
                                                                                                                           'Loading '
                                                                                                                           'a '
                                                                                                                           'PDF '
                                                                                                                           'page '
                                                                                                                           'can '
                                                                                                                           'delay '
                                                                                                                           'responses '
                                                                                                                           'to '
                                                                                                                           'new '
                                                                                                                           'input.'})

ENGLISH.update({
    '一覧とサイドバーの操作': (
        'List and sidebar controls'
    ),
    'サイドバーからフォルダーを開いたら、一覧の先頭を選択する': (
        'Sidebar folders: select first list item'
    ),
    '一覧へキーボード操作を移し、表示中の最初の項目を選択します。OFFではサイドバーでの操作を続けます。読み込み中に操作先や選択を変更した場合は、その操作を優先します。': (
        'Move keyboard control to the list and select its first displayed item. When '
        'disabled, continue using the sidebar. Changes to focus or selection while loading '
        'take priority.'
    ),
    'Shift＋左右キーでサイドバーと一覧の操作を切り替える': (
        'Shift+Left/Right: switch sidebar/list'
    ),
    'Shift＋左でサイドバー、Shift＋右で一覧へ移ります。各領域の現在項目は保持します。文字の編集中は文字選択を優先します。OFFでは既存のキー操作に戻ります。': (
        'Shift+Left moves to the sidebar; Shift+Right moves to the list. Keep the current '
        'item in each area. Text selection takes priority while editing. When disabled, '
        'keep the existing key behavior.'
    ),
})

ENGLISH.update({
    '読み込みの並列化を試す': 'Try parallel loading',
    '見開きの左右を同時に読み込む（試行）': 'Load both spread pages together (trial)',
    '先読み中は現在画面の読み込みを1つ追加する（試行）': 'Extra read for current view (trial)',
    '画像フォルダーとZIP／CBZで試します。CPU・メモリの使用量が増える場合があります。同時読み込み数が1でも追加の読み込みを使い、フォルダー・ZIPの画面処理を全Viewerで最大3つに制限します。空き容量が不足すると追加しません。変更は次に本を開いたときに反映します。初期設定は両方OFFです。': 'Try these options with image folders and ZIP/CBZ. They may use more CPU and memory. Additional reads are allowed even with one concurrent read selected; folder and ZIP view processing is limited to three across all Viewer windows. No extra work is added when memory is insufficient. Changes take effect when opening the next book. Both options are off by default.',
})

ENGLISH.update({
    '検索窓上のホイールで検索履歴をたどる': 'Use wheel over search box for history',
    '最古から始めるとき、履歴をたどる向きも反転する': 'Reverse direction when starting oldest',
    'OFFでは最初だけ最古を選び、その後は下で古い履歴、上で新しい履歴へ移動します。ONでは下で新しい履歴、上で古い履歴へ移動し、最新からさらに下で検索を解除します。': 'Off: select the oldest first, then down for older and up for newer entries. On: down for newer and up for older entries; down past the newest clears the search.',
    'Shift＋上ホイールで最古の検索履歴へ移動する': 'Shift + wheel up: oldest search',
    '検索窓上のホイールで最古の履歴から検索する': 'Start search wheel at oldest entry',
    '下ホイールで最新から古い検索履歴へ進みます。上ホイールで新しい履歴へ戻り、最新の先で検索を解除します。未検索時の上ホイールは何もしません。履歴は削除しません。': 'Wheel down moves from newest to older searches. Wheel up returns to newer searches and clears the search above the newest entry. Wheel up does nothing when no search is active. History is kept.',
    '検索履歴のホイール操作が有効なとき、Shift＋上ホイールで最古の履歴へ直接移動します。': 'When search history wheel navigation is enabled, Shift + wheel up jumps directly to the oldest entry.',
    '検索していない状態からホイールで履歴を選ぶとき、最古の履歴から始めます。': 'When starting wheel history navigation without an active search, begin at the oldest entry.',
})

ENGLISH.update({
    '並列読み込み': 'Parallel loading',
    '見開きの左右を同時に読み込む': 'Load both spread pages together',
    '先読みで通常枠が埋まったら、現在画面用に1枠追加する': 'Extra current slot when prefetch is busy',
    '全Viewer共通の画像処理上限:': 'Shared Viewer image-processing limit:',
    '3枠': '3 slots',
    '4枠': '4 slots',
    '対象は画像フォルダーとZIP／CBZです。左右並列と現在画面用の追加枠は既定ONです。通常の同時読み込み数1／2に対し、共通上限3／4は左右の補助処理と追加枠を含む全Viewerの画像処理数です。Browser・ページ一覧・PDF・ZIPの先行展開を含む全処理数ではありません。追加枠は先読みで通常枠が埋まった場合だけ使い、メモリ不足や空き枠がない場合は通常処理へ戻します。両チェックの変更は次の本から、共通上限は適用後すぐに反映します。上限を下げても処理中の仕事は終了まで保持します。複数Viewerの設定が異なる場合は小さい上限を使います。': 'For image folders and ZIP/CBZ. Both spread parallel loading and the extra current-view slot are on by default. The normal concurrent reads setting selects 1 or 2 lanes; the shared 3 or 4 slot limit includes spread helpers and the extra lane across Viewer windows. It is not a limit on all app work: Browser, page lists, PDF and ZIP read-ahead are separate. The extra slot is used only when prefetch fills the normal lanes. Without spare memory or slots, regular processing is used. Checkbox changes apply to the next book; the shared limit applies immediately. Reducing it lets running work finish. Different Viewer preferences use the smaller limit.',
})

ENGLISH.update({
    '直近の先読みも左右並列にする': 'Parallel nearby spread prefetch',
    '現在画面の準備後、優先範囲の見開きを並列で先読みします。左右並列がONのときに使い、現在画面用に全Viewer共通で4枠なら2枠、3枠なら1枠を残します。現在画面用の追加枠は先読みに貸しません。変更は次に本を開いたときから反映します。': 'After the current view is ready, prefetch priority spreads in parallel when spread parallel loading is enabled. Across Viewer windows, reserve two slots for current work with a four-slot limit, or one with three slots. Never lend the extra current-view lane to prefetch. Changes apply to the next book.',
})

ENGLISH.update({
    '現在画面の余力を残す（A）': 'Keep room for current view (A)',
    '先読みの処理枠:': 'Prefetch allocation:',
})

ENGLISH.update({
    '先読み中の現在画面を追加枠で読み込む': 'Extra current slots during prefetch',
    '通常4枠＋現在画面2枠（B）': '4 + 2 current (B)',
    '通常の共有画像処理上限:': 'Normal shared image limit:',
    '画像フォルダーとZIP／CBZの処理枠を設定します。': 'Processing slots for image folders and ZIP/CBZ.',
    '保持画像と準備中の予約に使う量です。変更は開いている本にも反映します。並列数や優先画面数を増やしても予算は解除しません。自動ではシステムの空きメモリに応じて調整します。': 'Budget for retained images and in-flight reservations. Changes apply to open books. More parallel work or priority screens does not remove the budget. Auto adjusts to available system memory.',
    'B：通常4枠を先読みに使い、開始できない現在画面だけ全Viewer共通で最大2枠を一時追加します（合計最大6）。背景には追加枠を使いません。': 'B: use four normal slots for prefetch, plus at most two temporary current-only slots shared by all Viewers when current work cannot start (six total). Background cannot use the temporary slots.',
    'B：通常上限3または現在画面の追加OFFでは、一時追加を使いません。選択値は保持します。': 'B: with normal limit 3 or extra current slots off, temporary slots are disabled. Saved selections are retained.',
    'A：左右並列と直近の左右並列が両方ONなら、通常上限4では現在画面用に2枠、3では1枠を残します。現在画面の追加枠は先読みに貸しません。': 'A: with spread and nearby spread parallel loading both on, reserve two current slots at normal limit 4, or one at limit 3. The extra current lane is not lent to prefetch.',
    '通常1／2は親の処理枠、左右並列は片側の補助、共有上限3／4は全Viewerの通常画像処理数です。ZIP先行展開は別の最大1処理です。Browser・ページ一覧・PDFを含む全thread数ではありません。': 'Normal 1/2 selects parent lanes; spread parallel loading adds a helper for one side. Shared 3/4 caps normal Viewer image work. ZIP read-ahead is a separate single operation. This is not a cap on all threads, Browser, page lists or PDF.',
    'メモリ不足では追加しません。チェック・通常1／2・配分方式・ZIP先行展開は次の本から、通常共有上限は即時です。Aや上限3のViewerが混在する場合はBの一時追加を止めます。処理中の枠はnative終了まで保持します。': 'No extra work is added without sufficient memory. Checkboxes, normal lanes, allocation mode and ZIP read-ahead apply to the next book; the normal shared limit applies immediately. A or limit-3 Viewers disable temporary B slots. Running slots remain owned until native work ends.',
    'フォルダー・ZIP／CBZ・RAR／7zに共通です。単ページでは1画面＝1ページ、見開きでは実際の1見開きです。戻る操作では進行方向と逆方向を入れ替えます。指定範囲を遠方より先に準備し、その先もメモリ上限内で先読みを続けます。ここで指定する画面数は準備の優先範囲です。総保持数や同時処理数ではありません。保持量はメモリ、処理数は並列読み込みの設定に従います。メモリ不足時は指定範囲をすべて準備できない場合があります。変更は開いている本にも適用します。': 'For folders, ZIP/CBZ and RAR/7z. One screen is one page in single mode, or one actual spread. Reversal swaps forward/backward priority. The priority range is prepared before distant work, then prefetch continues within the memory budget. These screen counts are priority ranges, not total retention or concurrent work. Memory sets retention; parallel loading sets concurrency. Insufficient memory may prevent preparing the whole range. Applies to open books.',
})


ENGLISH.update({'負荷に合わせて自動調整': 'Adjust to load automatically',
 '自動調整の最大同時処理数:': 'Maximum concurrent image jobs in Auto:',
 '全Viewer共通で、現在画面の追加枠を含む上限です。CPU負荷・空きメモリ・同程度の画像の処理時間を見て増減します。未キャッシュの表示待ち中は新しい先読みを止めます。変更は次の本から反映します。': 'Shared '
                                                                                                       'across '
                                                                                                       'Viewers, '
                                                                                                       'including '
                                                                                                       'extra '
                                                                                                       'current-display '
                                                                                                       'slots. '
                                                                                                       'Adjusts '
                                                                                                       'using '
                                                                                                       'CPU '
                                                                                                       'load, '
                                                                                                       'available '
                                                                                                       'memory '
                                                                                                       'and '
                                                                                                       'processing '
                                                                                                       'time '
                                                                                                       'for '
                                                                                                       'similar '
                                                                                                       'images. '
                                                                                                       'New '
                                                                                                       'prefetch '
                                                                                                       'pauses '
                                                                                                       'while '
                                                                                                       'an '
                                                                                                       'uncached '
                                                                                                       'display '
                                                                                                       'is '
                                                                                                       'pending. '
                                                                                                       'Applies '
                                                                                                       'to '
                                                                                                       'the '
                                                                                                       'next '
                                                                                                       'book.',
 '自動：現在画面を優先し、CPU・メモリに余裕があるときに先読みを少しずつ増やします。表示待ちや処理時間の悪化では減らします。最大値は表示用の追加2枠を含みます。固定方式のViewerが混在すると、その固定上限を優先します。': 'Auto: '
                                                                                                                    'prioritize '
                                                                                                                    'the '
                                                                                                                    'current '
                                                                                                                    'display '
                                                                                                                    'and '
                                                                                                                    'gradually '
                                                                                                                    'increase '
                                                                                                                    'prefetch '
                                                                                                                    'with '
                                                                                                                    'CPU '
                                                                                                                    'and '
                                                                                                                    'memory '
                                                                                                                    'headroom. '
                                                                                                                    'Reduce '
                                                                                                                    'during '
                                                                                                                    'display '
                                                                                                                    'waits '
                                                                                                                    'or '
                                                                                                                    'slower '
                                                                                                                    'processing. '
                                                                                                                    'The '
                                                                                                                    'maximum '
                                                                                                                    'includes '
                                                                                                                    'two '
                                                                                                                    'extra '
                                                                                                                    'current-display '
                                                                                                                    'slots. '
                                                                                                                    'Mixed '
                                                                                                                    'fixed-mode '
                                                                                                                    'Viewers '
                                                                                                                    'impose '
                                                                                                                    'their '
                                                                                                                    'stricter '
                                                                                                                    'cap.',
 '自動の最大値・配分方式は次の本から反映します。現在画面の追加OFFでは追加枠を使いません。Viewerメモリの設定も守り、元画像の展開用メモリを見積もって先読みを制限します。実行中の処理は終了まで枠を保持します。PDF・RAR／7z・Browser・ページ一覧は自動拡張しません。': 'Auto '
                                                                                                                                                 'maximum '
                                                                                                                                                 'and '
                                                                                                                                                 'allocation '
                                                                                                                                                 'mode '
                                                                                                                                                 'apply '
                                                                                                                                                 'to '
                                                                                                                                                 'the '
                                                                                                                                                 'next '
                                                                                                                                                 'book. '
                                                                                                                                                 'Extra '
                                                                                                                                                 'slots '
                                                                                                                                                 'require '
                                                                                                                                                 'the '
                                                                                                                                                 'extra-current '
                                                                                                                                                 'option. '
                                                                                                                                                 'Viewer '
                                                                                                                                                 'memory '
                                                                                                                                                 'limits '
                                                                                                                                                 'still '
                                                                                                                                                 'apply; '
                                                                                                                                                 'estimated '
                                                                                                                                                 'full-image '
                                                                                                                                                 'decoder '
                                                                                                                                                 'scratch '
                                                                                                                                                 'also '
                                                                                                                                                 'limits '
                                                                                                                                                 'prefetch. '
                                                                                                                                                 'Running '
                                                                                                                                                 'jobs '
                                                                                                                                                 'retain '
                                                                                                                                                 'slots '
                                                                                                                                                 'until '
                                                                                                                                                 'completion. '
                                                                                                                                                 'Auto '
                                                                                                                                                 'does '
                                                                                                                                                 'not '
                                                                                                                                                 'expand '
                                                                                                                                                 'PDF, '
                                                                                                                                                 'RAR/7z, '
                                                                                                                                                 'Browser '
                                                                                                                                                 'or '
                                                                                                                                                 'page-list '
                                                                                                                                                 'work.',
 '現在画面の準備後、優先範囲の見開きを左右並列で先読みします。枠の配分は下の設定に従います。左右並列OFFでは使いません。変更は次の本から反映します。': 'After the current display is '
                                                                               'ready, prefetch nearby '
                                                                               'spreads with both sides in '
                                                                               'parallel. Slot allocation '
                                                                               'follows the setting below. '
                                                                               'Requires spread parallel '
                                                                               'loading. Applies to the next '
                                                                               'book.'})

ENGLISH.update({'完成サムネイルと描画用画像の共有メモリ上限です。表示範囲を外れても保持し、自動は生成済み画像の量と空きメモリに追従します。Viewerや生成中の作業領域は含みません。': 'Shared memory limit for completed thumbnails and display images. Images remain resident outside the viewport. Auto follows completed-image usage and available memory. Viewer and generation working buffers are excluded.'})
ENGLISH.update({
    '保存容量に上限を設定する': 'Limit saved cache capacity',
    'オフの場合、保存容量の上限はありません。RAMの上限とは別の設定です。': 'When off, saved cache capacity is unlimited. This setting is separate from the RAM limit.',
})

ENGLISH.update({
    '正方形に近い画像を単独表示': 'Show nearly square images as single pages',
    '正方形の許容差:': 'Square tolerance:',
    '長辺に対する縦横の差です。10%なら短辺が長辺の90%以上の画像を単独表示します。0%は正方形だけが対象です。': 'Difference between width and height relative to the longer side. At 10%, images whose shorter side is at least 90% of the longer side are shown alone. At 0%, only exact squares qualify.',
})

ENGLISH.update({'アニメーションのコマ保持上限:': 'Animation frame memory limit:', 'アニメーションGIF／WebP／PNGの1枚あたり、展開したコマを保持する上限です。全コマがこの量を超える画像は、少し先のコマだけを保持し、1周ごとに展開し直します（メモリは減り、CPU負荷は増えます）。次に開いた画像から反映します。': 'Upper limit for decoded frames kept per animated GIF / WebP / PNG. When all frames would exceed it, only the next few frames are kept and frames are decoded again on each loop (less memory, more CPU). Applies to images opened afterwards.'})

ENGLISH.update({'ルーペ内でもアニメーションを再生する（メモリ大）': 'Play animations inside the magnifier (uses a lot of memory)', 'ルーペの中でもアニメーションGIF／WebP／PNGを再生します。拡大後の画像を全コマ分あらかじめ作ってから表示するため、画質とカーソル移動の滑らかさは静止画のルーペと同じです。ただし「拡大後の1コマ分×コマ数」のメモリと、コマ数に比例した準備時間が必要です（例: 画面に約1000×1000で表示している画像を2倍で見ると1コマ約16MB、40コマで約640MB）。メモリ使用量が大きく、多くの人には不要なため既定ではOFFです。準備中や「ルーペ用アニメーションのメモリ上限」を超える場合は1コマ目を表示します。': 'Plays animated GIF / WebP / PNG inside the magnifier too. A magnified copy of every frame is prepared before playback, so quality and cursor movement match the magnifier for still images. This needs "magnified frame size x frame count" memory and preparation time proportional to the frame count (for example, an image shown at about 1000x1000 on screen and viewed at 2x takes about 16 MB per frame, about 640 MB for 40 frames). It is off by default because of this memory use and because most users do not need it. While preparing, or when the estimate exceeds the magnifier animation memory limit, the magnifier shows the first frame.', 'ルーペ用アニメーションのメモリ上限:': 'Magnifier animation memory limit:', 'ルーペでアニメーションを再生するときに、拡大済みのコマを保持してよい量の上限です（画像1枚あたり）。これを超える画像は、ルーペ内では1コマ目を表示します。': 'Upper limit of magnified frames kept per image when the magnifier plays an animation. Images above this limit show the first frame inside the magnifier.'})
ENGLISH.update({'メモリ上限のため、ルーペ内のアニメーションは1コマ目で停止中（必要 約{p0} MiB／上限 {p1} MiB）': 'Magnifier animation stopped at the first frame: memory limit reached (needs about {p0} MiB / limit {p1} MiB)'})

ENGLISH.update({
    "画像フィルター": "Image filters",
    "プリセット": "Preset",
    "この本だけ": "This book only",
    "アプリ終了まで": "Until the app closes",
    "手動適用の期間": "Keep manual filter",
    "新規登録": "Save new",
    "選択中を更新": "Update preset",
    "彩度": "Saturation",
    "入力黒点": "Input black point",
    "入力白点": "Input white point",
    "色温度": "Color temperature",
    "リセット": "Reset",
    "{p0}をリセット": "Reset {p0}",
    "数字枠": "Number slot",
    "割り当て": "Assign",
    "枠を解除": "Clear slot",
    "元画像": "Original",
    "押している間だけ補正前の画像を表示": "Hold to show the original image",
    "補正を解除": "Clear filter",
    "すべてリセット": "Reset all",
    "プリセット名": "Preset name",
    "未選択": "None selected",
    "フォルダーの画像フィルター": "Folder image filter",
    "フォルダーの画像フィルター…": "Folder image filter…",
    "現在のフォルダの画像フィルター…": "Current folder image filter…",
    "フォルダ別画像フィルターの管理…": "Manage folder image filters…",
    "フォルダ別画像フィルターの管理": "Manage folder image filters",
    "割り当てを追加…": "Add assignment…",
    "割り当てを一括変更…": "Change selected assignments…",
    "割り当てを一括変更": "Change selected assignments",
    "割り当てを削除": "Remove assignments",
    "個別の指定を消して親フォルダの設定を引き継ぎます。": "Remove folder overrides and inherit the parent folder's settings.",
    "フォルダごとの適用範囲を保持": "Keep each folder's scope",
    "見つからないプリセット": "Missing preset",
    "このフォルダには既に画像フィルターの指定があります。": "This folder already has an image filter assignment.",
    "自動適用しない": "No automatic filter",
    "親の設定を引き継ぐ": "Inherit from parent folder",
    "サブフォルダーを含める": "Include subfolders",
    "従来の画像補正": "Previous image adjustments",
    "画像フィルターを解除しました": "Image filter cleared",
    "画像フィルター: {p0}": "Image filter: {p0}",
    "1～9＋Fで画像フィルターを適用し、0＋Fで解除します。キーの順序はどちらでも使えます。": "Press 1–9 + F to apply a preset or 0 + F to clear it. Either key can be held first.",
})

ENGLISH.update({
    "右ドラッグで範囲選択（両方オフで無効）": "Right-drag to select a range (turn both options off to disable)",
    "対象が変わったか確認できません。更新して選び直してください。": "The item changed or could not be verified. Refresh and select it again.",
    "ネットワーク上の項目は対象外です。保存場所を確認してください。": "Network locations are unsupported. Check the file location.",
    "固定ドライブ内の項目のみ対応します。保存場所を確認してください。": "Only items on local fixed drives are supported. Check the location.",
    "使用中です。対象を開いているアプリを閉じてください。": "In use. Close the app using this item.",
    "アクセスが拒否されました。アクセス権を確認してください。": "Access denied. Check your permissions.",
    "移動を確認できません。元の場所とごみ箱を確認してください。": "Move unconfirmed. Check the original location and Recycle Bin.",
    "保存場所とごみ箱の設定・空き容量を確認してください。": "Check the location, Recycle Bin settings and free space."
})
