# لقطات المصادر الآمنة ترخيصيًا — data/sources/

لقطات قراءة فقط من مستودعات المصدر **العام المرخص MIT**، تُغذّي `scripts/unify_dictionaries.py` لبناء `data/medical_terms.db`. الجلب عبر GitHub contents API بتاريخ 2026-12-03، وتحمل كل لقطة SHA المستودع المرجعي وقت الجلب.

| الملف | المستودع الأصلي | SHA المرجعي | الترخيص |
|---|---|---|---|
| `arabic-medical-glossary/final_medical_glossary.json` | DrAbdulmalek/arabic-medical-glossary | `71fc185c8651` | MIT |
| `arabic-medical-glossary/medicalterms_en.txt` | DrAbdulmalek/arabic-medical-glossary | `71fc185c8651` | MIT |
| `omni-medical-suite/medical_dictionary.json` | DrAbdulmalek/omni-medical-suite | `85495c2f8f19` | MIT |
| `omni-medical-suite/ortho_lexicon.json` | DrAbdulmalek/omni-medical-suite | `85495c2f8f19` | MIT |

## قرارات الاستبعاد — مصادر لا تُنقل إلى مستودع عام (غير قابلة للتفاوض)

1. **dictionaries-csv** (خاص): مدخلاته مشتقة من MDX/StarDict/Babylon/dicthtml — قواميس تجارية محوّلة؛ أي مدخل مقيّد يبقى خارج المستودع العام ويُفهرس في قاعدة خاصة فقط.
2. **omni-medical-suite_dict** (خاص): ترخيصه المخصص «Omni Medical Suite Dictionary» مقيّد.
3. **glossary-hub** (خاص): بلا ملف ترخيص نهائيًا، ويحوي مصادر محمية داخل TMX الطبية (مثل `AANA_By_Dr_Michael.tmx`) ومجالات غير طبية (قانوني/بنكي/إعلامي).
4. **glossary-collector** (خاص): All rights reserved، وبلا بيانات متتبعة.
5. **glossary-api** (عام): بلا بيانات مرفوعة — كود REST يخدم قاعدة خارجية.
6. **خرائط تصحيح OCR** (`correction_dict_seed.json`, `arabic_fixes.json`, `medical_terms.json`, `learning_database.json`, وأقسام التصحيح داخل `medical_dictionary.json`): إعدادات معالجة نصية وليست قاموس مصطلحات.
7. **تكرارات الصيغ** في arabic-medical-glossary (`all_pairs.jsonl`, `final_medical_glossary.csv`, `cleaned/*`): نفس المحتوى بصيغ أخرى أو وسائط مُسقطة — اعتمدت الصيغة النهائية `final_medical_glossary.json` فقط لتجنب تضخيم العدّ.

التفاصيل الكاملة والتحقق الحسابي وعينات المكرر: `reports/unification_report_2026-12-03.json`
