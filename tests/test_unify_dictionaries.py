#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبارات وحدة لسكربت التوحيد — تعمل بـpytest أو python -m unittest."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from unify_dictionaries import (  # noqa: E402
    MAX_TERM_LEN,
    build,
    detect_lang,
    exceeds_length,
    iter_entries,
    normalize_term,
)


class TestNormalize(unittest.TestCase):
    def test_lowercase(self):
        self.assertEqual(normalize_term("Diabetes Mellitus"), "diabetes mellitus")

    def test_collapse_spaces(self):
        self.assertEqual(normalize_term("  bone   \t fracture \n "), "bone fracture")

    def test_arabic_unchanged_but_trimmed(self):
        self.assertEqual(normalize_term("  كسر   مستعرض  "), "كسر مستعرض")

    def test_empty_after_trim(self):
        self.assertEqual(normalize_term("   \t "), "")


class TestLengthFilter(unittest.TestCase):
    def test_at_limit_ok(self):
        self.assertFalse(exceeds_length("a" * MAX_TERM_LEN))

    def test_over_limit_skipped(self):
        self.assertTrue(exceeds_length("a" * (MAX_TERM_LEN + 1)))

    def test_arabic_over_limit(self):
        self.assertTrue(exceeds_length("م" * (MAX_TERM_LEN + 5)))


class TestDetectLang(unittest.TestCase):
    def test_en(self):
        self.assertEqual(detect_lang("fracture"), "EN")

    def test_ar(self):
        self.assertEqual(detect_lang("كسر مستعرض"), "AR")

    def test_mixed(self):
        self.assertEqual(detect_lang("جهاز MRI"), "AR+EN")


class TestParsers(unittest.TestCase):
    def _tmp(self, name, content):
        d = tempfile.mkdtemp()
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        return p

    def test_glossary_final(self):
        p = self._tmp("g.json", json.dumps(
            [{"en": "INDICATIONS", "ar": "الاستطبابات"}, {"en": "  ", "ar": "x"}]))
        out = list(iter_entries("glossary_final", p))
        self.assertEqual(out, [("INDICATIONS", "الاستطبابات")])

    def test_phrases_txt(self):
        p = self._tmp("p.txt", "term one\n\nterm two\n")
        # المحلل يمرر كل الأسطر (الفارغ يُعد لاحقًا skipped_empty في build)
        self.assertEqual(list(iter_entries("phrases_txt", p)),
                         [("term one", None), ("", None), ("term two", None)])

    def test_suite_medical_keyed_and_procedures(self):
        data = {
            "medications": [{"term": "Flucloxacillin", "category": "antibiotic",
                             "use": "Staph infections"}],
            "abbreviations": [{"abbr": "AVN", "full": "Avascular Necrosis", "ar": "نخر"}],
            "common_procedures_ar": {"تثبيت داخلي": "Internal Fixation"},
            "arabic_corrections": {"خطأ": "صواب"},  # يجب تجاهله
        }
        p = self._tmp("m.json", json.dumps(data, ensure_ascii=False))
        out = list(iter_entries("suite_medical", p))
        self.assertIn(("Flucloxacillin", "Staph infections"), out)
        self.assertIn(("AVN", "Avascular Necrosis — نخر"), out)
        self.assertIn(("تثبيت داخلي", "Internal Fixation"), out)
        self.assertNotIn(("خطأ", "صواب"), out)

    def test_ortho_skips_non_language_keys(self):
        data = {"categories": {"anatomy": {"arabic": ["عظم الفخذ"], "english": ["Femur"],
                                           "notes": ["لا يُدرج"]}},
                "common_ocr_errors": {"arabic": "خرائط تصحيح"}}
        p = self._tmp("o.json", json.dumps(data, ensure_ascii=False))
        out = list(iter_entries("ortho_lexicon", p))
        self.assertEqual(sorted(out), [("Femur", None), ("عظم الفخذ", None)])


class TestEndToEnd(unittest.TestCase):
    """تشغيل كامل على ثوابت مصغّرة: تطبيع + فلتر + مكرر + قاعدة + تقارير."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        src = os.path.join(self.dir, "sources")
        os.makedirs(os.path.join(src, "arabic-medical-glossary"))
        os.makedirs(os.path.join(src, "omni-medical-suite"))
        # أولوية 1: final glossary (فائز بالتكرار)
        with open(os.path.join(src, "arabic-medical-glossary", "final_medical_glossary.json"),
                  "w", encoding="utf-8") as f:
            json.dump([{"en": "Fracture", "ar": "كسر"},
                       {"en": "Ibuprofen", "ar": "إيبوبروفين"},
                       {"en": "Long " * 30, "ar": "جملة طويلة جدًا"}], f, ensure_ascii=False)
        # أولوية 2: suite lists (مكرر: Ibuprofen → يُحذف)
        with open(os.path.join(src, "omni-medical-suite", "medical_dictionary.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"medications": [{"term": "IBUprofen  ", "category": "nsaid",
                                        "use": "pain"}],
                       "general_medical": [{"term": "Avascular Necrosis", "ar": "نخر لاوعائي"}],
                       "arabic_corrections": {"x": "y"}}, f, ensure_ascii=False)
        # أولوية 3: ortho (مكرر: fracture بأحرف مختلفة → يُحذف)
        with open(os.path.join(src, "omni-medical-suite", "ortho_lexicon.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"categories": {"fractures": {"arabic": ["كسر"], "english": ["FRACTURE"]}}},
                      f, ensure_ascii=False)
        # أولوية 4: phrases (فريد: empty row + طويل >120 يُفلتر)
        with open(os.path.join(src, "arabic-medical-glossary", "medicalterms_en.txt"),
                  "w", encoding="utf-8") as f:
            f.write("cortisol\n" + "x" * 121 + "\n\n")
        self.db = os.path.join(self.dir, "medical_terms.db")
        self.reports = os.path.join(self.dir, "reports")
        self.report = build(src, self.db, self.reports, "test-run")

    def test_equation(self):
        v = self.report["verification"]
        self.assertTrue(v["equation_ok"])
        self.assertEqual(v["final_count"], v["sum_valid_included_entries"] - v["duplicates_removed"])

    def test_counts(self):
        v = self.report["verification"]
        # مقروء: 3 + 2 + 2 + 3 = 10؛ طويل×2 + فارغ×1؛ صالحة = 7
        self.assertEqual(v["sum_valid_included_entries"], 7)
        # مكرر: ibuprofen (suite) + fracture (ortho بحروف كبيرة) = 2
        self.assertEqual(v["duplicates_removed"], 2)
        self.assertEqual(v["final_count"], 5)

    def test_dedup_first_wins_keeps_source(self):
        con = sqlite3.connect(self.db)
        row = con.execute(
            "SELECT source, definition FROM terms WHERE normalized='ibuprofen'").fetchone()
        con.close()
        self.assertEqual(row[0], "arabic-medical-glossary/final_medical_glossary.json")
        self.assertEqual(row[1], "إيبوبروفين")

    def test_db_schema_exact_columns(self):
        con = sqlite3.connect(self.db)
        cols = [r[1] for r in con.execute("PRAGMA table_info(terms)")]
        con.close()
        self.assertEqual(cols, ["term", "normalized", "lang", "source", "definition"])

    def test_skip_counted(self):
        st = {s["path"].split("/")[-1]: s for s in self.report["sources_included"]}
        self.assertEqual(st["medicalterms_en.txt"]["skipped_long"], 1)
        self.assertEqual(st["medicalterms_en.txt"]["skipped_empty"], 1)
        self.assertEqual(st["final_medical_glossary.json"]["skipped_long"], 1)

    def test_samples_present(self):
        s = self.report["samples"]
        self.assertEqual(len(s["removed_duplicates_sample"]), 2)
        self.assertTrue(any(d["removed_from"] == "omni-medical-suite/medical_dictionary.json"
                            for d in s["removed_duplicates_sample"]))
        self.assertEqual(len(s["unique_entries_first10"]), 5)

    def test_reports_written(self):
        self.assertTrue(os.path.exists(os.path.join(self.reports, "unification_report_test-run.json")))
        self.assertTrue(os.path.exists(os.path.join(self.reports, "unification_report_test-run.csv")))


if __name__ == "__main__":
    unittest.main()
