#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""توحيد قواميس المصطلحات الطبية — المرحلة 2 من خطة التوحيد.

يقرأ اللقطات الآمنة ترخيصيًا من data/sources/**، يطبّع المصطلح (أحرف صغيرة +
إزالة المسافات الزائدة)، يفلتر المدخلات الأطول من 120 حرفًا، يزيل المكرر
بالمصطلح الموحّد (الأولوية لترتيب MANIFEST — الأول يفوز)، ثم يبني
data/medical_terms.db بجدول terms(term, normalized, lang, source, definition)
ويولّد تقرير CSV + JSON في reports/ يوثّق الجرد والقرارات والتحقق الحسابي.

الاستخدام:
    python scripts/unify_dictionaries.py [--sources-dir DIR] [--db FILE]
                                         [--reports-dir DIR] [--report-date YYYY-MM-DD]
"""
import argparse
import csv
import io
import json
import os
import re
import sqlite3
import sys
from datetime import date

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_TERM_LEN = 120
WS = re.compile(r"\s+")
AR_CHAR = re.compile(r"[\u0600-\u06FF]")
EN_CHAR = re.compile(r"[A-Za-z]")

# ─── المصادر المدرجة (الترتيب = أولوية إزالة المكرر: الأول يفوز) ───
MANIFEST = [
    {
        "id": "amg_final", "repo": "arabic-medical-glossary",
        "path": "arabic-medical-glossary/final_medical_glossary.json",
        "format": "JSON", "license": "MIT",
        "parser": "glossary_final",
        "origin_sha": "71fc185c8651e740b3aec86851e2304efc742561",
    },
    {
        "id": "suite_medical", "repo": "omni-medical-suite",
        "path": "omni-medical-suite/medical_dictionary.json",
        "format": "JSON", "license": "MIT",
        "parser": "suite_medical",
        "origin_sha": "85495c2f8f19",
    },
    {
        "id": "suite_ortho", "repo": "omni-medical-suite",
        "path": "omni-medical-suite/ortho_lexicon.json",
        "format": "JSON", "license": "MIT",
        "parser": "ortho_lexicon",
        "origin_sha": "85495c2f8f19",
    },
    {
        "id": "amg_phrases", "repo": "arabic-medical-glossary",
        "path": "arabic-medical-glossary/medicalterms_en.txt",
        "format": "TXT", "license": "MIT",
        "parser": "phrases_txt",
        "origin_sha": "71fc185c8651e740b3aec86851e2304efc742561",
    },
]

# ─── المصادر المستبعدة مع قرار موثق (لا تنقل إلى مستودع عام) ───
EXCLUDED_SOURCES = [
    {"repo": "dictionaries-csv", "path": "(كامل — 55 ملف بيانات، 667,944 مدخلًا خامًا)",
     "reason": "مشتقة MDX/StarDict/Babylon/dicthtml — قواميس تجارية محوّلة؛ أي مدخل مقيّد "
               "يبقى خارج المستودع العام ويُفهرس في قاعدة خاصة فقط"},
    {"repo": "omni-medical-suite_dict", "path": "(كامل — 470,433 فريدًا)",
     "reason": "ترخيص مخصص «Omni Medical Suite Dictionary» مقيّد — مستودع خاص"},
    {"repo": "glossary-hub", "path": "(كامل — 4,463,458 وحدة خام)",
     "reason": "بلا ترخيص نهائيًا + مصادر محمية داخل TMX (مثل AANA) + مجالات غير طبية"},
    {"repo": "glossary-collector", "path": "(بلا بيانات مرفوعة)",
     "reason": "All rights reserved — جامع تيليجرام بلا بيانات متتبعة"},
    {"repo": "glossary-api", "path": "(بلا بيانات مرفوعة)",
     "reason": "كود REST فقط — لا يساهم بمدخلات"},
    {"repo": "omni-medical-suite", "path": "medical_dictionary.json#خرائط التصحيح",
     "reason": "arabic/english_corrections وregex_corrections وcritical_patterns و"
               "arabic_ocr_error_patterns وprotected_terms ومراجع التصنيف (Gustillo/AO/Enking) — "
               "إعدادات تصحيح OCR وليست قاموس مصطلحات"},
    {"repo": "omni-medical-suite", "path": "correction_dict_seed.json / arabic_fixes.json / "
                                           "medical_terms.json / learning_database.json / medical_doc_training.jsonl",
     "reason": "خرائط تصحيح إملائي OCR وبيانات تدريب — ليست قاموس مصطلحات"},
    {"repo": "arabic-medical-glossary", "path": "all_pairs.jsonl وfinal_medical_glossary.csv وcleaned/*",
     "reason": "نفس محتوى final_medical_glossary.json بصيغ أخرى أو وسائط مُسقطة — "
               "تجنب تكرار الصيغ داخل المصدر نفسه"},
]

# مفاتيح suite_medical التي تُدرج (قوائم مصطلحات بحقول term/ar)
_SUITE_TERM_LISTS = [
    ("bone_tumors", "term"), ("fractures", "term"), ("general_medical", "term"),
    ("signs_and_symptoms", "sign"), ("imaging_modalities", "modality"),
    ("lab_values", "test"),
]
_SUITE_KEYED = ("abbreviations", "medications")
_ORTHO_LANG_KEYS = ("arabic", "english")


# ─── الدوال الأساسية (قابلة للاختبار الوحدوي) ───
def normalize_term(raw):
    """تطبيع المصطلح: أحرف صغيرة + طيّ المسافات الزائدة وإزالة الأطراف."""
    return WS.sub(" ", str(raw)).strip().lower()


def exceeds_length(normalized):
    """تجاهل أي مدخل أطول من 120 حرفًا (غالبًا جملة لا مصطلحًا)."""
    return len(normalized) > MAX_TERM_LEN


def detect_lang(term):
    """لغة المصطلح من نطاقات يونيكود: AR / EN / AR+EN."""
    has_ar = bool(AR_CHAR.search(term))
    has_en = bool(EN_CHAR.search(term))
    if has_ar and has_en:
        return "AR+EN"
    return "AR" if has_ar else "EN"


def iter_entries(parser, path):
    """مولّد موحّد: (term, definition) حسب نوع المحلل — بلا تطبيع هنا."""
    if parser == "glossary_final":
        data = json.load(io.open(path, encoding="utf-8"))
        for item in data:
            en = (item.get("en") or "").strip()
            if en:
                yield en, (item.get("ar") or "").strip() or None
    elif parser == "phrases_txt":
        with io.open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                yield ln.strip(), None
    elif parser == "suite_medical":
        data = json.load(io.open(path, encoding="utf-8"))
        for key, term_key in _SUITE_TERM_LISTS:
            for item in data.get(key, []):
                t = (item.get(term_key) or "").strip()
                if not t:
                    continue
                d = (item.get("ar") or "").strip() or None
                yield t, d
        for key in _SUITE_KEYED:
            term_key = "abbr" if key == "abbreviations" else "term"
            for item in data.get(key, []):
                t = (item.get(term_key) or "").strip()
                if not t:
                    continue
                if key == "abbreviations":
                    full = (item.get("full") or "").strip()
                    ar = (item.get("ar") or "").strip()
                    d = " — ".join(x for x in (full, ar) if x) or None
                else:  # medications: لا حقل ar — التعريف = الاستخدام الإكلينيكي
                    d = (item.get("use") or item.get("category") or "").strip() or None
                yield t, d
        for ar_t, en_d in data.get("common_procedures_ar", {}).items():
            t = str(ar_t).strip()
            if t:
                yield t, (str(en_d).strip() or None)
    elif parser == "ortho_lexicon":
        data = json.load(io.open(path, encoding="utf-8"))
        for _cat, body in data.get("categories", {}).items():
            if not isinstance(body, dict):
                continue
            for lang_key, terms in body.items():
                if lang_key not in _ORTHO_LANG_KEYS or not isinstance(terms, list):
                    continue
                for t in terms:
                    t = str(t).strip()
                    if t:
                        yield t, None
    else:
        raise ValueError(f"محلل غير معروف: {parser}")


# ─── البناء ───
def build(sources_dir, db_path, reports_dir, report_date):
    """ينفّذ الجرد والتطبيع وإزالة المكرر ثم يكتب القاعدة والتقارير."""
    rows = []          # (term, normalized, lang, source, definition)
    seen = {}          # normalized → index في rows (الأول يفوز)
    source_stats = {s["id"]: {"entries_read": 0, "skipped_long": 0,
                              "skipped_empty": 0, "unique_contributed": 0}
                    for s in MANIFEST}
    duplicates_removed = []  # سجل المكرر المحذوف

    for spec in MANIFEST:
        path = os.path.join(sources_dir, spec["path"])
        if not os.path.exists(path):
            raise FileNotFoundError(f"لقطة المصدر مفقودة: {path} (نفّذ الجلب أولًا)")
        st = source_stats[spec["id"]]
        src_label = spec["path"]
        for raw, definition in iter_entries(spec["parser"], path):
            st["entries_read"] += 1
            norm = normalize_term(raw)
            if not norm:
                st["skipped_empty"] += 1
                continue
            if exceeds_length(norm):
                st["skipped_long"] += 1
                continue
            if norm in seen:
                kept = rows[seen[norm]]
                duplicates_removed.append({
                    "normalized": norm,
                    "kept_source": kept[3],
                    "removed_from": src_label,
                })
                continue
            seen[norm] = len(rows)
            rows.append((str(raw).strip(), norm, detect_lang(norm), src_label, definition))
            st["unique_contributed"] += 1

    # القاعدة
    for suffix in ("", "-wal", "-shm"):
        p = db_path + suffix
        if os.path.exists(p):
            os.remove(p)
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    con = sqlite3.connect(db_path)
    con.executescript(
        "CREATE TABLE terms ("
        " term TEXT NOT NULL,"
        " normalized TEXT NOT NULL,"
        " lang TEXT NOT NULL,"
        " source TEXT NOT NULL,"
        " definition TEXT);"
        "CREATE INDEX idx_terms_normalized ON terms(normalized);"
        "CREATE INDEX idx_terms_source ON terms(source);"
    )
    con.executemany("INSERT INTO terms VALUES (?,?,?,?,?)", rows)
    con.commit()
    db_count = con.execute("SELECT COUNT(*) FROM terms").fetchone()[0]
    con.close()

    # التحقق الحسابي (خطوة ج)
    sum_included = sum(s["entries_read"] - s["skipped_long"] - s["skipped_empty"]
                       for s in source_stats.values())
    dups = len(duplicates_removed)
    equation_ok = db_count == sum_included - dups
    assert equation_ok, f"المعادلة لا تتطابق: {db_count} != {sum_included} - {dups}"
    dup_rate = round(dups * 100.0 / sum_included, 2) if sum_included else 0.0

    # عينة ممثلة: المكرر التداخلي عبر مصادر مختلفة أولًا ثم الداخلي
    cross = [d for d in duplicates_removed if d["kept_source"] != d["removed_from"]]
    intra = [d for d in duplicates_removed if d["kept_source"] == d["removed_from"]]
    sample_dups = (cross[:10] + intra[:10])[:10]

    # التقارير
    os.makedirs(reports_dir, exist_ok=True)
    report = {
        "generated": report_date,
        "tool": "scripts/unify_dictionaries.py",
        "max_term_len": MAX_TERM_LEN,
        "normalization": "أحرف صغيرة + طيّ المسافات الزائدة؛ تجاهل >120 حرفًا",
        "dedup_rule": "بالمصطلح الموحّد — الأولوية لترتيب MANIFEST (الأول يفوز)",
        "sources_included": [
            {**{k: v for k, v in s.items() if k != "parser"},
             **source_stats[s["id"]]} for s in MANIFEST
        ],
        "excluded_sources": EXCLUDED_SOURCES,
        "verification": {
            "sum_valid_included_entries": sum_included,
            "duplicates_removed": dups,
            "final_count": db_count,
            "equation": f"{sum_included} - {dups} = {db_count}",
            "equation_ok": equation_ok,
            "duplicate_rate_pct": dup_rate,
        },
        "samples": {
            "removed_duplicates_sample": sample_dups,
            "unique_entries_first10": [
                {"term": r[0], "lang": r[2], "source": r[3], "definition": (r[4] or "")[:80]}
                for r in rows[:10]
            ],
        },
        "db": {"path": "data/medical_terms.db", "table": "terms", "rows": db_count},
    }
    json_path = os.path.join(reports_dir, f"unification_report_{report_date}.json")
    with io.open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)

    csv_path = os.path.join(reports_dir, f"unification_report_{report_date}.csv")
    with io.open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["repo", "path", "format", "status", "license", "entries_read",
                    "skipped_long", "skipped_empty", "unique_contributed", "note"])
        for s in MANIFEST:
            st = source_stats[s["id"]]
            w.writerow([s["repo"], s["path"], s["format"], "included", s["license"],
                        st["entries_read"], st["skipped_long"], st["skipped_empty"],
                        st["unique_contributed"], ""])
        for e in EXCLUDED_SOURCES:
            w.writerow([e["repo"], e["path"], "", "excluded", "", "", "", "", "", e["reason"]])
        w.writerow(["TOTAL", "", "", "", "", sum_included + sum(s["entries_read"] - s["unique_contributed"] for s in source_stats.values()),
                    sum(s["skipped_long"] for s in source_stats.values()),
                    sum(s["skipped_empty"] for s in source_stats.values()),
                    db_count,
                    f"دخلات صالحة={sum_included}؛ مكرر محذوف={dups}؛ نسبة المكرر={dup_rate}%؛ "
                    f"المعادلة: {sum_included} - {dups} = {db_count} ✓"])
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description="توحيد قواميس المصطلحات الطبية (المرحلة 2)")
    ap.add_argument("--sources-dir", default=os.path.join(REPO_ROOT, "data", "sources"))
    ap.add_argument("--db", default=os.path.join(REPO_ROOT, "data", "medical_terms.db"))
    ap.add_argument("--reports-dir", default=os.path.join(REPO_ROOT, "reports"))
    ap.add_argument("--report-date", default=date.today().isoformat())
    args = ap.parse_args(argv)
    report = build(args.sources_dir, args.db, args.reports_dir, args.report_date)
    v = report["verification"]
    print(f"✓ القاعدة: data/medical_terms.db — {v['final_count']:,} مدخلًا")
    print(f"✓ المعادلة: {v['equation']} (نسبة المكرر {v['duplicate_rate_pct']}%)")
    print(f"✓ التقارير: reports/unification_report_{args.report_date}.csv|.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
