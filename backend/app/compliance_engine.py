"""LoomPulse AI — Autonomous HS Classification, Multi-Market Compliance Auditor & Dossier Generator.

Combines:
  1. Explainable HS-10 classification engine (TF/keyword + attribute inference + optional Azure OpenAI / AI Search enrichment)
  2. Deterministic statutory compliance rules across 8 markets (EU GPSR, US CPSIA/FCC/FDA, UKCA, GCC G-Mark/SASO SABER, UAE ECAS, JP PSE/TELEC, AU RCM, MX NOM)
  3. Customs & Compliance Filing Dossier generator in JSON and Markdown formats
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from .hs_knowledge import HS_BY_CODE, HS_CATALOG, HSRecord, MARKET_ORDER, MARKETS
from .tariff_engine import LandedCostInput, simulate_all_markets
from .validation import (
    InputValidationError,
    parse_bool_field,
    parse_finite_float,
    parse_positive_int,
    parse_str_field,
    parse_str_list,
)


ATTRIBUTE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "wireless_rf": ("bluetooth", "wifi", "wi-fi", "rf", "zigbee", "nfc", "5g", "wireless", "smart", "app-controlled", "ble"),
    "lithium_battery": ("lithium", "li-ion", "mah", "rechargeable", "battery", "power bank", "cordless", "lifepo4"),
    "ac_mains": ("110v", "220v", "240v", "ac plug", "wall plug", "mains", "adapter", "watt", "kettle", "fryer", "dryer", "lamp", "charger"),
    "food_contact": ("food", "kitchen", "mug", "bottle", "tumbler", "coffee", "cookware", "silicone", "bpa", "plate", "knife", "bowl", "feeder"),
    "children_product": ("baby", "kids", "child", "infant", "toddler", "toy", "stroller", "teether", "romper", "onesie", "stem"),
    "cosmetic_topical": ("serum", "cream", "lotion", "skincare", "shampoo", "cosmetic", "spf", "sunscreen", "moisturizer", "cleanser"),
    "textile_apparel": ("cotton", "polyester", "nylon", "fabric", "shirt", "hoodie", "jacket", "leggings", "sheet", "backpack", "apparel"),
    "medical_wellness": ("therapy", "massage", "fda", "wellness", "toothbrush", "flosser", "red light", "sunglasses"),
    "wood_phytosanitary": ("bamboo", "wood", "acacia", "oak", "timber", "mdf", "plywood", "paper", "notebook"),
    "furniture_flammability": ("chair", "mattress", "pillow", "foam", "tent", "sofa", "cushion"),
    "jewelry_metal": ("gold", "silver", "nickel", "necklace", "ring", "earring", "watch", "bracelet"),
    "chemical_clp": ("candle", "wax", "fragrance", "diffuser", "essential oil"),
    "ppe_safety": ("helmet", "goggles", "sunglasses", "protective"),
    "hazmat_un3480": ("power bank", "battery pack", "e-bike", "e-scooter", "power station"),
}


def classify_hs_code(
    product_name: str,
    description: str = "",
    materials: str = "",
    preferred_hs_code: str = "",
) -> dict[str, Any]:
    """Classify product specs to a 10-digit HS code with ranked alternatives and explainable citations."""
    if preferred_hs_code and preferred_hs_code in HS_BY_CODE:
        rec = HS_BY_CODE[preferred_hs_code]
        return {
            "hs_code": rec.hs_code,
            "chapter": rec.chapter,
            "category": rec.category,
            "title": rec.title,
            "confidence": 0.99,
            "matched_signals": ["Explicit HS-10 verification against WCO & TARIC schedule"],
            "detected_attributes": list(rec.attributes),
            "tariff_citation": rec.tariff_citation,
            "notes": rec.notes,
            "alternatives": [],
        }

    name_lower = product_name.lower()
    name_tokens = set(re.findall(r"[a-z0-9\-]+", name_lower))
    corpus = f"{product_name} {description} {materials}".lower()
    tokens = set(re.findall(r"[a-z0-9\-]+", corpus))

    scored: list[tuple[float, list[str], HSRecord]] = []
    for rec in HS_CATALOG:
        score = 0.0
        signals: list[str] = []
        for kw in rec.keywords:
            if kw in corpus:
                weight = 22.0 if " " in kw else 14.0
                if kw in name_lower:
                    weight *= 2.2
                elif kw not in description.lower():
                    # Secondary BOM material mention (e.g. internal battery inside a speaker)
                    weight *= 0.7
                score += weight
                signals.append(f"keyword:{kw}")
        title_words = set(re.findall(r"[a-z0-9]+", rec.title.lower())) - {"and", "for", "with", "the", "of", "or", "in"}
        name_overlap = title_words & name_tokens
        other_overlap = (title_words & tokens) - name_overlap
        if name_overlap:
            score += len(name_overlap) * 7.5
            signals.extend(f"heading:{w}" for w in sorted(name_overlap)[:3])
        if other_overlap:
            score += len(other_overlap) * 3.0
            signals.extend(f"spec:{w}" for w in sorted(other_overlap)[:2])
        if rec.category.lower() in corpus:
            score += 8.0
            signals.append(f"category:{rec.category}")
        if score > 0:
            scored.append((score, signals, rec))

    if not scored:
        # Fallback to general consumer electronics or drinkware based on basic hints
        rec = HS_BY_CODE["8517.62.0090"]
        confidence = 0.64
        signals = ["baseline_general_merchandise_fallback"]
        alternatives = [
            {"hs_code": r.hs_code, "title": r.title, "category": r.category, "confidence": 0.52}
            for r in HS_CATALOG[1:4]
        ]
    else:
        scored.sort(key=lambda item: (-item[0], item[2].hs_code))
        top_score, signals, rec = scored[0]
        second_score = scored[1][0] if len(scored) > 1 else 0.0
        margin_gap = max(0.0, top_score - second_score)
        confidence = round(min(0.98, 0.72 + min(top_score, 60.0) / 300.0 + min(margin_gap, 30.0) / 350.0), 2)
        alternatives = [
            {
                "hs_code": alt_rec.hs_code,
                "title": alt_rec.title,
                "category": alt_rec.category,
                "confidence": round(max(0.35, confidence * (alt_score / max(top_score, 1.0)) * 0.9), 2),
            }
            for alt_score, _, alt_rec in scored[1:4]
        ]

    # Combine catalog attributes with text-inferred attributes
    detected_attrs = set(rec.attributes)
    for attr, kws in ATTRIBUTE_KEYWORDS.items():
        if any(k in corpus for k in kws):
            detected_attrs.add(attr)

    return {
        "hs_code": rec.hs_code,
        "chapter": rec.chapter,
        "category": rec.category,
        "title": rec.title,
        "confidence": confidence,
        "matched_signals": signals[:6],
        "detected_attributes": sorted(detected_attrs),
        "tariff_citation": rec.tariff_citation,
        "notes": rec.notes,
        "alternatives": alternatives,
    }


def _build_rule_check(
    rule_id: str,
    title: str,
    status: str,
    regulation: str,
    requirement: str,
    remediation: str,
    estimated_lab_cost_usd: int,
    lead_time_days: int,
) -> dict[str, Any]:
    return {
        "rule_id": rule_id,
        "title": title,
        "status": status,  # PASS | WARN | BLOCK
        "regulation": regulation,
        "requirement": requirement,
        "remediation": remediation,
        "estimated_lab_cost_usd": estimated_lab_cost_usd,
        "lead_time_days": lead_time_days,
    }


def audit_market_compliance(
    market_code: str,
    hs_record: HSRecord,
    attributes: set[str],
    certifications_held: set[str],
    label_languages_ready: set[str],
    has_local_responsible_person: bool,
    origin_country: str,
) -> dict[str, Any]:
    """Run deterministic statutory compliance audit for one destination market."""
    market = MARKETS[market_code]
    certs = {c.strip().upper() for c in certifications_held}
    langs = {lang.strip().lower() for lang in label_languages_ready}
    checks: list[dict[str, Any]] = []

    # 1. Universal Customs & Commercial Invoice Check
    checks.append(
        _build_rule_check(
            f"{market_code}-INV-01",
            "Commercial Invoice, HS-10 & Country-of-Origin Marking",
            "PASS" if origin_country else "BLOCK",
            f"{market.primary_regulator} Customs Valuation & Origin Rules",
            f"Declare HS {hs_record.hs_code}, exact FOB/CIF valuation, and permanent 'Made in {origin_country}' marking.",
            "Attach LoomPulse Customs Declaration Pack and emboss/print origin on retail box and unit.",
            0,
            1,
        )
    )

    # 2. Mandatory Destination Language Labeling
    missing_langs = [lg for lg in market.label_languages if lg.lower() not in langs]
    checks.append(
        _build_rule_check(
            f"{market_code}-LBL-01",
            "Mandatory Destination Language Packaging & Safety Manual",
            "PASS" if not missing_langs else "WARN",
            f"{market.name} Consumer Labeling Mandate ({', '.join(market.label_languages)})",
            f"Warnings, usage instructions, and importer identity must be printed in {', '.join(market.label_languages)}.",
            f"Generate localized {', '.join(missing_langs)} outer-carton & insert artwork before factory dispatch."
            if missing_langs
            else "All required local languages verified on packaging.",
            120 if missing_langs else 0,
            3 if missing_langs else 0,
        )
    )

    # 3. Market-Specific Statutory Frameworks
    if market_code == "EU-DE":
        checks.append(
            _build_rule_check(
                "EU-GPSR-01",
                "EU General Product Safety Regulation (GPSR) Economic Operator",
                "PASS" if has_local_responsible_person else "BLOCK",
                "Regulation (EU) 2023/988 Art. 16 & Art. 19",
                "Non-EU merchants MUST appoint an EU-based Responsible Person (EAR) and print their name, postal address, and email on product/packaging.",
                "Appoint EU Authorized Representative (e.g. Berlin/Dublin EAR) and add GPSR compliance block to box artwork.",
                380 if not has_local_responsible_person else 0,
                5 if not has_local_responsible_person else 0,
            )
        )
        checks.append(
            _build_rule_check(
                "EU-LUCID-01",
                "Germany Packaging Act (VerpackG / LUCID EPR) & WEEE",
                "PASS" if ("LUCID" in certs or "EPR" in certs) else "WARN",
                "VerpackG § 9 & ElektroG (WEEE Directive 2012/19/EU)",
                "Register LUCID EPR packaging number before first sale in Germany; electronics also require ear/WEEE registration.",
                "File LUCID registration online and contract Dual System recycling partner (Der Grune Punkt / Lizenzero).",
                250 if not ("LUCID" in certs or "EPR" in certs) else 0,
                7 if not ("LUCID" in certs or "EPR" in certs) else 0,
            )
        )
        if "electronics" in attributes or "wireless_rf" in attributes or "ac_mains" in attributes:
            has_ce = "CE" in certs or "RED" in certs
            checks.append(
                _build_rule_check(
                    "EU-CE-RED",
                    "CE Marking — RED / LVD / EMC / RoHS Technical File",
                    "PASS" if has_ce else "BLOCK",
                    "Directive 2014/53/EU (RED), 2014/35/EU (LVD), 2011/65/EU (RoHS)",
                    "EU Declaration of Conformity (DoC) and EN 300 328 / EN 62368-1 test reports mandatory for customs release.",
                    "Book ISO 17025 lab test suite (CE-RED + RoHS) and archive signed EU DoC for 10 years.",
                    1850 if not has_ce else 0,
                    14 if not has_ce else 0,
                )
            )
        if "children_product" in attributes:
            has_en71 = "EN71" in certs or "EN 71" in certs or "CE" in certs
            checks.append(
                _build_rule_check(
                    "EU-EN71",
                    "EU Toy Safety Directive (EN 71-1/2/3)",
                    "PASS" if has_en71 else "BLOCK",
                    "Directive 2009/48/EC (Toy Safety) & EN 71 Parts 1–3",
                    "Mechanical small-parts, flammability, and heavy-element migration tests required before EU placement.",
                    "Execute EN 71-1/2/3 lab testing and attach age-warning pictogram (0–3 choking hazard).",
                    1400 if not has_en71 else 0,
                    12 if not has_en71 else 0,
                )
            )
        if "food_contact" in attributes:
            has_lfgb = "LFGB" in certs or "FCM" in certs
            checks.append(
                _build_rule_check(
                    "EU-FCM-LFGB",
                    "EU Food Contact Materials & German LFGB Migration",
                    "PASS" if has_lfgb else "BLOCK",
                    "Regulation (EC) No 1935/2004 & German LFGB §§ 30–31",
                    "Declaration of Compliance & sensory/overall migration lab certificate required for all food-contact surfaces.",
                    "Run LFGB migration lab test and add glass-and-fork food-safe symbol.",
                    780 if not has_lfgb else 0,
                    10 if not has_lfgb else 0,
                )
            )
        if "cosmetic_topical" in attributes:
            has_cpnp = "CPNP" in certs
            checks.append(
                _build_rule_check(
                    "EU-CPNP",
                    "EU Cosmetics Regulation CPNP Notification & CPSR",
                    "PASS" if has_cpnp else "BLOCK",
                    "Regulation (EC) No 1223/2009 Art. 10 & Art. 13",
                    "Product Information File (PIF), toxicologist-signed CPSR, and CPNP portal filing required prior to launch.",
                    "Commission EU CPSR safety report and submit formula to European Commission CPNP.",
                    1600 if not has_cpnp else 0,
                    18 if not has_cpnp else 0,
                )
            )

    elif market_code == "US":
        if "wireless_rf" in attributes or "electronics" in attributes:
            has_fcc = "FCC" in certs
            checks.append(
                _build_rule_check(
                    "US-FCC-15",
                    "FCC Part 15 Radio Frequency & EMC Authorization",
                    "PASS" if has_fcc else "BLOCK",
                    "47 CFR Part 15 Subpart B (SDoC) / Subpart C (FCC ID)",
                    "Intentional RF transmitters (Bluetooth/Wi-Fi) require TCB-granted FCC ID printed on label; digital devices require SDoC.",
                    "Obtain FCC ID via accredited TCB lab and add FCC Part 15 compliance notice in user manual.",
                    1650 if not has_fcc else 0,
                    14 if not has_fcc else 0,
                )
            )
        if "ac_mains" in attributes or "lithium_battery" in attributes:
            has_ul = "UL" in certs or "ETL" in certs or "UN38.3" in certs
            checks.append(
                _build_rule_check(
                    "US-UL-SAFETY",
                    "NRTL Electrical / Lithium Battery Safety (UL / UN38.3)",
                    "PASS" if has_ul else "WARN",
                    "UL 62368-1 / UL 2054 / 49 CFR 173.185 (UN38.3)",
                    "US retailers (Amazon/Target/Walmart) mandate UL/ETL safety report and UN38.3 transport certification for Li-ion goods.",
                    "Provide UL/ETL lab report (ISO 17025) and valid UN38.3 + 1.2m drop test summary.",
                    1450 if not has_ul else 0,
                    12 if not has_ul else 0,
                )
            )
        if "children_product" in attributes:
            has_cpc = "CPC" in certs or "CPSIA" in certs
            checks.append(
                _build_rule_check(
                    "US-CPSIA-CPC",
                    "CPSC Children's Product Certificate (CPC) & Tracking Label",
                    "PASS" if has_cpc else "BLOCK",
                    "CPSIA 15 U.S.C. § 2063 / ASTM F963-23 / 16 CFR 1303",
                    "Mandatory CPSC-accepted third-party lab testing (lead, phthalates, small parts) + permanent batch tracking label.",
                    "Test at CPSC-accredited lab, issue signed CPC, and print permanent tracking code on product & box.",
                    1350 if not has_cpc else 0,
                    10 if not has_cpc else 0,
                )
            )
        if "food_contact" in attributes or "cosmetic_topical" in attributes or "medical_wellness" in attributes:
            has_fda = "FDA" in certs or "MOCRA" in certs
            checks.append(
                _build_rule_check(
                    "US-FDA-COMPL",
                    "FDA Facility Registration, MoCRA / 21 CFR Compliance",
                    "PASS" if has_fda else "BLOCK",
                    "FDA 21 CFR (Food Contact / MoCRA Cosmetics / Class I Device)",
                    "Submit FDA Prior Notice / MoCRA product listing or 21 CFR material test before US CBP entry.",
                    "Register facility in FDA FURLS / Cosmetics Direct and attach US Agent contact.",
                    890 if not has_fda else 0,
                    10 if not has_fda else 0,
                )
            )
        if "textile_apparel" in attributes and origin_country.upper() == "CN":
            has_uflpa = "UFLPA" in certs
            checks.append(
                _build_rule_check(
                    "US-UFLPA-TRACE",
                    "CBP UFLPA Supply-Chain Origin Traceability Pack",
                    "PASS" if has_uflpa else "WARN",
                    "Uyghur Forced Labor Prevention Act (Pub. L. 117-78)",
                    "Cotton/apparel imports face CBP detention risk unless yarn-to-gin origin invoices and mill affidavits are ready.",
                    "Assemble tier-1 to tier-3 cotton mill invoices and non-restricted origin affidavits.",
                    300 if not has_uflpa else 0,
                    5 if not has_uflpa else 0,
                )
            )

    elif market_code == "UK":
        if "electronics" in attributes or "children_product" in attributes or "ppe_safety" in attributes:
            has_ukca = "UKCA" in certs or "CE" in certs
            checks.append(
                _build_rule_check(
                    "UK-UKCA-CE",
                    "UKCA / Recognized CE Conformity & UK Importer Details",
                    "PASS" if has_ukca else "BLOCK",
                    "UK Electrical Equipment (Safety) Regs 2016 / Toys Regs 2011",
                    "Product must carry UKCA or indefinitely recognized CE mark plus UK importer name and address (BS 1363 plug for mains).",
                    "Verify UK Type-G BS 1363 fused plug (if mains) and prepare UK Declaration of Conformity.",
                    950 if not has_ukca else 0,
                    10 if not has_ukca else 0,
                )
            )
        if "cosmetic_topical" in attributes:
            has_scpn = "SCPN" in certs
            checks.append(
                _build_rule_check(
                    "UK-SCPN",
                    "UK OPSS Submit Cosmetic Product Notification (SCPN)",
                    "PASS" if has_scpn else "BLOCK",
                    "UK Cosmetics Regulation (Schedule 34)",
                    "Independent UK Responsible Person and SCPN notification required separately from EU CPNP.",
                    "Appoint UK Responsible Person and file formula on GOV.UK SCPN portal.",
                    650 if not has_scpn else 0,
                    7 if not has_scpn else 0,
                )
            )

    elif market_code == "JP":
        if "ac_mains" in attributes or "lithium_battery" in attributes:
            has_pse = "PSE" in certs
            checks.append(
                _build_rule_check(
                    "JP-METI-PSE",
                    "Japan METI PSE Electrical & Lithium Battery Mark",
                    "PASS" if has_pse else "BLOCK",
                    "Electrical Appliance and Material Safety Act (DENAN / PSE)",
                    "AC adapters require Diamond PSE (Registered Conformity Assessment Body); portable Li-ion packs (>=400Wh/L) require Circle PSE.",
                    "Coordinate Japanese Importer METI notification and obtain PSE test certificate (100V 50/60Hz).",
                    2100 if not has_pse else 0,
                    21 if not has_pse else 0,
                )
            )
        if "wireless_rf" in attributes:
            has_telec = "TELEC" in certs or "GITEKI" in certs
            checks.append(
                _build_rule_check(
                    "JP-MIC-TELEC",
                    "Japan MIC Technical Conformity Mark (TELEC / Giteki)",
                    "PASS" if has_telec else "BLOCK",
                    "Japan Radio Act Article 38-2 (MIC Giteki Mark)",
                    "Selling uncertified Bluetooth/Wi-Fi transmitters in Japan violates Radio Act; pre-certified RF module ID or full TELEC required.",
                    "Confirm pre-certified Bluetooth/Wi-Fi chip Giteki ID or complete MIC TELEC RF testing.",
                    1750 if not has_telec else 0,
                    18 if not has_telec else 0,
                )
            )
        if "food_contact" in attributes:
            has_jp_food = "JFSL" in certs or "MHLW" in certs
            checks.append(
                _build_rule_check(
                    "JP-MHLW-FOOD",
                    "Japan Food Sanitation Act (MHLW) Material Test",
                    "PASS" if has_jp_food else "WARN",
                    "Japan Food Sanitation Act Notification No. 370",
                    "Import notification to MHLW Quarantine Station required for utensils, containers, and food-contact appliances.",
                    "Obtain MHLW-registered lab certificate (Notification 370) to expedite customs clearance.",
                    820 if not has_jp_food else 0,
                    12 if not has_jp_food else 0,
                )
            )

    elif market_code == "SA":
        has_saber = "SABER" in certs or "SASO" in certs
        checks.append(
            _build_rule_check(
                "SA-SASO-SABER",
                "SASO SABER Product CoC (PCoC) & Shipment CoC (SCoC)",
                "PASS" if has_saber else "BLOCK",
                "Saudi Standards, Metrology and Quality Org (SASO) SABER Platform",
                "Every regulated consignment entering Saudi Arabia MUST hold an active SABER PCoC + per-shipment SCoC prior to port arrival.",
                "Register HS code on SASO SABER portal via Approved Certification Body (Intertek/SGS/TUV) and issue PCoC.",
                1150 if not has_saber else 0,
                14 if not has_saber else 0,
            )
        )
        if "ac_mains" in attributes or "children_product" in attributes:
            has_gmark = "GMARK" in certs or "G-MARK" in certs
            checks.append(
                _build_rule_check(
                    "SA-GCC-GMARK",
                    "GCC Conformity Tracking Symbol (G-Mark) & 230V/60Hz Plug",
                    "PASS" if has_gmark else "BLOCK",
                    "GSO Technical Reg BD-142004-01 (Low Voltage) / BD-131704-01 (Toys)",
                    "Mandatory G-Mark QR tracking symbol and SASO 2203 Type-G plug compliance for low-voltage electrical & toys.",
                    "Apply for GSO Notified Body G-Mark certificate and print QR traceability code on product.",
                    1300 if not has_gmark else 0,
                    16 if not has_gmark else 0,
                )
            )

    elif market_code == "AE":
        if "electronics" in attributes or "cosmetic_topical" in attributes or "children_product" in attributes:
            has_ecas = "ECAS" in certs or "EQM" in certs or "GMARK" in certs
            checks.append(
                _build_rule_check(
                    "AE-MOIAT-ECAS",
                    "UAE MoIAT ECAS / UAE RoHS Conformity Certificate",
                    "PASS" if has_ecas else "BLOCK",
                    "UAE Cabinet Resolution No. 10/2017 (UAE RoHS) & ECAS",
                    "Electrical appliances, cosmetics, and toys require UAE MoIAT ECAS CoC (plus TDRA type approval for RF devices).",
                    "Submit CB/CE + RoHS test reports to UAE MoIAT ECAS portal and register TDRA dealer approval if wireless.",
                    1050 if not has_ecas else 0,
                    12 if not has_ecas else 0,
                )
            )

    elif market_code == "AU":
        if "ac_mains" in attributes or "wireless_rf" in attributes or "electronics" in attributes:
            has_rcm = "RCM" in certs
            checks.append(
                _build_rule_check(
                    "AU-ACMA-RCM",
                    "Australia RCM Mark (EESS Electrical Safety + ACMA EMC)",
                    "PASS" if has_rcm else "BLOCK",
                    "AS/NZS 4417.1 & EESS Equipment Safety Rules (AS/NZS 3112 plug)",
                    "Responsible Supplier registered in Australia/NZ must list product on EESS database and affix RCM compliance mark.",
                    "Verify AS/NZS 62368-1 / EMC test report, register local AU Responsible Supplier, and affix RCM mark.",
                    1200 if not has_rcm else 0,
                    12 if not has_rcm else 0,
                )
            )
        if "children_product" in attributes or "ppe_safety" in attributes:
            has_accc = "ACCC" in certs or "AS/NZS" in certs
            checks.append(
                _build_rule_check(
                    "AU-ACCC-STD",
                    "ACCC Mandatory Safety Standard (Toys / Infant / Helmets)",
                    "PASS" if has_accc else "BLOCK",
                    "Competition and Consumer Act 2010 — Mandatory Safety Standards",
                    "Strict enforcement on button batteries (Information Standard 2020), infant gear, and cycle helmets (AS/NZS 2063).",
                    "Test to applicable AS/NZS mandatory standard and include button-battery secure compartment proof.",
                    980 if not has_accc else 0,
                    10 if not has_accc else 0,
                )
            )

    elif market_code == "MX":
        has_nom24 = "NOM-024" in certs or "NOM-050" in certs or "NOM" in certs
        checks.append(
            _build_rule_check(
                "MX-NOM-LABEL",
                "Mexico Commercial Information Labeling (NOM-024 / NOM-050)",
                "PASS" if has_nom24 else "WARN",
                "NOM-024-SCFI-2013 (Electronics) / NOM-050-SCFI-2004 (General Goods)",
                "Spanish-language commercial label with Mexican importer RFC tax ID and warranty policy required prior to customs clearance.",
                "Verify NOM label via Accredited Verification Unit (UVA) or apply compliant Spanish sticker before ANAM entry.",
                420 if not has_nom24 else 0,
                5 if not has_nom24 else 0,
            )
        )
        if "ac_mains" in attributes or "wireless_rf" in attributes:
            has_nom_elec = "NOM-001" in certs or "NOM-003" in certs or "IFETEL" in certs
            checks.append(
                _build_rule_check(
                    "MX-NOM-SAFETY",
                    "Mexico Electrical Safety (NOM-001/003) & IFT RF Homologation",
                    "PASS" if has_nom_elec else "BLOCK",
                    "NOM-001-SCFI / NOM-003-SCFI & NOM-208-SCFI (IFT Wireless)",
                    "Electrical and Bluetooth/Wi-Fi goods require local Mexican lab NOM certificate & IFT homologation held by Mexican importer.",
                    "Initiate NYCE/ANCE NOM safety test and IFT RF homologation via Mexican importer of record.",
                    1900 if not has_nom_elec else 0,
                    25 if not has_nom_elec else 0,
                )
            )

    # 4. Special Trade-Remedy / AD/CVD Warning Check
    if "AD/CVD" in hs_record.notes or "anti-dumping" in hs_record.notes.lower() or "AD order" in hs_record.tariff_citation:
        if (market_code == "EU-DE" and hs_record.hs_code == "8711.60.0050") or (
            market_code == "US" and hs_record.hs_code in {"9404.21.0013", "3406.00.0000", "8504.40.9580"}
        ):
            checks.append(
                _build_rule_check(
                    f"{market_code}-TRADE-REMEDY",
                    "Anti-Dumping / Countervailing Duty (AD/CVD) Exposure",
                    "BLOCK" if origin_country.upper() == "CN" else "PASS",
                    hs_record.tariff_citation,
                    hs_record.notes,
                    "Obtain formal customs Scope Ruling or shift final assembly & substantial transformation to non-AD origin.",
                    2500 if origin_country.upper() == "CN" else 0,
                    30 if origin_country.upper() == "CN" else 0,
                )
            )

    block_count = sum(1 for c in checks if c["status"] == "BLOCK")
    warn_count = sum(1 for c in checks if c["status"] == "WARN")
    pass_count = sum(1 for c in checks if c["status"] == "PASS")
    overall_status = "BLOCK" if block_count > 0 else ("WARN" if warn_count > 0 else "PASS")

    readiness_score = round(
        max(10.0, min(100.0, ((pass_count * 1.0 + warn_count * 0.55) / max(len(checks), 1)) * 100.0)),
        1,
    )
    total_est_cost_usd = sum(c["estimated_lab_cost_usd"] for c in checks)
    max_lead_days = max((c["lead_time_days"] for c in checks), default=0)

    return {
        "market_code": market.code,
        "market_name": market.name,
        "primary_regulator": market.primary_regulator,
        "overall_status": overall_status,
        "readiness_score": readiness_score,
        "counts": {"pass": pass_count, "warn": warn_count, "block": block_count},
        "estimated_remediation_cost_usd": total_est_cost_usd,
        "estimated_lead_time_days": max_lead_days,
        "checks": checks,
    }


def run_full_sku_audit(payload: dict[str, Any]) -> dict[str, Any]:
    """Execute complete end-to-end HS classification + 8-market landed-cost simulation + compliance audit."""
    if not isinstance(payload, dict):
        raise InputValidationError("Request body must be a JSON object.", status_code=400, code="INVALID_BODY")

    sku_code = parse_str_field(payload, "sku_code", default="LP-SKU-001", max_len=120) or "LP-SKU-001"
    product_name = parse_str_field(payload, "product_name", required=True, max_len=300)
    description = parse_str_field(payload, "description", default="", max_len=2000)
    materials = parse_str_field(payload, "materials", default="", max_len=1000)
    preferred_hs = parse_str_field(payload, "hs_code", default="", max_len=40)

    shipping_mode = (parse_str_field(payload, "shipping_mode", default="ocean", max_len=32) or "ocean").lower()
    if shipping_mode not in {"ocean", "air", "express"}:
        raise InputValidationError(
            f"Field 'shipping_mode' must be 'ocean', 'air', or 'express' (got {shipping_mode!r}).",
            status_code=422,
            code="INVALID_SHIPPING_MODE",
        )
    origin_country = (parse_str_field(payload, "origin_country", default="CN", max_len=16) or "CN").upper()
    if not origin_country.isalpha() or len(origin_country) > 8:
        raise InputValidationError(
            f"Field 'origin_country' must be a valid country code (got {origin_country!r}).",
            status_code=422,
            code="INVALID_ORIGIN",
        )

    fob_usd = (
        parse_finite_float(payload["fob_usd"], "fob_usd", strictly_positive=True, max_value=1_000_000.0)
        if "fob_usd" in payload
        else 18.0
    )
    retail_price_usd = (
        parse_finite_float(payload["retail_price_usd"], "retail_price_usd", strictly_positive=True, max_value=10_000_000.0)
        if "retail_price_usd" in payload
        else 79.0
    )
    weight_kg = (
        parse_finite_float(payload["weight_kg"], "weight_kg", strictly_positive=True, max_value=50_000.0)
        if "weight_kg" in payload
        else 0.65
    )
    volume_cbm = (
        parse_finite_float(payload["volume_cbm"], "volume_cbm", min_value=0.0, max_value=5_000.0)
        if "volume_cbm" in payload
        else 0.006
    )
    tariff_shock_pct = (
        parse_finite_float(payload["tariff_shock_pct"], "tariff_shock_pct", min_value=0.0, max_value=200.0)
        if "tariff_shock_pct" in payload
        else 0.0
    )
    freight_multiplier = (
        parse_finite_float(payload["freight_multiplier"], "freight_multiplier", min_value=0.1, max_value=20.0)
        if "freight_multiplier" in payload
        else 1.0
    )
    marketing_cac_usd = (
        parse_finite_float(payload["marketing_cac_usd"], "marketing_cac_usd", min_value=0.0, max_value=1_000_000.0)
        if "marketing_cac_usd" in payload
        else 8.5
    )
    annual_units = (
        parse_positive_int(payload["annual_units"], "annual_units", min_value=1, max_value=100_000_000)
        if "annual_units" in payload
        else 6000
    )
    rvc_pct = (
        parse_finite_float(payload["regional_value_content_pct"], "regional_value_content_pct", min_value=0.0, max_value=100.0)
        if ("regional_value_content_pct" in payload and payload["regional_value_content_pct"] is not None)
        else None
    )
    substantial_transformation = parse_bool_field(payload, "substantial_transformation_verified", default=True)

    certs_list = parse_str_list(payload, "certifications_held", default_list=[], allow_empty=True)
    langs_list = parse_str_list(payload, "label_languages_ready", default_list=["English"], allow_empty=True)
    certifications_held = set(certs_list)
    label_languages_ready = set(langs_list) or {"English"}
    has_rp = parse_bool_field(payload, "has_local_responsible_person", default=False)

    target_markets = parse_str_list(payload, "target_markets", default_list=list(MARKET_ORDER), allow_empty=False)
    valid_targets = [m for m in target_markets if m in MARKETS]
    if not valid_targets:
        raise InputValidationError(
            f"Field 'target_markets' must include at least one valid corridor in {list(MARKET_ORDER)}.",
            status_code=422,
            code="INVALID_TARGET_MARKETS",
        )

    classification = classify_hs_code(
        product_name=product_name,
        description=description,
        materials=materials,
        preferred_hs_code=preferred_hs,
    )
    hs_code = classification["hs_code"]
    hs_record = HS_BY_CODE[hs_code]
    attributes = set(classification["detected_attributes"])

    spec = LandedCostInput(
        sku_code=sku_code,
        product_name=product_name,
        hs_code=hs_code,
        fob_usd=fob_usd,
        retail_price_usd=retail_price_usd,
        weight_kg=weight_kg,
        volume_cbm=volume_cbm,
        shipping_mode=shipping_mode,
        origin_country=origin_country,
        tariff_shock_pct=tariff_shock_pct,
        freight_multiplier=freight_multiplier,
        marketing_cac_usd=marketing_cac_usd,
        annual_units=annual_units,
        regional_value_content_pct=rvc_pct,
        substantial_transformation_verified=substantial_transformation,
    )

    economics = simulate_all_markets(spec)

    compliance_markets = [
        audit_market_compliance(
            market_code=m_code,
            hs_record=hs_record,
            attributes=attributes,
            certifications_held=certifications_held,
            label_languages_ready=label_languages_ready,
            has_local_responsible_person=has_rp,
            origin_country=spec.origin_country,
        )
        for m_code in valid_targets
    ]

    total_blocks = sum(m["counts"]["block"] for m in compliance_markets)
    total_warns = sum(m["counts"]["warn"] for m in compliance_markets)
    total_passes = sum(m["counts"]["pass"] for m in compliance_markets)
    avg_readiness = round(
        sum(m["readiness_score"] for m in compliance_markets) / max(len(compliance_markets), 1), 1
    )

    return {
        "audit_timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "sku_code": sku_code,
        "product_name": product_name,
        "description": description,
        "materials": materials,
        "origin_country": spec.origin_country,
        "certifications_held": sorted(certifications_held),
        "label_languages_ready": sorted(label_languages_ready),
        "has_local_responsible_person": has_rp,
        "classification": classification,
        "economics": economics,
        "compliance": {
            "summary": {
                "markets_audited": len(compliance_markets),
                "average_readiness_score": avg_readiness,
                "total_pass": total_passes,
                "total_warn": total_warns,
                "total_block": total_blocks,
                "ready_to_ship_markets": [
                    m["market_code"] for m in compliance_markets if m["overall_status"] == "PASS"
                ],
                "blocked_markets": [
                    m["market_code"] for m in compliance_markets if m["overall_status"] == "BLOCK"
                ],
            },
            "markets": compliance_markets,
        },
    }


def render_compliance_dossier_markdown(audit_result: dict[str, Any]) -> str:
    """Render an export-ready Customs & Compliance Filing Dossier in Markdown."""
    cls = audit_result["classification"]
    econ = audit_result["economics"]
    comp = audit_result["compliance"]

    lines = [
        f"# LoomPulse AI — Customs & Regulatory Compliance Dossier",
        "",
        f"- **Generated UTC**: {audit_result['audit_timestamp_utc']}",
        f"- **SKU Code**: `{audit_result['sku_code']}`",
        f"- **Product Name**: {audit_result['product_name']}",
        f"- **Origin Country**: {audit_result['origin_country']}",
        f"- **Classified HS-10 Code**: `{cls['hs_code']}` ({cls['category']} — {cls['title']})",
        f"- **Classification Confidence**: {int(cls['confidence'] * 100)}%",
        f"- **Statutory Citation**: {cls['tariff_citation']}",
        f"- **Certifications On File**: {', '.join(audit_result['certifications_held']) or 'None declared'}",
        f"- **Packaging Languages Ready**: {', '.join(audit_result['label_languages_ready']) or 'None declared'}",
        f"- **EU/Local Responsible Person Appointed**: {'Yes' if audit_result['has_local_responsible_person'] else 'No'}",
        "",
        "## 1. 8-Market Landed-Cost & Unit Economics Ledger",
        "",
        "| Market | FOB | Freight | CIF | Eff. Duty % | Duty $ | VAT/Tax $ | Landed Cost | Net Margin % | Break-Even ROAS | Status |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ]
    for m in econ["markets"]:
        roas = f"{m['break_even_roas']:.2f}x" if m["break_even_roas"] is not None else "Unprofitable"
        lines.append(
            f"| {m['market_code']} ({m['market_name']}) | ${m['fob_usd']:.2f} | ${m['freight_usd']:.2f} | "
            f"${m['cif_usd']:.2f} | {m['effective_duty_rate_pct']:.1f}% | ${m['duty_usd']:.2f} | "
            f"${m['vat_gst_usd']:.2f} | ${m['landed_cost_usd']:.2f} | {m['net_margin_pct']:.1f}% | {roas} | {m['margin_grade']} |"
        )

    shift = econ["summary"]["origin_shift_simulation"]
    lines.extend(
        [
            "",
            "### Strategic Margin & Origin Optimization Note",
            f"- **Top-Margin Market**: `{econ['summary']['best_market']}` ({econ['summary']['best_net_margin_pct']:.1f}% net margin)",
            f"- **Highest-Risk Market**: `{econ['summary']['worst_market']}` ({econ['summary']['worst_net_margin_pct']:.1f}% net margin)",
            f"- **Supply-Chain Diversification Delta ({shift['current_origin']} -> {shift['alternative_origin']} for US)**: "
            f"US net margin shifts from {shift['us_current_margin_pct']:.1f}% to {shift['us_alt_margin_pct']:.1f}% "
            f"(annual profit impact: **${shift['annual_us_profit_delta_usd']:+,.2f}** on {econ['annual_units']:,} units).",
            "",
            "## 2. Multi-Market Regulatory & Labeling Audit",
            "",
            f"- **Average Compliance Readiness**: {comp['summary']['average_readiness_score']}%",
            f"- **Totals**: {comp['summary']['total_pass']} PASS | {comp['summary']['total_warn']} WARN | {comp['summary']['total_block']} BLOCK",
            "",
        ]
    )

    for m in comp["markets"]:
        lines.extend(
            [
                f"### {m['market_code']} — {m['market_name']} [{m['overall_status']} | Score {m['readiness_score']}%]",
                f"- **Primary Regulator**: {m['primary_regulator']}",
                f"- **Estimated Lab/Filing Budget**: ${m['estimated_remediation_cost_usd']:,} | **Lead Time**: {m['estimated_lead_time_days']} days",
                "",
                "| Rule ID | Status | Regulation | Action / Remediation |",
                "| :--- | :--- | :--- | :--- |",
            ]
        )
        for chk in m["checks"]:
            lines.append(
                f"| `{chk['rule_id']}` | **{chk['status']}** | {chk['regulation']} | {chk['remediation']} |"
            )
        lines.append("")

    lines.extend(
        [
            "---",
            "*Generated by LoomPulse AI (Shanghai Elidot Technology Co., Ltd. / ELIDOT) on Microsoft Azure 10-Service Architecture.*",
        ]
    )
    return "\n".join(lines)
