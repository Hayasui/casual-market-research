"""Report presentation only; never change research observations or coverage."""
from __future__ import annotations
import html
from pathlib import Path

STYLE = (Path(__file__).resolve().parents[1] / "assets/report.css").read_text(encoding="utf-8-sig")
E = lambda value: html.escape(str(value), quote=True)
LABELS = {"downloads": "下载量", "revenue": "收入", "product": "产品", "category": "品类", "unknown": "未说明",
          "US": "美国", "GB": "英国", "DE": "德国", "FR": "法国", "CA": "加拿大", "AU": "澳大利亚",
          "IT": "意大利", "ES": "西班牙",
          "app_store": "App Store", "google_play": "Google Play",
          "android_unspecified": "Android（商店未明确）", "ios": "App Store", "android": "Android（商店未明确）",
          "iap_net": "内购净收入（按来源定义）", "iap_gross": "内购流水（按来源定义）",
          "provider_reported": "来源未细分定义"}

def label(value):
    return LABELS.get(value, str(value)) if value is not None else "未说明"


def members_text(scope, field):
    if not scope:
        return "未说明"
    values = scope.get(field, [])
    members = "、".join(label(v) for v in values)
    title = scope.get("label")
    if title:
        separators = str.maketrans(dict.fromkeys("+＋/／、,，", " "))
        if title.translate(separators).split() == members.translate(separators).split():
            return title
    return f"{title}（{members}）" if title and title != scope.get("id") else members or title or "未说明"


def short_number(value):
    for scale, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if abs(value) >= scale:
            return f"{value / scale:,.2f}".rstrip("0").rstrip(".") + suffix
    return f"{value:,.2f}".rstrip("0").rstrip(".")
