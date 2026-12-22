# -*- coding: utf-8 -*-
"""Self-contained HTML report for reclamation block results (pure Python, no network)."""
import datetime
from html import escape

LABELS = {
    "en": {
        "title": "Reclamation monitoring summary", "generated": "Generated", "inputs": "Inputs and criteria",
        "overview": "Overview", "blocks": "Blocks", "area": "Total area (ha)", "reliable": "Blocks with reliable data",
        "met": "Area meeting target (reliable blocks)", "status": "Combined status", "n": "Blocks", "ha": "Area (ha)",
        "priority": "Follow-up priority", "cohorts": "By planting year", "year": "Planting year", "unknown": "Unknown",
        "mean": "Mean index", "cover": "Cover %", "meets": "Meets target %", "high": "High priority",
        "detail": "Block details", "id": "Block", "base": "Baseline", "curr": "Monitoring", "delta": "Change",
        "score": "Score", "category": "Category", "note": "Note", "lowcov": "Low-cover ha",
        "disclaimer": "Disclaimer", "truncated": "Table truncated to the first {n} blocks (full data in the layer/CSV).",
    },
    "id": {
        "title": "Ringkasan pemantauan reklamasi", "generated": "Dibuat", "inputs": "Masukan dan kriteria",
        "overview": "Ikhtisar", "blocks": "Jumlah blok", "area": "Total luas (ha)", "reliable": "Blok dengan data andal",
        "met": "Luas memenuhi target (blok andal)", "status": "Status gabungan", "n": "Blok", "ha": "Luas (ha)",
        "priority": "Prioritas tindak lanjut", "cohorts": "Menurut tahun tanam", "year": "Tahun tanam",
        "unknown": "Tidak diketahui", "mean": "Rerata indeks", "cover": "Tutupan %", "meets": "Memenuhi target %",
        "high": "Prioritas tinggi", "detail": "Rincian blok", "id": "Blok", "base": "Baseline", "curr": "Monitoring",
        "delta": "Perubahan", "score": "Skor", "category": "Kategori", "note": "Catatan", "lowcov": "Ha tutupan rendah",
        "disclaimer": "Penafian", "truncated": "Tabel dipotong pada {n} blok pertama (data lengkap di layer/CSV).",
    },
}
DISCLAIMERS = {
    "en": "Screening statistics from remote sensing and user-entered data based on user-defined thresholds. "
          "They support, but do not replace, field verification or formal regulatory evaluation.",
    "id": "Statistik penapisan dari penginderaan jauh dan data masukan pengguna berdasarkan ambang yang ditentukan "
          "pengguna. Hasil ini mendukung, tetapi tidak menggantikan, verifikasi lapangan atau evaluasi resmi.",
}
MAX_ROWS = 3000
CSS = """
:root{--bg:#fff;--fg:#1f2d27;--mut:#5d6d65;--line:#d6dfda;--head:#eef3f0;--acc:#2d6657}
@media (prefers-color-scheme:dark){:root{--bg:#171c1a;--fg:#e4ebe7;--mut:#9aaaa2;--line:#33403a;--head:#202824;--acc:#7cc2ad}}
body{font:14px/1.5 system-ui,Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--fg);margin:0;padding:24px;max-width:1100px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:26px 0 8px;color:var(--acc)}
.mut{color:var(--mut)}table{border-collapse:collapse;width:100%;margin:6px 0}
th,td{border-bottom:1px solid var(--line);padding:5px 8px;text-align:left;vertical-align:top}
th{background:var(--head)}td.num{text-align:right;font-variant-numeric:tabular-nums}
.wrap{overflow-x:auto}.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}
"""


def _f(v, nd=2):
    return "" if v is None else ("{:.%df}" % nd).format(v)


def _table(headers, rows, num_cols=()):
    h = "".join("<th>{}</th>".format(escape(str(x))) for x in headers)
    body = []
    for r in rows:
        tds = []
        for i, cell in enumerate(r):
            cls = ' class="num"' if i in num_cols else ""
            tds.append("<td{}>{}</td>".format(cls, cell if isinstance(cell, _Raw) else escape(str(cell))))
        body.append("<tr>{}</tr>".format("".join(tds)))
    return '<div class="wrap"><table><tr>{}</tr>{}</table></div>'.format(h, "".join(body))


class _Raw(str):
    """Marker for already-escaped HTML fragments."""


def build_html_report(title, meta, summary, cohorts, rows, status_colors=None, lang="en"):
    """Return the report as an HTML string.

    meta: ordered dict/list of (label, value) shown under 'Inputs and criteria'.
    summary: output of classification.summarize.
    cohorts: output of classification.summarize_cohorts (may be empty).
    rows: dicts with id, area_ha, base_mean, curr_mean, gm_delta, gm_status, gm_priority,
          optional sc_final, sc_category, gm_lowcov_ha, note.
    """
    L = LABELS.get(lang, LABELS["en"])
    colors = status_colors or {}
    items = list(meta.items()) if hasattr(meta, "items") else list(meta)
    out = ["<!DOCTYPE html><html lang='{}'><head><meta charset='utf-8'>"
           "<meta name='viewport' content='width=device-width,initial-scale=1'><title>{}</title><style>{}</style></head><body>"
           .format(escape(lang), escape(title), CSS)]
    out.append("<h1>{}</h1><div class='mut'>{}: {}</div>".format(
        escape(title), L["generated"], datetime.datetime.now().strftime("%Y-%m-%d %H:%M")))
    out.append("<h2>{}</h2>".format(L["inputs"]))
    out.append(_table(["", ""], [(k, v) for k, v in items]))
    out.append("<h2>{}</h2>".format(L["overview"]))
    ov = [(L["blocks"], summary["blocks"]), (L["area"], _f(summary["area_ha"])),
          (L["reliable"], "{} ({} ha)".format(summary["reliable_blocks"], _f(summary["reliable_ha"])))]
    if summary.get("target_met_pct_area") is not None:
        ov.append((L["met"], "{} ha = {}%".format(_f(summary["target_met_ha"]), _f(summary["target_met_pct_area"], 1))))
    out.append(_table(["", ""], ov))
    out.append("<h2>{}</h2>".format(L["status"]))
    srows = []
    for st, v in summary["by_status"].items():
        if v["n"]:
            sw = _Raw("<span class='sw' style='background:{}'></span>{}".format(
                escape(colors.get(st, "#999")), escape(st)))
            srows.append((sw, v["n"], _f(v["ha"])))
    out.append(_table([L["status"], L["n"], L["ha"]], srows, num_cols=(1, 2)))
    out.append("<h2>{}</h2>".format(L["priority"]))
    out.append(_table([L["priority"], L["n"], L["ha"]],
                      [(k, v["n"], _f(v["ha"])) for k, v in summary["by_priority"].items()], num_cols=(1, 2)))
    if cohorts:
        out.append("<h2>{}</h2>".format(L["cohorts"]))
        crow = [(L["unknown"] if c["cohort"] is None else int(c["cohort"]), c["blocks"], _f(c["area_ha"]),
                 _f(c["curr_mean"], 3), _f(c["curr_cov"], 1), _f(c["meets_target_pct_area"], 1), c["high_priority"])
                for c in cohorts]
        out.append(_table([L["year"], L["n"], L["ha"], L["mean"], L["cover"], L["meets"], L["high"]],
                          crow, num_cols=(1, 2, 3, 4, 5, 6)))
    has_score = any(r.get("sc_final") is not None for r in rows)
    out.append("<h2>{}</h2>".format(L["detail"]))
    headers = [L["id"], L["ha"], L["base"], L["curr"], L["delta"], L["lowcov"], L["status"], L["priority"]]
    if has_score:
        headers += [L["score"], L["category"]]
    headers.append(L["note"])
    order = {"High": 0, "Medium": 1, "Review": 2, "Monitor": 3, "OK": 4}
    srt = sorted(rows, key=lambda r: (order.get(r.get("gm_priority"), 9), str(r.get("id"))))
    drows = []
    for r in srt[:MAX_ROWS]:
        row = [r.get("id"), _f(r.get("area_ha")), _f(r.get("base_mean"), 3), _f(r.get("curr_mean"), 3),
               _f(r.get("gm_delta"), 3), _f(r.get("gm_lowcov_ha")), r.get("gm_status") or "", r.get("gm_priority") or ""]
        if has_score:
            row += [_f(r.get("sc_final"), 1), r.get("sc_category") or ""]
        row.append(r.get("note") or "")
        drows.append(row)
    out.append(_table(headers, drows, num_cols=(1, 2, 3, 4, 5)))
    if len(srt) > MAX_ROWS:
        out.append("<p class='mut'>{}</p>".format(escape(L["truncated"].format(n=MAX_ROWS))))
    out.append("<h2>{}</h2><p class='mut'>{}</p></body></html>".format(L["disclaimer"], escape(DISCLAIMERS.get(lang, DISCLAIMERS["en"]))))
    return "".join(out)
