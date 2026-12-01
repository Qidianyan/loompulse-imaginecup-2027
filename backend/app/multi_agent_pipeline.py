"""LoomPulse AI — 4-Agent Autonomous Customs & BOM Orchestration Pipeline.

Orchestrates four traceable, independently timed Azure AI Agent stages over raw
commercial invoices and multi-SKU Bills of Materials (CSV, JSON, or plain invoice text):

  1. Agent 1 · Structured BOM & Invoice Parser (Azure Container Apps + Blob intake)
     Extracts and validates structured SKU line items (name, materials, unit price,
     quantity, origin, target market) and red-flags missing metadata.
  2. Agent 2 · WCO GRI 1–6 HS Classifier (Azure AI Foundry / OpenAI + AI Search)
     Reuses the 46-entry HS-10 schedule and optional hybrid LLM reasoning engine
     to emit 6/10-digit HS codes, WCO GRI legal citations, and confidence scores.
  3. Agent 3 · 8-Country FTA & Tariff Route Optimizer (Azure Container Apps Engine)
     Evaluates all 8 destination corridors (US, EU-DE, UK, JP, SA, AE, AU, MX) and
     preferential FTA origin pathways (USMCA, EVFTA, UKVFTA, CPTPP/RCEP with RVC rules) to quantify
     baseline duty vs. optimized landed duty and exact net USD savings (totalSavingsUsd).
  4. Agent 4 · Customs Audit & Compliance Verifier (Azure Key Vault + Cosmos DB)
     Audits AD/CVD anti-dumping exposure, restricted/hazmat rules, and WTO Art. 1
     undervaluation anomalies, sealing the audit record with a deterministic SHA-256 hash.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import math
import re
import time
from dataclasses import dataclass
from typing import Any

from .azure_adapters import HONEST_LOCAL_MODE
from .compliance_engine import audit_market_compliance, classify_hs_code
from .hs_knowledge import HS_BY_CODE, HSRecord, MARKET_ORDER, MARKETS
from .tariff_engine import LandedCostInput, calculate_market_economics, evaluate_fta_rvc_eligibility

MAX_PAYLOAD_BYTES = 512 * 1024  # 512 KB ceiling for synchronous invoice ingestion
MAX_LINE_ITEMS = 100

# Category unit-price floors (USD FOB) for WTO Customs Valuation Agreement Art. 1/17 undervaluation screening
UNDERVALUATION_FLOORS_USD: dict[str, float] = {
    "Consumer Electronics": 3.00,
    "Power & Batteries": 2.50,
    "Smart Home & Security": 4.00,
    "Smart Home Appliances": 6.00,
    "Computer Peripherals": 3.00,
    "LED & Smart Lighting": 2.50,
    "Outdoor & E-Mobility": 45.00,
    "Home & Office Furniture": 12.00,
    "Footwear": 3.50,
    "Apparel & Textiles": 1.80,
    "Kitchen & Drinkware": 1.50,
    "Toys & Juvenile": 1.50,
    "Beauty & Skincare": 1.20,
    "Personal Care Electronics": 3.50,
    "Health & Wellness Devices": 4.00,
}

# Explicit statutory Anti-Dumping / Countervailing Duty (AD/CVD) orders tracked by Agent 4
AD_CVD_WATCHLIST: dict[str, dict[str, Any]] = {
    "8711.60.0050": {
        "corridor": "EU-DE",
        "origin": "CN",
        "rate_pct": 62.1,
        "order_ref": "Commission Implementing Reg (EU) 2019/73 (CN E-Bikes AD/CVD up to 62.1%)",
        "severity": "CRITICAL",
    },
    "8504.40.9580": {
        "corridor": "US",
        "origin": "CN",
        "rate_pct": 50.0,
        "order_ref": "US Sec. 301 Solar 50% + Commerce Crystalline Silicon PV AD/CVD (A-570-979)",
        "severity": "CRITICAL",
    },
    "9404.21.0013": {
        "corridor": "US",
        "origin": "CN",
        "rate_pct": 100.0,
        "order_ref": "US DOC Mattresses from China AD Order A-570-092 (>100% cash deposit)",
        "severity": "CRITICAL",
    },
    "3406.00.0000": {
        "corridor": "US",
        "origin": "CN",
        "rate_pct": 108.3,
        "order_ref": "US DOC Petroleum Wax Candles AD Order A-570-504 (108.3% unless 100% soy scope ruling)",
        "severity": "CRITICAL",
    },
    "6912.00.4810": {
        "corridor": "EU-DE",
        "origin": "CN",
        "rate_pct": 36.1,
        "order_ref": "EU Reg (EU) 2019/1198 Ceramic Tableware & Kitchenware from China AD (13.1%-36.1%)",
        "severity": "HIGH",
    },
    "7323.93.0045": {
        "corridor": "US",
        "origin": "CN",
        "rate_pct": 25.0,
        "order_ref": "US Sec. 232 Steel Derivatives + Sec. 301 List 3 25% Melt-and-Pour Audit",
        "severity": "HIGH",
    },
}


class PipelineValidationError(ValueError):
    """Structured client-facing validation error (HTTP 400 or 422, never 500)."""

    def __init__(self, message: str, status_code: int = 422, code: str = "VALIDATION_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True)
class SampleInvoicePreset:
    sample_id: str
    title: str
    subtitle: str
    format: str  # csv | json | text
    filename: str
    target_market: str
    sku_count: int
    highlight_badge: str
    content: str


SAMPLE_INVOICES: tuple[SampleInvoicePreset, ...] = (
    SampleInvoicePreset(
        sample_id="fast_fashion_bom",
        title="Fast-Fashion Textile & Footwear BOM",
        subtitle="6-SKU apparel & sneaker container (high 16.5% to 28.6% MFN + Sec. 301 exposure)",
        format="csv",
        filename="elidot_ss27_fast_fashion_bom.csv",
        target_market="US",
        sku_count=6,
        highlight_badge="CSV · 6 SKUs",
        content=(
            "sku_code,product_name,materials,unit_price_usd,quantity,origin_country,target_market,weight_kg\n"
            "FF-TEE-101,100% Organic Cotton Knit Crewneck T-Shirt,100% combed organic cotton jersey 220gsm,5.40,4000,CN,US,0.24\n"
            "FF-HDY-102,Heavyweight Brushed Fleece Pullover Hoodie,80% cotton 20% recycled polyester fleece 420gsm,11.80,2500,CN,US,0.62\n"
            "FF-LEG-103,Performance Compression Activewear Yoga Leggings,78% nylon 22% elastane woven technical fabric,9.60,3200,CN,US,0.31\n"
            "FF-JKT-104,3-Layer Waterproof Breathable Shell Jacket,100% recycled nylon ripstop with ePTFE membrane,24.50,1800,CN,US,0.58\n"
            "FF-BAG-105,Technical Commuter Weatherproof Laptop Backpack,1680D ballistic nylon with YKK AquaGuard zippers,16.20,1500,CN,US,0.95\n"
            "FF-SNK-106,Cushioned Knit Athletic Running Sneakers,Engineered polyester mesh upper with EVA midsole,18.90,2200,CN,US,0.78"
        ),
    ),
    SampleInvoicePreset(
        sample_id="smart_hardware_12sku",
        title="Smart Hardware 12-SKU Mixed Packing List",
        subtitle="12-SKU IoT, GaN power & smart kitchen container (JSON ERP export)",
        format="json",
        filename="shenzhen_smart_hardware_12sku_packing.json",
        target_market="US",
        sku_count=12,
        highlight_badge="JSON · 12 SKUs",
        content=json.dumps(
            {
                "invoice_no": "INV-SZ-2027-0412",
                "exporter": "Shenzhen Apex Smart Devices Co., Ltd.",
                "incoterms": "FOB Shenzhen",
                "target_market": "US",
                "items": [
                    {
                        "sku_code": "HW-001",
                        "product_name": "PulseBuds Pro ANC Bluetooth 5.4 Wireless Earbuds",
                        "materials": "ABS housing, 450mAh Li-ion battery, BLE 5.4 SoC",
                        "unit_price_usd": 14.20,
                        "quantity": 1800,
                        "origin_country": "CN",
                        "weight_kg": 0.19,
                    },
                    {
                        "sku_code": "HW-002",
                        "product_name": "VoltCore 20000mAh Li-Ion Portable Power Bank 65W",
                        "materials": "21700 Li-ion cells, anodized aluminum enclosure",
                        "unit_price_usd": 16.50,
                        "quantity": 1500,
                        "origin_country": "CN",
                        "weight_kg": 0.46,
                    },
                    {
                        "sku_code": "HW-003",
                        "product_name": "VoltBrick 100W 3-Port GaN USB-C Wall Charger",
                        "materials": "GaN switching IC, UL94-V0 polycarbonate shell",
                        "unit_price_usd": 11.40,
                        "quantity": 2400,
                        "origin_country": "CN",
                        "weight_kg": 0.32,
                    },
                    {
                        "sku_code": "HW-004",
                        "product_name": "Sentinel 2K Smart Wi-Fi Indoor Security Camera",
                        "materials": "CMOS optical lens, Wi-Fi 6 RF module, ABS chassis",
                        "unit_price_usd": 15.80,
                        "quantity": 1200,
                        "origin_country": "CN",
                        "weight_kg": 0.38,
                    },
                    {
                        "sku_code": "HW-005",
                        "product_name": "Lumina Arc Smart RGB LED Desk Lamp",
                        "materials": "CNC aluminum arm, 24V LED array, Wi-Fi dimmer",
                        "unit_price_usd": 19.20,
                        "quantity": 900,
                        "origin_country": "CN",
                        "weight_kg": 1.15,
                    },
                    {
                        "sku_code": "HW-006",
                        "product_name": "SonicWave IPX7 Portable Bluetooth Smart Speaker 30W",
                        "materials": "Woven acoustic mesh, 3600mAh Li-ion battery, DSP",
                        "unit_price_usd": 17.60,
                        "quantity": 1100,
                        "origin_country": "CN",
                        "weight_kg": 0.72,
                    },
                    {
                        "sku_code": "HW-007",
                        "product_name": "KeyCraft 75% Hot-Swap Wireless Mechanical Keyboard",
                        "materials": "CNC aluminum frame, PBT keycaps, 4000mAh battery",
                        "unit_price_usd": 28.50,
                        "quantity": 850,
                        "origin_country": "CN",
                        "weight_kg": 1.05,
                    },
                    {
                        "sku_code": "HW-008",
                        "product_name": "GlideBot LiDAR Robotic Vacuum Cleaner 1200W",
                        "materials": "Brushless suction motor, 5200mAh Li-ion pack, Wi-Fi",
                        "unit_price_usd": 84.00,
                        "quantity": 400,
                        "origin_country": "CN",
                        "weight_kg": 4.40,
                    },
                    {
                        "sku_code": "HW-009",
                        "product_name": "AeroBrew Smart Wi-Fi Pour-Over Coffee Kettle 1200W",
                        "materials": "304 food-grade stainless steel, silicone seal, BLE",
                        "unit_price_usd": 22.40,
                        "quantity": 950,
                        "origin_country": "CN",
                        "weight_kg": 1.35,
                    },
                    {
                        "sku_code": "HW-010",
                        "product_name": "ChefForge 5.5L Digital Smart Air Fryer",
                        "materials": "Stainless heating element, PFAS-free ceramic basket",
                        "unit_price_usd": 29.80,
                        "quantity": 700,
                        "origin_country": "CN",
                        "weight_kg": 4.20,
                    },
                    {
                        "sku_code": "HW-011",
                        "product_name": "AeroPure HEPA H13 Smart Wi-Fi Air Purifier",
                        "materials": "Medical-grade HEPA H13 filter, brushless AC motor",
                        "unit_price_usd": 31.50,
                        "quantity": 650,
                        "origin_country": "CN",
                        "weight_kg": 3.10,
                    },
                    {
                        "sku_code": "HW-012",
                        "product_name": "CineCube Portable 1080p Smart Home Projector",
                        "materials": "LED optical engine, Wi-Fi 6 / Bluetooth 5.2 module",
                        "unit_price_usd": 52.00,
                        "quantity": 500,
                        "origin_country": "CN",
                        "weight_kg": 1.48,
                    },
                ],
            },
            indent=2,
        ),
    ),
    SampleInvoicePreset(
        sample_id="antidumping_high_tariff",
        title="High-Tariff & Anti-Dumping Risk Manifest",
        subtitle="5-SKU commercial invoice triggering EU 62.1% e-bike AD, US 50% solar & undervaluation flags",
        format="text",
        filename="commercial_invoice_ad_cvd_alert.txt",
        target_market="US",
        sku_count=5,
        highlight_badge="TEXT · AD/CVD Alert",
        content=(
            "COMMERCIAL INVOICE NO. CI-2027-9904 | INCOTERMS: FOB SHANGHAI\n"
            "LINE 1 | SKU: AD-EBK-01 | Product: Foldable Electric Commuter E-Bike 500W | Material: 6061 aluminum frame, 48V Li-ion battery | Qty: 180 | Unit Price: $295.00 | Origin: CN | Dest: EU-DE\n"
            "LINE 2 | SKU: AD-SOL-02 | Product: Portable Foldable 200W Off-Grid Solar Panel Kit | Material: Monocrystalline silicon photovoltaic cells, ETFE laminate | Qty: 600 | Unit Price: $68.00 | Origin: CN | Dest: US\n"
            "LINE 3 | SKU: AD-MAT-03 | Product: CertiPUR Memory Foam Cervical Mattress Topper | Material: Viscoelastic polyurethane foam, bamboo knit cover | Qty: 900 | Unit Price: $24.00 | Origin: CN | Dest: US\n"
            "LINE 4 | SKU: AD-CND-04 | Product: Aromatherapy Scented Wax Pillar Candle Set | Material: Blended paraffin and soy wax, cotton wick | Qty: 3500 | Unit Price: $3.20 | Origin: CN | Dest: US\n"
            "LINE 5 | SKU: AD-CER-05 | Product: Stoneware Ceramic Dinnerware Plate Set | Material: Glazed stoneware porcelain | Qty: 4000 | Unit Price: $0.85 | Origin: CN | Dest: EU-DE"
        ),
    ),
)

SAMPLE_INVOICES_BY_ID: dict[str, SampleInvoicePreset] = {s.sample_id: s for s in SAMPLE_INVOICES}


def list_sample_invoices() -> list[dict[str, Any]]:
    """Return metadata & preview payloads for the 3 built-in real cross-border invoice presets."""
    return [
        {
            "sample_id": s.sample_id,
            "title": s.title,
            "subtitle": s.subtitle,
            "format": s.format,
            "filename": s.filename,
            "target_market": s.target_market,
            "sku_count": s.sku_count,
            "highlight_badge": s.highlight_badge,
            "content": s.content,
        }
        for s in SAMPLE_INVOICES
    ]


def _parse_positive_float(raw: Any, field_name: str, line_no: int) -> float:
    if raw is None or isinstance(raw, (bool, dict, list, tuple, set)) or str(raw).strip() == "":
        raise PipelineValidationError(
            f"Line {line_no}: missing or invalid numeric field '{field_name}'.",
            status_code=422,
            code="INVALID_LINE_ITEM",
        )
    cleaned = re.sub(r"[$,\s]", "", str(raw))
    try:
        val = float(cleaned)
    except ValueError as exc:
        raise PipelineValidationError(
            f"Line {line_no}: invalid numeric value for '{field_name}' ({raw!r}).",
            status_code=422,
            code="INVALID_LINE_ITEM",
        ) from exc
    if not math.isfinite(val) or val <= 0.0:
        raise PipelineValidationError(
            f"Line {line_no}: '{field_name}' must be strictly positive (got {val}).",
            status_code=422,
            code="INVALID_LINE_ITEM",
        )
    return val


def _parse_positive_int(raw: Any, field_name: str, line_no: int) -> int:
    val = _parse_positive_float(raw, field_name, line_no)
    rounded = int(round(val))
    if rounded <= 0:
        raise PipelineValidationError(
            f"Line {line_no}: '{field_name}' must be a positive integer (got {raw!r}).",
            status_code=422,
            code="INVALID_LINE_ITEM",
        )
    return rounded


def _normalize_line_dict(
    raw_item: dict[str, Any],
    line_no: int,
    default_target_market: str,
) -> dict[str, Any]:
    lowered = {str(k).strip().lower(): v for k, v in raw_item.items() if k is not None}

    def _pick(*keys: str) -> Any:
        for k in keys:
            if k in lowered and lowered[k] is not None and str(lowered[k]).strip() != "":
                return lowered[k]
        return None

    sku_raw = _pick("sku_code", "sku", "item_code", "part_no", "id")
    name_raw = _pick("product_name", "product", "description", "item", "name", "goods")
    mat_raw = _pick("materials", "material", "composition", "bom", "spec")
    price_raw = _pick("unit_price_usd", "fob_usd", "unit_price", "price", "fob", "value_usd")
    qty_raw = _pick("quantity", "qty", "units", "pcs", "count")
    origin_raw = _pick("origin_country", "origin", "coo", "country_of_origin")
    dest_raw = _pick("target_market", "destination_market", "destination", "dest", "market")
    weight_raw = _pick("weight_kg", "weight", "unit_weight_kg")
    hs_raw = _pick("hs_code", "declared_hs", "hts")

    if not name_raw:
        raise PipelineValidationError(
            f"Line {line_no}: missing required 'product_name' / item description.",
            status_code=422,
            code="INVALID_LINE_ITEM",
        )

    unit_price = _parse_positive_float(price_raw, "unit_price_usd", line_no)
    quantity = _parse_positive_int(qty_raw if qty_raw is not None else 100, "quantity", line_no)

    weight_kg = 0.65
    if weight_raw is not None:
        weight_kg = _parse_positive_float(weight_raw, "weight_kg", line_no)

    missing_fields: list[str] = []
    anomalies: list[str] = []

    if not sku_raw:
        sku_code = f"LINE-{line_no:03d}"
        missing_fields.append("sku_code")
    else:
        sku_code = str(sku_raw).strip()

    if not mat_raw:
        materials = ""
        missing_fields.append("materials")
        anomalies.append("Missing material composition (required for WCO GRI 3(b) essential-character audit)")
    else:
        materials = str(mat_raw).strip()

    if not origin_raw:
        origin_country = "CN"
        missing_fields.append("origin_country")
        anomalies.append("Missing Country of Origin (COO) — defaulted to CN pending Certificate of Origin")
    else:
        origin_country = str(origin_raw).strip().upper()
        if len(origin_country) > 3:
            origin_map = {
                "CHINA": "CN",
                "VIETNAM": "VN",
                "MEXICO": "MX",
                "INDIA": "IN",
                "MALAYSIA": "MY",
                "THAILAND": "TH",
                "GERMANY": "DE",
                "JAPAN": "JP",
            }
            origin_country = origin_map.get(origin_country, origin_country[:2])

    target_market = str(dest_raw or default_target_market or "US").strip().upper()
    if target_market in {"EU", "DE", "GERMANY"}:
        target_market = "EU-DE"
    if target_market not in MARKETS:
        target_market = "US"

    if qty_raw is None:
        missing_fields.append("quantity")
        anomalies.append("Quantity omitted — simulated with 100-unit baseline batch")

    line_value_usd = round(unit_price * quantity, 2)
    return {
        "line_no": line_no,
        "sku_code": sku_code,
        "product_name": str(name_raw).strip(),
        "materials": materials,
        "unit_price_usd": round(unit_price, 2),
        "quantity": quantity,
        "line_value_usd": line_value_usd,
        "origin_country": origin_country,
        "target_market": target_market,
        "weight_kg": round(weight_kg, 3),
        "declared_hs_code": str(hs_raw).strip() if hs_raw else "",
        "missing_fields": missing_fields,
        "anomalies": anomalies,
    }


def _detect_format(content: str, declared_format: str, filename: str) -> str:
    fmt = declared_format.strip().lower()
    if fmt in {"csv", "json", "text", "txt"}:
        return "text" if fmt == "txt" else fmt
    fname = filename.strip().lower()
    if fname.endswith(".json"):
        return "json"
    if fname.endswith(".csv"):
        return "csv"
    if fname.endswith(".txt") or fname.endswith(".inv"):
        return "text"
    stripped = content.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        return "json"
    first_line = stripped.splitlines()[0] if stripped.splitlines() else ""
    if "," in first_line and any(
        tok in first_line.lower() for tok in ("sku", "product", "item", "price", "fob", "qty", "quantity")
    ):
        return "csv"
    return "text"


def _parse_json_document(content: str, default_target_market: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise PipelineValidationError(
            f"Malformed JSON commercial invoice: {exc.msg} (line {exc.lineno}, col {exc.colno}).",
            status_code=422,
            code="MALFORMED_DOCUMENT",
        ) from exc

    doc_meta: dict[str, Any] = {}
    if isinstance(parsed, list):
        raw_items = parsed
    elif isinstance(parsed, dict):
        doc_meta = {
            "invoice_no": str(parsed.get("invoice_no") or parsed.get("document_id") or "").strip(),
            "exporter": str(parsed.get("exporter") or parsed.get("supplier") or "").strip(),
            "incoterms": str(parsed.get("incoterms") or "FOB").strip(),
        }
        if not default_target_market and parsed.get("target_market"):
            default_target_market = str(parsed["target_market"]).strip().upper()
        raw_items = parsed.get("items") or parsed.get("lines") or parsed.get("skus")
        if not isinstance(raw_items, list):
            raise PipelineValidationError(
                "JSON document must contain an array under 'items', 'lines', or 'skus' (or be a top-level array).",
                status_code=422,
                code="MALFORMED_DOCUMENT",
            )
    else:
        raise PipelineValidationError(
            "JSON document must be an object or array of line items.",
            status_code=422,
            code="MALFORMED_DOCUMENT",
        )

    if not raw_items:
        raise PipelineValidationError(
            "JSON invoice contains zero SKU line items.",
            status_code=422,
            code="EMPTY_LINE_ITEMS",
        )
    if len(raw_items) > MAX_LINE_ITEMS:
        raise PipelineValidationError(
            f"Invoice exceeds synchronous limit of {MAX_LINE_ITEMS} SKU lines (received {len(raw_items)}).",
            status_code=422,
            code="PAYLOAD_TOO_LARGE",
        )

    items: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_items, start=1):
        if not isinstance(entry, dict):
            raise PipelineValidationError(
                f"Line {idx}: each JSON item must be an object.",
                status_code=422,
                code="MALFORMED_DOCUMENT",
            )
        items.append(_normalize_line_dict(entry, idx, default_target_market))
    return items, doc_meta


def _parse_csv_document(content: str, default_target_market: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cleaned_content = content.lstrip("\ufeff")
    lines = [ln for ln in cleaned_content.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise PipelineValidationError(
            "CSV invoice must include a header row and at least one SKU data row.",
            status_code=422,
            code="MALFORMED_DOCUMENT",
        )
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    if not reader.fieldnames:
        raise PipelineValidationError(
            "Malformed CSV: missing header columns.",
            status_code=422,
            code="MALFORMED_DOCUMENT",
        )
    headers_lower = {h.lstrip("\ufeff").strip().lower() for h in reader.fieldnames if h}
    has_name_col = bool(headers_lower & {"product_name", "product", "description", "item", "name", "goods"})
    has_price_col = bool(headers_lower & {"unit_price_usd", "fob_usd", "unit_price", "price", "fob", "value_usd"})
    if not (has_name_col and has_price_col):
        raise PipelineValidationError(
            "Malformed CSV: headers must include a product column (e.g. product_name) and price column (e.g. unit_price_usd or fob_usd).",
            status_code=422,
            code="MALFORMED_DOCUMENT",
        )

    items: list[dict[str, Any]] = []
    line_idx = 0
    try:
        for row in reader:
            if None in row and row[None]:
                raise PipelineValidationError(
                    f"Line {line_idx + 1}: malformed CSV column count (extra unquoted commas detected).",
                    status_code=422,
                    code="MALFORMED_DOCUMENT",
                )
            # Skip Excel-exported trailing blank rows consisting solely of empty commas
            if all(not (str(v).strip() if v is not None else "") for k, v in row.items() if k is not None):
                continue
            line_idx += 1
            if line_idx > MAX_LINE_ITEMS:
                raise PipelineValidationError(
                    f"CSV exceeds synchronous limit of {MAX_LINE_ITEMS} SKU lines.",
                    status_code=422,
                    code="PAYLOAD_TOO_LARGE",
                )
            items.append(_normalize_line_dict(row, line_idx, default_target_market))
    except csv.Error as exc:
        raise PipelineValidationError(
            f"Malformed CSV syntax: {exc}",
            status_code=422,
            code="MALFORMED_DOCUMENT",
        ) from exc

    if not items:
        raise PipelineValidationError(
            "CSV contains zero parseable SKU line items.",
            status_code=422,
            code="EMPTY_LINE_ITEMS",
        )
    return items, {"incoterms": "FOB"}


def _parse_invoice_text_document(content: str, default_target_market: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw_lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    doc_meta: dict[str, Any] = {"incoterms": "FOB"}
    items: list[dict[str, Any]] = []

    inv_match = re.search(r"INVOICE\s*(?:NO\.?|#)?\s*[:#]?\s*([A-Z0-9\-]+)", content, flags=re.IGNORECASE)
    if inv_match:
        doc_meta["invoice_no"] = inv_match.group(1).strip()

    line_no = 0
    for ln in raw_lines:
        # Skip pure header/banner lines without price or SKU/Product fields
        upper = ln.upper()
        if (upper.startswith("COMMERCIAL INVOICE") or upper.startswith("PACKING LIST")) and "|" in ln and "PRODUCT:" not in upper:
            continue

        parsed_fields: dict[str, Any] = {}
        if "|" in ln:
            parts = [p.strip() for p in ln.split("|") if p.strip()]
            key_val_hits = 0
            for part in parts:
                if ":" in part:
                    k, v = part.split(":", 1)
                    k_norm = re.sub(r"[^a-z0-9]+", "_", k.strip().lower()).strip("_")
                    v_clean = v.strip()
                    if k_norm in {"sku", "sku_code", "item_code"}:
                        parsed_fields["sku_code"] = v_clean
                        key_val_hits += 1
                    elif k_norm in {"product", "product_name", "item", "description", "goods"}:
                        parsed_fields["product_name"] = v_clean
                        key_val_hits += 1
                    elif k_norm in {"material", "materials", "composition", "bom"}:
                        parsed_fields["materials"] = v_clean
                        key_val_hits += 1
                    elif k_norm in {"qty", "quantity", "units", "pcs"}:
                        parsed_fields["quantity"] = re.sub(r"[^0-9.\-]", "", v_clean)
                        key_val_hits += 1
                    elif k_norm in {"unit_price", "unit_price_usd", "price", "fob", "fob_usd"}:
                        parsed_fields["unit_price_usd"] = v_clean
                        key_val_hits += 1
                    elif k_norm in {"origin", "coo", "origin_country"}:
                        parsed_fields["origin_country"] = v_clean
                        key_val_hits += 1
                    elif k_norm in {"dest", "destination", "market", "target_market"}:
                        parsed_fields["target_market"] = v_clean
                        key_val_hits += 1
                    elif k_norm in {"weight", "weight_kg"}:
                        parsed_fields["weight_kg"] = re.sub(r"[^0-9.\-]", "", v_clean)
                        key_val_hits += 1
            if key_val_hits == 0 and len(parts) >= 3:
                # Positional pipe line: SKU | Product | Qty | Price | Origin
                parsed_fields["sku_code"] = parts[0]
                parsed_fields["product_name"] = parts[1]
                for p in parts[2:]:
                    if "$" in p:
                        parsed_fields["unit_price_usd"] = p
                    elif re.fullmatch(r"\d+", p):
                        parsed_fields["quantity"] = p
                    elif re.fullmatch(r"[A-Za-z]{2}", p):
                        parsed_fields["origin_country"] = p
        else:
            # Free-form invoice row e.g.: "1. 100W GaN Charger - 500 pcs @ $11.50, Origin: CN, Material: PCBA"
            price_m = re.search(r"(?:@\s*)?(-?)(?:USD|\$)\s*(-?\d+(?:\.\d+)?)", ln, flags=re.IGNORECASE)
            qty_m = re.search(r"(-?\d+)\s*(?:pcs|units|sets|pairs|ea)\b", ln, flags=re.IGNORECASE)
            origin_m = re.search(r"origin\s*[:=]?\s*([A-Za-z]{2})\b", ln, flags=re.IGNORECASE)
            mat_m = re.search(r"material(?:s)?\s*[:=]\s*([^,;|]+)", ln, flags=re.IGNORECASE)
            if price_m:
                name_part = re.split(r"\s*[-—@|]\s*|\bqty\b|\b-?\d+\s*(?:pcs|units)\b", ln, maxsplit=1, flags=re.IGNORECASE)[0]
                name_part = re.sub(r"^\d+[\.)]\s*", "", name_part).strip(" ,;-")
                parsed_fields["product_name"] = name_part
                sign_prefix = "-" if price_m.group(1) == "-" and not price_m.group(2).startswith("-") else ""
                parsed_fields["unit_price_usd"] = f"{sign_prefix}{price_m.group(2)}"
                if qty_m:
                    parsed_fields["quantity"] = qty_m.group(1)
                if origin_m:
                    parsed_fields["origin_country"] = origin_m.group(1).upper()
                if mat_m:
                    parsed_fields["materials"] = mat_m.group(1).strip()

        if parsed_fields:
            line_no += 1
            if line_no > MAX_LINE_ITEMS:
                raise PipelineValidationError(
                    f"Invoice text exceeds synchronous limit of {MAX_LINE_ITEMS} SKU lines.",
                    status_code=422,
                    code="PAYLOAD_TOO_LARGE",
                )
            items.append(_normalize_line_dict(parsed_fields, line_no, default_target_market))

    if not items:
        raise PipelineValidationError(
            "Unable to extract structured SKU lines from invoice text. Include Product and Unit Price (e.g. 'Product: 100W GaN Charger | Qty: 500 | Unit Price: $11.40 | Origin: CN').",
            status_code=422,
            code="MALFORMED_DOCUMENT",
        )
    return items, doc_meta


def _select_wco_gri_rule(item: dict[str, Any], rec: HSRecord, cls: dict[str, Any]) -> str:
    """Assign precise WCO General Rules of Interpretation (GRI 1–6) citation."""
    materials_lower = (item.get("materials") or "").lower()
    if item.get("declared_hs_code") and item["declared_hs_code"] == rec.hs_code:
        return f"WCO GRI 1 & GRI 6 (Exact subheading verification: Heading {rec.hs_code[:4]})"
    if any(sep in materials_lower for sep in ("%", "blended", "composite", "with", "housing", "frame")):
        return f"WCO GRI 1, GRI 3(b) Essential Character & GRI 6 (Subheading {rec.hs_code[:7]})"
    if "foldable" in item["product_name"].lower() or "kit" in item["product_name"].lower():
        return f"WCO GRI 2(a) Unassembled/Kit & GRI 3(b) Essential Character (Heading {rec.hs_code[:4]})"
    if cls["confidence"] >= 0.90:
        return f"WCO GRI 1 Terms of Heading & GRI 6 Subheading Determination (Heading {rec.hs_code[:4]})"
    return f"WCO GRI 1 & GRI 3(c) / GRI 6 Best-Fit Heading ({rec.hs_code[:4]})"


def _optimize_line_fta_route(
    item: dict[str, Any],
    hs_record: HSRecord,
) -> dict[str, Any]:
    """Compare baseline origin duty vs. preferential FTA origin pathways & all 8 corridors."""
    target_mkt = item["target_market"]
    qty = item["quantity"]
    unit_fob = item["unit_price_usd"]
    retail_est = round(max(unit_fob * 3.6, unit_fob + 18.0), 2)
    weight = item["weight_kg"]

    baseline_spec = LandedCostInput(
        sku_code=item["sku_code"],
        product_name=item["product_name"],
        hs_code=hs_record.hs_code,
        fob_usd=unit_fob,
        retail_price_usd=retail_est,
        weight_kg=weight,
        volume_cbm=round(max(0.002, weight * 0.0055), 4),
        shipping_mode="ocean",
        origin_country=item["origin_country"],
        annual_units=qty,
    )
    baseline_econ = calculate_market_economics(baseline_spec, hs_record, target_mkt)
    baseline_duty_rate_pct = baseline_econ["effective_duty_rate_pct"]
    baseline_duty_usd = round(baseline_econ["duty_usd"] * qty, 2)
    baseline_landed_total_usd = round(baseline_econ["landed_cost_usd"] * qty, 2)

    # Evaluate lawful FTA preferential origins for the SAME target market
    candidate_origins: list[tuple[str, str]] = [
        (item["origin_country"], f"Current Origin ({item['origin_country']} → {target_mkt} MFN/Statutory)"),
    ]
    if target_mkt == "US":
        candidate_origins.extend(
            [
                ("MX", "USMCA Preferential Origin (MX → US: 0% MFN + 0% Sec. 301)"),
                ("VN", "Vietnam Non-301 Supply Diversification (VN → US: 0% Sec. 301)"),
            ]
        )
    elif target_mkt == "EU-DE":
        candidate_origins.extend(
            [
                ("VN", "EU/Vietnam Free Trade Agreement (EVFTA: 65% MFN Cut + 0% CN AD/CVD)"),
                ("MX", "EU/Mexico Global Agreement / Non-CN Origin (0% CN AD/CVD)"),
            ]
        )
    elif target_mkt == "UK":
        candidate_origins.append(("VN", "UK/Vietnam FTA (UKVFTA: 65% MFN Cut)"))
    elif target_mkt in {"JP", "AU"}:
        candidate_origins.append(("VN", f"CPTPP / RCEP Preferential Origin (VN → {target_mkt}: 75% MFN Cut)"))
    else:
        candidate_origins.append(("VN", f"ASEAN / Non-Surcharge Origin (VN → {target_mkt})"))

    best_origin = item["origin_country"]
    best_fta_label = candidate_origins[0][1]
    best_duty_rate_pct = baseline_duty_rate_pct
    best_duty_usd = baseline_duty_usd
    best_landed_total_usd = baseline_landed_total_usd

    seen_origins: set[str] = set()
    for cand_origin, fta_label in candidate_origins:
        if cand_origin in seen_origins:
            continue
        seen_origins.add(cand_origin)
        cand_spec = LandedCostInput(
            sku_code=item["sku_code"],
            product_name=item["product_name"],
            hs_code=hs_record.hs_code,
            fob_usd=unit_fob,
            retail_price_usd=retail_est,
            weight_kg=weight,
            volume_cbm=round(max(0.002, weight * 0.0055), 4),
            shipping_mode="ocean",
            origin_country=cand_origin,
            annual_units=qty,
        )
        cand_econ = calculate_market_economics(cand_spec, hs_record, target_mkt)
        cand_duty_usd = round(cand_econ["duty_usd"] * qty, 2)
        if cand_duty_usd < best_duty_usd - 0.01:
            best_origin = cand_origin
            best_fta_label = fta_label
            best_duty_rate_pct = cand_econ["effective_duty_rate_pct"]
            best_duty_usd = cand_duty_usd
            best_landed_total_usd = round(cand_econ["landed_cost_usd"] * qty, 2)

    # Also compute all 8 destination corridors for baseline origin to find best low-duty market
    eight_corridors: list[dict[str, Any]] = []
    for mkt_code in MARKET_ORDER:
        m_econ = calculate_market_economics(baseline_spec, hs_record, mkt_code)
        eight_corridors.append(
            {
                "market_code": mkt_code,
                "effective_duty_rate_pct": m_econ["effective_duty_rate_pct"],
                "line_duty_usd": round(m_econ["duty_usd"] * qty, 2),
                "line_landed_usd": round(m_econ["landed_cost_usd"] * qty, 2),
            }
        )
    lowest_duty_corridor = min(eight_corridors, key=lambda c: (c["line_duty_usd"], c["market_code"]))

    line_savings_usd = round(max(0.0, baseline_duty_usd - best_duty_usd), 2)
    rvc_eval = evaluate_fta_rvc_eligibility(best_origin, target_mkt)
    return {
        "target_market": target_mkt,
        "baseline_origin": item["origin_country"],
        "recommended_origin": best_origin,
        "fta_program": best_fta_label,
        "rvc_required_pct": rvc_eval["rvc_required_pct"],
        "rvc_qualified": rvc_eval["rvc_qualified"],
        "origin_rule_citation": rvc_eval["origin_rule_citation"],
        "original_duty_rate_pct": baseline_duty_rate_pct,
        "optimized_duty_rate_pct": best_duty_rate_pct,
        "original_duty_usd": baseline_duty_usd,
        "optimized_duty_usd": best_duty_usd,
        "savings_usd": line_savings_usd,
        "original_landed_total_usd": baseline_landed_total_usd,
        "optimized_landed_total_usd": best_landed_total_usd,
        "lowest_duty_corridor": lowest_duty_corridor["market_code"],
        "lowest_duty_corridor_rate_pct": lowest_duty_corridor["effective_duty_rate_pct"],
        "corridor_breakdown": eight_corridors,
    }


def _audit_line_customs_risks(
    item: dict[str, Any],
    hs_record: HSRecord,
    detected_attrs: list[str],
    tariff_opt: dict[str, Any],
) -> dict[str, Any]:
    """Run Agent 4 anti-dumping, restricted-goods, statutory compliance, and undervaluation verification."""
    findings: list[dict[str, str]] = []
    origin = item["origin_country"]
    target_mkt = item["target_market"]

    # 1. Anti-Dumping / Countervailing Duty (AD/CVD) Watchlist
    ad_rule = AD_CVD_WATCHLIST.get(hs_record.hs_code)
    if ad_rule and origin == ad_rule["origin"]:
        findings.append(
            {
                "category": "ANTI_DUMPING",
                "severity": ad_rule["severity"],
                "code": f"ADCVD-{hs_record.hs_code.replace('.', '')[:6]}",
                "message": (
                    f"{ad_rule['order_ref']} triggered for {origin}-origin shipment "
                    f"(exposure up to {ad_rule['rate_pct']:.1f}% in {ad_rule['corridor']})."
                ),
            }
        )
    elif tariff_opt["original_duty_rate_pct"] >= 30.0:
        findings.append(
            {
                "category": "HIGH_TARIFF_ALERT",
                "severity": "HIGH",
                "code": f"TARIFF-{target_mkt}",
                "message": (
                    f"Combined {target_mkt} import tariff is {tariff_opt['original_duty_rate_pct']:.1f}% "
                    f"(MFN + additional duties); evaluate {tariff_opt['fta_program']}."
                ),
            }
        )

    # 2. WTO Valuation Agreement Art. 1 & 17 Undervaluation / Low-Declaration Audit
    floor_usd = UNDERVALUATION_FLOORS_USD.get(hs_record.category, 1.50)
    if item["unit_price_usd"] < floor_usd:
        findings.append(
            {
                "category": "UNDERVALUATION_RISK",
                "severity": "CRITICAL",
                "code": "WTO-VAL-ART17",
                "message": (
                    f"Declared unit FOB ${item['unit_price_usd']:.2f} is below customs reference floor "
                    f"(${floor_usd:.2f} for {hs_record.category}) — high risk of CBP CF-28 / EU Zoll valuation hold."
                ),
            }
        )

    # 3. Restricted / Hazmat / Forced-Labor / Safety Regime Flags
    attr_set = set(detected_attrs)
    if "hazmat_un3480" in attr_set:
        findings.append(
            {
                "category": "RESTRICTED_HAZMAT",
                "severity": "HIGH",
                "code": "IATA-UN3480",
                "message": "Class 9 Lithium-Ion UN3480 dangerous goods: UN38.3 test summary & MSDS required prior to vessel loading.",
            }
        )
    if "textile_apparel" in attr_set and origin == "CN" and target_mkt == "US":
        findings.append(
            {
                "category": "FORCED_LABOR_TRACE",
                "severity": "HIGH",
                "code": "US-UFLPA-COTTON",
                "message": "US UFLPA high-priority textile sector: retain yarn-to-gin fiber origin chain-of-custody records.",
            }
        )
    if "children_product" in attr_set:
        findings.append(
            {
                "category": "SAFETY_MANDATE",
                "severity": "HIGH",
                "code": "CPSIA-EN71",
                "message": "Juvenile SKU requires third-party ISO 17025 lab test reports (US CPSIA CPC / EU EN 71).",
            }
        )

    # 4. Missing Commercial Invoice Metadata from Agent 1
    if item["missing_fields"]:
        findings.append(
            {
                "category": "INVOICE_ANOMALY",
                "severity": "WARN",
                "code": "DOC-MISSING-META",
                "message": f"Missing commercial invoice fields: {', '.join(item['missing_fields'])}.",
            }
        )

    # 5. Deterministic Destination Market Statutory Gate
    mkt_audit = audit_market_compliance(
        market_code=target_mkt,
        hs_record=hs_record,
        attributes=attr_set,
        certifications_held=set(),
        label_languages_ready={"English"},
        has_local_responsible_person=False,
        origin_country=origin,
    )

    if any(f["severity"] == "CRITICAL" for f in findings):
        risk_level = "CRITICAL"
    elif any(f["severity"] == "HIGH" for f in findings) or mkt_audit["counts"]["block"] >= 2:
        risk_level = "HIGH"
    elif findings or mkt_audit["counts"]["block"] > 0:
        risk_level = "WATCH"
    else:
        risk_level = "CLEAR"

    return {
        "risk_level": risk_level,
        "findings": findings,
        "compliance_blocks": mkt_audit["counts"]["block"],
        "compliance_warns": mkt_audit["counts"]["warn"],
        "compliance_readiness_pct": mkt_audit["readiness_score"],
        "primary_regulator": mkt_audit["primary_regulator"],
    }


def run_multi_agent_bom_pipeline(
    content: str,
    filename: str = "commercial_invoice.csv",
    doc_format: str = "auto",
    default_target_market: str = "",
    use_llm: bool = False,
    azure_hub: Any | None = None,
) -> dict[str, Any]:
    """Execute the full 4-Agent Autonomous Azure Customs & BOM Orchestration Pipeline."""
    if not isinstance(content, str) or not content.lstrip("\ufeff").strip():
        raise PipelineValidationError(
            "Invoice/BOM content cannot be empty. Upload a CSV, JSON, or commercial invoice text file.",
            status_code=400,
            code="EMPTY_INPUT",
        )
    content = content.lstrip("\ufeff")
    raw_bytes = content.encode("utf-8")
    if len(raw_bytes) > MAX_PAYLOAD_BYTES:
        raise PipelineValidationError(
            f"Uploaded file exceeds maximum allowed size of {MAX_PAYLOAD_BYTES // 1024} KB ({len(raw_bytes) // 1024} KB provided).",
            status_code=422,
            code="PAYLOAD_TOO_LARGE",
        )

    pipeline_t0 = time.perf_counter()
    detected_format = _detect_format(content, doc_format, filename)

    # =========================================================================
    # AGENT 1 · Structured BOM & Invoice Parser
    # =========================================================================
    a1_t0 = time.perf_counter()
    if detected_format == "json":
        parsed_items, doc_meta = _parse_json_document(content, default_target_market)
    elif detected_format == "csv":
        parsed_items, doc_meta = _parse_csv_document(content, default_target_market)
    else:
        parsed_items, doc_meta = _parse_invoice_text_document(content, default_target_market)
    a1_ms = round((time.perf_counter() - a1_t0) * 1000.0, 2)

    total_units = sum(it["quantity"] for it in parsed_items)
    total_declared_value = round(sum(it["line_value_usd"] for it in parsed_items), 2)
    anomaly_lines = sum(1 for it in parsed_items if it["missing_fields"] or it["anomalies"])

    # =========================================================================
    # AGENT 2 · WCO GRI 1–6 HS Classifier
    # =========================================================================
    a2_t0 = time.perf_counter()
    classifications: list[dict[str, Any]] = []
    llm_summary: dict[str, Any] | None = None

    for item in parsed_items:
        cls = classify_hs_code(
            product_name=item["product_name"],
            description="",
            materials=item["materials"],
            preferred_hs_code=item["declared_hs_code"],
        )
        rec = HS_BY_CODE[cls["hs_code"]]
        gri_rule = _select_wco_gri_rule(item, rec, cls)
        classifications.append(
            {
                "hs_code": rec.hs_code,
                "hs6_code": rec.hs_code[:7],
                "hs_title": rec.title,
                "category": rec.category,
                "confidence": cls["confidence"],
                "gri_rule": gri_rule,
                "tariff_citation": rec.tariff_citation,
                "matched_signals": cls["matched_signals"][:4],
                "detected_attributes": cls["detected_attributes"],
            }
        )

    search_meta: dict[str, Any] = {"provider": "local-deterministic-hs-index", "hits": 0, "results": []}
    if azure_hub is not None and parsed_items:
        try:
            search_meta = azure_hub.query_tariff_search_index(parsed_items[0]["product_name"])
        except Exception:
            search_meta = {"provider": "local-deterministic-hs-index", "hits": 0, "results": []}

    if use_llm and parsed_items:
        try:
            try:
                from llm_engine import analyze_sku_with_llm
            except ImportError:
                from ..llm_engine import analyze_sku_with_llm

            lead_item = parsed_items[0]
            lead_cls = classifications[0]
            llm_summary = analyze_sku_with_llm(
                product_name=lead_item["product_name"],
                description=lead_item["materials"],
                materials=lead_item["materials"],
                origin_country=lead_item["origin_country"],
                baseline_hs=lead_cls["hs_code"],
                baseline_title=lead_cls["hs_title"],
                timeout_sec=15.0,
            )
        except (ImportError, OSError, ValueError, RuntimeError, KeyError):
            llm_summary = None

    a2_ms = round((time.perf_counter() - a2_t0) * 1000.0, 2)
    avg_confidence = round(sum(c["confidence"] for c in classifications) / len(classifications), 3)

    # =========================================================================
    # AGENT 3 · 8-Country FTA & Tariff Route Optimizer
    # =========================================================================
    a3_t0 = time.perf_counter()
    optimizations: list[dict[str, Any]] = []
    corridor_totals: dict[str, dict[str, float]] = {
        m: {"duty_usd": 0.0, "landed_usd": 0.0, "rate_sum": 0.0} for m in MARKET_ORDER
    }

    for item, cls_info in zip(parsed_items, classifications):
        rec = HS_BY_CODE[cls_info["hs_code"]]
        opt = _optimize_line_fta_route(item, rec)
        optimizations.append(opt)
        for c in opt["corridor_breakdown"]:
            bucket = corridor_totals[c["market_code"]]
            bucket["duty_usd"] += c["line_duty_usd"]
            bucket["landed_usd"] += c["line_landed_usd"]
            bucket["rate_sum"] += c["effective_duty_rate_pct"]

    total_original_duty = round(sum(o["original_duty_usd"] for o in optimizations), 2)
    total_optimized_duty = round(sum(o["optimized_duty_usd"] for o in optimizations), 2)
    total_savings_usd = round(total_original_duty - total_optimized_duty, 2)
    savings_pct = round((total_savings_usd / total_original_duty) * 100.0, 1) if total_original_duty > 0 else 0.0

    corridor_summary = [
        {
            "market_code": m,
            "market_name": MARKETS[m].name,
            "total_duty_usd": round(corridor_totals[m]["duty_usd"], 2),
            "total_landed_usd": round(corridor_totals[m]["landed_usd"], 2),
            "avg_duty_rate_pct": round(corridor_totals[m]["rate_sum"] / len(parsed_items), 2),
        }
        for m in MARKET_ORDER
    ]
    a3_ms = round((time.perf_counter() - a3_t0) * 1000.0, 2)

    # =========================================================================
    # AGENT 4 · Customs Audit & Compliance Verifier (+ Deterministic SHA-256)
    # =========================================================================
    a4_t0 = time.perf_counter()
    verifications: list[dict[str, Any]] = []
    all_findings: list[dict[str, Any]] = []

    for item, cls_info, opt in zip(parsed_items, classifications, optimizations):
        rec = HS_BY_CODE[cls_info["hs_code"]]
        ver = _audit_line_customs_risks(item, rec, cls_info["detected_attributes"], opt)
        verifications.append(ver)
        for f in ver["findings"]:
            all_findings.append({"line_no": item["line_no"], "sku_code": item["sku_code"], **f})

    critical_count = sum(1 for f in all_findings if f["severity"] == "CRITICAL")
    high_count = sum(1 for f in all_findings if f["severity"] == "HIGH")
    warn_count = sum(1 for f in all_findings if f["severity"] == "WARN")
    ad_cvd_hits = sum(1 for f in all_findings if f["category"] == "ANTI_DUMPING")
    underval_hits = sum(1 for f in all_findings if f["category"] == "UNDERVALUATION_RISK")

    # Assemble per-line consolidated ledger
    line_results: list[dict[str, Any]] = []
    for item, cls_info, opt, ver in zip(parsed_items, classifications, optimizations, verifications):
        line_results.append(
            {
                "line_no": item["line_no"],
                "sku_code": item["sku_code"],
                "product_name": item["product_name"],
                "materials": item["materials"],
                "unit_price_usd": item["unit_price_usd"],
                "quantity": item["quantity"],
                "line_value_usd": item["line_value_usd"],
                "origin_country": item["origin_country"],
                "target_market": item["target_market"],
                "missing_fields": item["missing_fields"],
                "anomalies": item["anomalies"],
                "hs_code": cls_info["hs_code"],
                "hs6_code": cls_info["hs6_code"],
                "hs_title": cls_info["hs_title"],
                "category": cls_info["category"],
                "gri_rule": cls_info["gri_rule"],
                "confidence": cls_info["confidence"],
                "tariff_citation": cls_info["tariff_citation"],
                "original_duty_rate_pct": opt["original_duty_rate_pct"],
                "optimized_duty_rate_pct": opt["optimized_duty_rate_pct"],
                "original_duty_usd": opt["original_duty_usd"],
                "optimized_duty_usd": opt["optimized_duty_usd"],
                "savings_usd": opt["savings_usd"],
                "recommended_origin": opt["recommended_origin"],
                "fta_program": opt["fta_program"],
                "rvc_required_pct": opt["rvc_required_pct"],
                "rvc_qualified": opt["rvc_qualified"],
                "origin_rule_citation": opt["origin_rule_citation"],
                "lowest_duty_corridor": opt["lowest_duty_corridor"],
                "risk_level": ver["risk_level"],
                "risk_findings": ver["findings"],
                "compliance_blocks": ver["compliance_blocks"],
                "compliance_readiness_pct": ver["compliance_readiness_pct"],
            }
        )

    # Deterministic SHA-256 fingerprint over canonical business payload (excluding volatile timestamps/latencies)
    canonical_payload = {
        "schema_version": "loompulse-4agent-v4.1",
        "format": detected_format,
        "total_declared_value_usd": total_declared_value,
        "total_original_duty_usd": total_original_duty,
        "total_optimized_duty_usd": total_optimized_duty,
        "total_savings_usd": total_savings_usd,
        "lines": [
            {
                "line_no": ln["line_no"],
                "sku_code": ln["sku_code"],
                "product_name": ln["product_name"],
                "unit_price_usd": ln["unit_price_usd"],
                "quantity": ln["quantity"],
                "origin_country": ln["origin_country"],
                "target_market": ln["target_market"],
                "hs_code": ln["hs_code"],
                "gri_rule": ln["gri_rule"],
                "original_duty_usd": ln["original_duty_usd"],
                "optimized_duty_usd": ln["optimized_duty_usd"],
                "savings_usd": ln["savings_usd"],
                "risk_level": ln["risk_level"],
                "finding_codes": [f["code"] for f in ln["risk_findings"]],
            }
            for ln in line_results
        ],
    }
    audit_fingerprint = hashlib.sha256(
        json.dumps(canonical_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    kv_attest: dict[str, Any] = {
        "provider": "local-deterministic-sha256",
        "mode": HONEST_LOCAL_MODE,
        "hsm_backed": False,
        "signature_hex": audit_fingerprint,
    }
    cosmos_sync: dict[str, Any] = {
        "provider": "local-sqlite-ledger",
        "mode": HONEST_LOCAL_MODE,
        "audit_id": f"BOM-{audit_fingerprint[:12]}",
        "replicated": False,
    }
    if azure_hub is not None:
        kv_attest = azure_hub.attest_dossier_signature(audit_fingerprint)
        cosmos_sync = azure_hub.replicate_audit_to_cosmos(
            f"BOM-{audit_fingerprint[:12]}",
            {
                "sku_code": line_results[0]["sku_code"] if line_results else "BOM-BATCH",
                "filename": filename,
                "total_skus": len(line_results),
                "total_savings_usd": total_savings_usd,
                "audit_fingerprint_sha256": audit_fingerprint,
            },
        )

    a4_ms = round((time.perf_counter() - a4_t0) * 1000.0, 2)
    total_ms = round((time.perf_counter() - pipeline_t0) * 1000.0, 2)

    container_live = bool(azure_hub and azure_hub.is_service_live("azure_container_apps"))
    agent1_service = (
        "Azure Container Apps Structured BOM Parser"
        if container_live
        else f"{HONEST_LOCAL_MODE} · Target: Azure Container Apps + Blob Storage"
    )
    llm_provider = (llm_summary or {}).get("provider", "deterministic-wco-gri-v4")
    llm_live = bool((llm_summary or {}).get("live_llm_used"))
    search_live = search_meta.get("provider") == "azure-ai-search-live"
    if llm_provider == "azure-openai-live":
        agent2_service = (
            "Azure AI Foundry / OpenAI + Azure AI Search (Live)"
            if search_live
            else "Azure AI Foundry / OpenAI (Live) + Local HS Index"
        )
    elif llm_live:
        agent2_service = (
            f"OpenAI-Compatible Gateway ({llm_provider}) + Azure AI Search (Live)"
            if search_live
            else f"OpenAI-Compatible Gateway ({llm_provider}) + Local HS Index"
        )
    elif search_live:
        agent2_service = "Azure AI Search (Live) + Deterministic WCO GRI Rules"
    else:
        agent2_service = f"{HONEST_LOCAL_MODE} · Target: Azure AI Foundry + AI Search"

    agent3_service = (
        "Azure Container Apps Tariff Engine"
        if container_live
        else f"{HONEST_LOCAL_MODE} · Target: Azure Container Apps"
    )
    kv_live = kv_attest.get("provider") == "azure-keyvault-live"
    cosmos_live = bool(cosmos_sync.get("replicated"))
    if kv_live and cosmos_live:
        agent4_service = "Azure Key Vault + Cosmos DB (Live)"
    elif kv_live or cosmos_live:
        agent4_service = f"{'Azure Key Vault' if kv_live else 'Local SHA-256'} + {'Cosmos DB (Live)' if cosmos_live else 'Local SQLite'}"
    else:
        agent4_service = f"{HONEST_LOCAL_MODE} · Target: Azure Key Vault + Cosmos DB"

    any_cloud_live = container_live or llm_provider == "azure-openai-live" or search_live or kv_live or cosmos_live
    runtime_mode = "azure-cloud-live" if any_cloud_live else HONEST_LOCAL_MODE

    agents = [
        {
            "agent_id": "agent-1-doc-parser",
            "step": 1,
            "name": "Structured BOM & Invoice Parser",
            "azure_service": agent1_service,
            "status": "COMPLETED",
            "duration_ms": a1_ms,
            "summary": (
                f"Parsed {len(parsed_items)} SKU lines ({total_units:,} units, ${total_declared_value:,.2f} FOB) "
                f"from {detected_format.upper()} manifest; flagged {anomaly_lines} metadata anomaly line(s)."
            ),
            "citations": [
                f"Format: {detected_format.upper()} ({filename})",
                f"Incoterms: {doc_meta.get('incoterms', 'FOB')}",
                "Validated fields: product_name, unit_price_usd > 0, quantity > 0, origin",
            ],
            "metrics": {
                "lines_extracted": len(parsed_items),
                "total_units": total_units,
                "declared_fob_usd": total_declared_value,
                "anomaly_lines": anomaly_lines,
            },
        },
        {
            "agent_id": "agent-2-hs-classifier",
            "step": 2,
            "name": "WCO GRI 1 to 6 HS Classifier",
            "azure_service": agent2_service,
            "status": "COMPLETED",
            "duration_ms": a2_ms,
            "summary": (
                f"Classified {len(classifications)} SKUs across 46-entry HS-10 schedule "
                f"(avg confidence {avg_confidence * 100:.1f}%, WCO GRI 1/2(a)/3(b)/6 legal citations; "
                f"provider={llm_provider})."
            ),
            "citations": sorted({c["gri_rule"] for c in classifications})[:4],
            "metrics": {
                "skus_classified": len(classifications),
                "avg_confidence_pct": round(avg_confidence * 100.0, 1),
                "unique_hs_headings": len({c["hs6_code"] for c in classifications}),
                "llm_provider": llm_provider,
                "search_provider": str(search_meta.get("provider", "local-deterministic-hs-index")),
                "search_hits": int(search_meta.get("hits", 0)),
            },
        },
        {
            "agent_id": "agent-3-fta-optimizer",
            "step": 3,
            "name": "8-Country FTA & Tariff Route Optimizer",
            "azure_service": agent3_service,
            "status": "COMPLETED",
            "duration_ms": a3_ms,
            "summary": (
                f"Simulated 8 destination corridors + USMCA/EVFTA/UKVFTA/CPTPP RVC routes: "
                f"reduced duty from ${total_original_duty:,.2f} to ${total_optimized_duty:,.2f} "
                f"(net savings ${total_savings_usd:,.2f}, -{savings_pct:.1f}%)."
            ),
            "citations": sorted({o["fta_program"] for o in optimizations})[:4],
            "metrics": {
                "corridors_evaluated": len(MARKET_ORDER),
                "original_duty_usd": total_original_duty,
                "optimized_duty_usd": total_optimized_duty,
                "total_savings_usd": total_savings_usd,
                "savings_pct": savings_pct,
            },
        },
        {
            "agent_id": "agent-4-audit-verifier",
            "step": 4,
            "name": "Customs Audit & Compliance Verifier",
            "azure_service": agent4_service,
            "status": "COMPLETED",
            "duration_ms": a4_ms,
            "summary": (
                f"Detected {critical_count} CRITICAL, {high_count} HIGH, {warn_count} WARN risk flags "
                f"(AD/CVD: {ad_cvd_hits}, Undervaluation: {underval_hits}) and sealed SHA-256 audit hash."
            ),
            "citations": [
                "WTO Customs Valuation Agreement Art. 1 & 17",
                "US DOC AD/CVD & Sec. 301 / EU Reg 2019/73 & 2019/1198",
                f"SHA-256 Fingerprint: {audit_fingerprint[:16]}… ({kv_attest['provider']})",
            ],
            "metrics": {
                "critical_flags": critical_count,
                "high_flags": high_count,
                "warn_flags": warn_count,
                "ad_cvd_hits": ad_cvd_hits,
                "undervaluation_hits": underval_hits,
                "key_vault_provider": str(kv_attest["provider"]),
                "cosmos_provider": str(cosmos_sync["provider"]),
            },
        },
    ]

    return {
        "pipeline_version": "v4.1-4agent-azure",
        "runtime_mode": runtime_mode,
        "azure_execution_provenance": {
            "mode": runtime_mode,
            "llm_provider": llm_provider,
            "search_provider": search_meta.get("provider"),
            "key_vault_attestation": kv_attest,
            "cosmos_sync": cosmos_sync,
        },
        "executed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "filename": filename,
        "detected_format": detected_format,
        "document_meta": doc_meta,
        "total_duration_ms": total_ms,
        "audit_fingerprint_sha256": audit_fingerprint,
        "summary": {
            "total_skus": len(line_results),
            "total_units": total_units,
            "total_declared_value_usd": total_declared_value,
            "total_original_duty_usd": total_original_duty,
            "total_optimized_duty_usd": total_optimized_duty,
            "total_savings_usd": total_savings_usd,
            "totalSavingsUsd": total_savings_usd,
            "savings_pct": savings_pct,
            "avg_confidence_pct": round(avg_confidence * 100.0, 1),
            "critical_risk_count": critical_count,
            "high_risk_count": high_count,
            "ad_cvd_alerts": ad_cvd_hits,
            "undervaluation_alerts": underval_hits,
            "anomaly_lines": anomaly_lines,
        },
        "agents": agents,
        "corridor_summary": corridor_summary,
        "lines": line_results,
        "findings": all_findings,
        "llm_lead_memo": llm_summary,
    }
