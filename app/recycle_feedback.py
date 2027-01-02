"""Short, non-destructive guidance shared by the operation panel and windows."""
import re

from .i18n import tr


def changed_source() -> str:
    return tr('対象が変わったか確認できません。更新して選び直してください。')


def shell_failure(exc: OSError) -> str:
    reason = str(exc)
    match = re.search(r"HRESULT (0x[0-9A-Fa-f]{8})", reason)
    code = match.group(1) if match else getattr(exc, "winerror", None)
    value = int(code, 16) if match else code
    if reason == "recycle_network":
        message = tr('ネットワーク上の項目は対象外です。保存場所を確認してください。')
    elif reason == "recycle_not_supported":
        message = tr('固定ドライブ内の項目のみ対応します。保存場所を確認してください。')
    elif reason in {"source_changed", "source_changed_or_unsupported"} or value in (2, 3, 0x80070002, 0x80070003):
        message = changed_source()
    elif reason == "recycle_not_confirmed":
        message = tr('移動を確認できません。元の場所とごみ箱を確認してください。')
    elif value in (32, 33, 0x80070020, 0x80070021):
        message = tr('使用中です。対象を開いているアプリを閉じてください。')
    elif value in (5, 0x80070005) or isinstance(exc, PermissionError):
        message = tr('アクセスが拒否されました。アクセス権を確認してください。')
    else:
        message = tr('保存場所とごみ箱の設定・空き容量を確認してください。')
    return f"{message} ({code})" if code is not None else message


def recycle_summary(result) -> str:
    failures = [item for item in result.failures if item.error_code != "cancelled"]
    cancelled = result.cancelled or len(failures) != len(result.failures)
    counts = tr('ごみ箱への移動: 成功{p0}件、失敗{p1}件',
                p0=len(result.successes), p1=len(failures))
    if cancelled:
        counts += " " + tr('キャンセルしました')
    reasons = dict.fromkeys(item.error_message for item in failures if item.error_message)
    if any(not item.source_removed for item in result.successes):
        reasons[tr('移動を確認できません。元の場所とごみ箱を確認してください。')] = None
    return " ".join([counts, *list(reasons)[:2]])
