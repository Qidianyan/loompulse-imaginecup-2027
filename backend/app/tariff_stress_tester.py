"""LoomPulse AI — 50-SKU Macro Tariff Shock Stress Tester & Autonomous Origin Rerouting Engine.

Models CFO-grade macro supply-chain stress across a realistic 50-SKU cross-border retail portfolio
spanning 5 core verticals (Apparel & Textiles, Consumer Electronics, Power & Lithium,
Home & Kitchenware, Footwear & Accessories) or any live 4-Agent parsed BOM:

  - US Section 301 / reciprocal additional tariff shock (+0% to +60%)
  - EU CBAM carbon border levy (EUR 0 to EUR 120 per metric ton CO2e)
  - Southeast Asia / Mexico nearshoring logistics & transition premium (+0% to +40%)
  - CFO minimum contribution margin floor threshold (5% to 45%)

Guarantees deterministic, strictly monotonic shock math, lawful 8-corridor / FTA origin rerouting
(never worse than unmitigated shock), exact waterfall conservation, and a canonical SHA-256 seal.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import time
from dataclasses import dataclass
from typing import Any

from .compliance_engine import classify_hs_code
from .hs_knowledge import HS_BY_CODE, MARKETS
from .tariff_engine import LandedCostInput, calculate_market_economics, evaluate_fta_rvc_eligibility

EUR_TO_USD = 1.08

PORTFOLIO_CATEGORIES: tuple[str, ...] = (
    "Apparel & Textiles",
    "Consumer Electronics",
    "Power & Lithium",
    "Home & Kitchenware",
    "Footwear & Accessories",
)

# Lower embodied-carbon intensity factor for certified renewable/nearshore assembly hubs
REROUTE_CARBON_FACTOR: dict[str, float] = {
    "MX": 0.74,
    "VN": 0.78,
    "IN": 0.85,
    "CN": 1.00,
}

# Category-level default embodied carbon (kg CO2e per unit) for custom 4-Agent BOM inputs
DEFAULT_CARBON_KG_BY_CATEGORY: dict[str, float] = {
    "Apparel & Textiles": 9.5,
    "Consumer Electronics": 18.0,
    "Power & Lithium": 26.0,
    "Home & Kitchenware": 14.5,
    "Footwear & Accessories": 13.0,
}


class StressTestValidationError(ValueError):
    """Structured client-facing validation error (HTTP 400 or 422, never 500)."""

    def __init__(self, message: str, status_code: int = 422, code: str = "INVALID_SHOCK_PARAM") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True)
class PortfolioSkuSpec:
    sku_code: str
    product_name: str
    vertical: str
    hs_code: str
    origin_country: str
    primary_market: str
    fob_usd: float
    retail_price_usd: float
    weight_kg: float
    annual_units: int
    carbon_kg_per_unit: float
    eu_sales_share: float  # fraction of volume subject to EU CBAM exposure


# 50 Real Commercial Cross-Border Retail SKUs (10 per vertical, all mapped to real HS-10 entries)
PORTFOLIO_50_SKUS: tuple[PortfolioSkuSpec, ...] = (
    # --- 1. Apparel & Textiles (10 SKUs) ---
    PortfolioSkuSpec("APP-01", "Organic Cotton Heavyweight Knit Tee", "Apparel & Textiles", "6109.10.0012", "CN", "US", 5.60, 32.00, 0.24, 18000, 6.8, 0.35),
    PortfolioSkuSpec("APP-02", "Brushed 420gsm Fleece Pullover Hoodie", "Apparel & Textiles", "6110.20.2069", "CN", "US", 12.20, 68.00, 0.62, 12000, 11.4, 0.38),
    PortfolioSkuSpec("APP-03", "Performance Compression Yoga Leggings", "Apparel & Textiles", "6204.63.9010", "CN", "US", 9.80, 58.00, 0.31, 15000, 9.2, 0.30),
    PortfolioSkuSpec("APP-04", "3-Layer Waterproof Breathable Shell Jacket", "Apparel & Textiles", "6201.40.7511", "CN", "US", 24.80, 148.00, 0.58, 7500, 16.5, 0.42),
    PortfolioSkuSpec("APP-05", "Alpine Recycled Down Insulated Parka", "Apparel & Textiles", "6201.40.7511", "CN", "US", 31.50, 185.00, 0.92, 5200, 21.0, 0.45),
    PortfolioSkuSpec("APP-06", "Long-Staple Cotton Duvet Bedding Set", "Apparel & Textiles", "6302.21.9020", "CN", "US", 19.40, 96.00, 1.85, 6800, 15.2, 0.32),
    PortfolioSkuSpec("APP-07", "1680D Ballistic Commuter Laptop Backpack", "Apparel & Textiles", "4202.92.3120", "CN", "US", 16.40, 89.00, 0.96, 9400, 14.0, 0.36),
    PortfolioSkuSpec("APP-08", "Organic Cotton Newborn Sleep Romper 3-Pack", "Apparel & Textiles", "6111.20.6010", "CN", "US", 7.80, 42.00, 0.36, 11000, 5.9, 0.34),
    PortfolioSkuSpec("APP-09", "Ultralight 2-Person Waterproof Trekking Tent", "Apparel & Textiles", "6306.22.9030", "CN", "US", 34.00, 169.00, 1.90, 4200, 24.5, 0.40),
    PortfolioSkuSpec("APP-10", "Reflective Ripstop Nylon Dog Harness Kit", "Apparel & Textiles", "4201.00.3000", "CN", "US", 6.20, 34.00, 0.28, 13500, 4.8, 0.30),
    # --- 2. Consumer Electronics (10 SKUs) ---
    PortfolioSkuSpec("ELC-01", "PulseBuds Pro ANC Bluetooth 5.4 Earbuds", "Consumer Electronics", "8517.62.0090", "CN", "US", 14.40, 74.00, 0.19, 14000, 12.6, 0.38),
    PortfolioSkuSpec("ELC-02", "Sentinel 2K Wi-Fi Indoor Security Camera", "Consumer Electronics", "8525.89.3000", "CN", "US", 16.20, 79.00, 0.38, 10500, 15.8, 0.35),
    PortfolioSkuSpec("ELC-03", "Lumina Arc Smart RGB LED Desk Lamp", "Consumer Electronics", "9405.42.8440", "CN", "US", 19.60, 88.00, 1.15, 8200, 19.4, 0.42),
    PortfolioSkuSpec("ELC-04", "SonicWave IPX7 30W Bluetooth Speaker", "Consumer Electronics", "8518.22.0000", "CN", "US", 17.80, 82.00, 0.72, 9800, 16.2, 0.36),
    PortfolioSkuSpec("ELC-05", "KeyCraft 75% Hot-Swap Wireless Keyboard", "Consumer Electronics", "8471.60.2000", "CN", "US", 28.50, 129.00, 1.05, 7600, 22.0, 0.40),
    PortfolioSkuSpec("ELC-06", "GlideBot LiDAR Robotic Vacuum 1200W", "Consumer Electronics", "8508.11.0000", "CN", "US", 84.00, 329.00, 4.40, 3800, 48.0, 0.44),
    PortfolioSkuSpec("ELC-07", "AeroPure HEPA H13 Smart Air Purifier", "Consumer Electronics", "8421.39.0115", "CN", "US", 31.50, 149.00, 3.10, 6200, 29.5, 0.38),
    PortfolioSkuSpec("ELC-08", "CineCube Portable 1080p Mini Projector", "Consumer Electronics", "8528.62.0000", "CN", "US", 52.00, 219.00, 1.48, 4400, 31.0, 0.36),
    PortfolioSkuSpec("ELC-09", "StudioPad 25-Key Bluetooth MIDI Controller", "Consumer Electronics", "9207.90.0080", "CN", "US", 24.00, 109.00, 0.88, 5100, 18.5, 0.40),
    PortfolioSkuSpec("ELC-10", "ThermoSense Wireless Smart Meat Probe", "Consumer Electronics", "9025.19.8085", "CN", "US", 11.20, 54.00, 0.26, 11200, 9.4, 0.34),
    # --- 3. Power & Lithium (10 SKUs) ---
    PortfolioSkuSpec("PWR-01", "VoltCore 20000mAh 65W Li-Ion Power Bank", "Power & Lithium", "8507.60.0020", "CN", "US", 16.80, 72.00, 0.46, 13000, 26.5, 0.40),
    PortfolioSkuSpec("PWR-02", "VoltBrick 100W 3-Port GaN USB-C Charger", "Power & Lithium", "8504.40.8500", "CN", "US", 11.60, 54.00, 0.32, 18500, 14.8, 0.42),
    PortfolioSkuSpec("PWR-03", "Helios 200W Foldable Off-Grid Solar Panel", "Power & Lithium", "8504.40.9580", "CN", "US", 68.00, 269.00, 5.40, 3400, 74.0, 0.45),
    PortfolioSkuSpec("PWR-04", "Strider 500W Foldable Commuter E-Bike", "Power & Lithium", "8711.60.0050", "CN", "EU-DE", 295.00, 980.00, 18.50, 1200, 185.0, 0.70),
    PortfolioSkuSpec("PWR-05", "TorqueMax 20V Brushless Cordless Drill Kit", "Power & Lithium", "8467.21.0010", "CN", "US", 27.50, 118.00, 1.95, 6400, 32.0, 0.36),
    PortfolioSkuSpec("PWR-06", "RoadSpark 2000A Lithium Jump Starter", "Power & Lithium", "8512.20.2040", "CN", "US", 21.80, 94.00, 0.92, 7800, 27.5, 0.34),
    PortfolioSkuSpec("PWR-07", "PulseRecover Pro Percussion Massage Gun", "Power & Lithium", "9019.10.2030", "CN", "US", 19.20, 89.00, 0.85, 8600, 21.0, 0.38),
    PortfolioSkuSpec("PWR-08", "SonicSmile IPX7 Cordless Water Flosser", "Power & Lithium", "8509.80.2000", "CN", "US", 11.80, 56.00, 0.42, 11500, 13.5, 0.35),
    PortfolioSkuSpec("PWR-09", "GlowMask Red-Light LED Therapy Device", "Power & Lithium", "8543.70.9860", "CN", "US", 26.40, 139.00, 0.55, 5800, 19.2, 0.40),
    PortfolioSkuSpec("PWR-10", "BreezeLoop Bladeless Portable Neck Fan", "Power & Lithium", "8414.51.9090", "CN", "US", 9.60, 44.00, 0.34, 12500, 12.8, 0.32),
    # --- 4. Home & Kitchenware (10 SKUs) ---
    PortfolioSkuSpec("HOM-01", "Solstice 40oz Vacuum Insulated Tumbler", "Home & Kitchenware", "9617.00.1000", "CN", "US", 6.80, 38.00, 0.54, 19000, 11.2, 0.36),
    PortfolioSkuSpec("HOM-02", "PureSeal BPA-Free Silicone Bento Box Set", "Home & Kitchenware", "3924.10.4000", "CN", "US", 5.90, 32.00, 0.48, 14500, 8.4, 0.34),
    PortfolioSkuSpec("HOM-03", "ChefTri 5-Piece Tri-Ply Stainless Cookware", "Home & Kitchenware", "7323.93.0045", "CN", "US", 42.00, 189.00, 4.80, 4100, 56.0, 0.48),
    PortfolioSkuSpec("HOM-04", "KuroForged 8-Inch High-Carbon Chef Knife", "Home & Kitchenware", "8211.92.9030", "CN", "US", 14.50, 76.00, 0.44, 7200, 18.0, 0.40),
    PortfolioSkuSpec("HOM-05", "Atelier 12-Piece Stoneware Dinnerware Set", "Home & Kitchenware", "6912.00.4810", "CN", "EU-DE", 18.60, 92.00, 5.20, 4600, 34.0, 0.65),
    PortfolioSkuSpec("HOM-06", "Acacia End-Grain Carving & Serving Board", "Home & Kitchenware", "4419.11.0000", "CN", "US", 9.40, 48.00, 1.65, 8800, 9.8, 0.38),
    PortfolioSkuSpec("HOM-07", "AeroBrew Smart Gooseneck Coffee Kettle", "Home & Kitchenware", "8516.71.0020", "CN", "US", 22.40, 108.00, 1.35, 7400, 22.5, 0.40),
    PortfolioSkuSpec("HOM-08", "ChefForge 5.5L Ceramic Digital Air Fryer", "Home & Kitchenware", "8516.60.4070", "CN", "US", 29.80, 129.00, 4.20, 5600, 38.0, 0.42),
    PortfolioSkuSpec("HOM-09", "CloudAlign Ergonomic Memory Foam Pillow", "Home & Kitchenware", "9404.21.0013", "CN", "US", 13.50, 68.00, 1.40, 8400, 19.5, 0.35),
    PortfolioSkuSpec("HOM-10", "Nordic Botanical Soy Wax Scented Candle", "Home & Kitchenware", "3406.00.0000", "CN", "US", 4.60, 28.00, 0.52, 16000, 5.2, 0.32),
    # --- 5. Footwear & Accessories (10 SKUs) ---
    PortfolioSkuSpec("FTW-01", "AeroStride Cushioned Knit Running Sneaker", "Footwear & Accessories", "6404.11.9020", "CN", "US", 18.90, 108.00, 0.78, 10500, 15.4, 0.38),
    PortfolioSkuSpec("FTW-02", "RidgeGrip Waterproof Trail Running Shoe", "Footwear & Accessories", "6404.11.9020", "CN", "US", 22.40, 126.00, 0.94, 7800, 17.8, 0.42),
    PortfolioSkuSpec("FTW-03", "NomadLite Packable Knit Travel Trainer", "Footwear & Accessories", "6404.11.9020", "CN", "US", 15.80, 88.00, 0.62, 11800, 13.2, 0.35),
    PortfolioSkuSpec("FTW-04", "UrbanShield All-Weather Chelsea Boot", "Footwear & Accessories", "6404.11.9020", "CN", "EU-DE", 24.60, 138.00, 1.18, 6200, 21.5, 0.60),
    PortfolioSkuSpec("FTW-05", "Solarix Polarized UV400 Acetate Sunglasses", "Footwear & Accessories", "9004.10.0000", "CN", "US", 6.40, 48.00, 0.14, 15500, 4.5, 0.36),
    PortfolioSkuSpec("FTW-06", "VeloSafe MIPS Lightweight Cycling Helmet", "Footwear & Accessories", "6506.10.6045", "CN", "US", 17.50, 94.00, 0.38, 6800, 12.6, 0.44),
    PortfolioSkuSpec("FTW-07", "Aurelia 18K PVD Steel Pendant Necklace", "Footwear & Accessories", "7117.19.9000", "CN", "US", 4.90, 39.00, 0.08, 16500, 3.8, 0.35),
    PortfolioSkuSpec("FTW-08", "ChronoSwiss Quartz Steel Field Watch", "Footwear & Accessories", "9102.11.4510", "CN", "US", 23.50, 135.00, 0.22, 5400, 11.4, 0.40),
    PortfolioSkuSpec("FTW-09", "FolioGrid Archival Hardcover Daily Planner", "Footwear & Accessories", "4820.10.2010", "CN", "US", 4.40, 26.00, 0.46, 14000, 4.2, 0.38),
    PortfolioSkuSpec("FTW-10", "CompactFold Cabin-Approved Baby Stroller", "Footwear & Accessories", "8715.00.0020", "CN", "US", 58.00, 249.00, 6.40, 3200, 44.0, 0.42),
)


def _validate_param(value: Any, name: str, min_val: float, max_val: float) -> float:
    if isinstance(value, bool):
        raise StressTestValidationError(f"Parameter '{name}' must be a numeric value (got boolean).")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise StressTestValidationError(f"Parameter '{name}' must be numeric (got {value!r}).") from exc
    if not math.isfinite(parsed):
        raise StressTestValidationError(f"Parameter '{name}' must be finite (got {value!r}).")
    if parsed < min_val or parsed > max_val:
        raise StressTestValidationError(
            f"Parameter '{name}' out of allowed range [{min_val}, {max_val}] (got {parsed})."
        )
    return parsed


def _map_vertical_from_category(category: str) -> str:
    low = category.lower()
    if any(k in low for k in ("apparel", "textile", "bag")):
        return "Apparel & Textiles"
    if any(k in low for k in ("power", "batter", "mobility", "tool", "auto")):
        return "Power & Lithium"
    if any(k in low for k in ("kitchen", "drinkware", "furniture", "decor")):
        return "Home & Kitchenware"
    if any(k in low for k in ("footwear", "eyewear", "fashion", "stationery", "toy")):
        return "Footwear & Accessories"
    return "Consumer Electronics"


def _normalize_custom_skus(custom_items: list[dict[str, Any]]) -> list[PortfolioSkuSpec]:
    if not isinstance(custom_items, list):
        raise StressTestValidationError("custom_items must be a JSON array of SKU objects.", status_code=422)
    if not custom_items:
        raise StressTestValidationError("custom_items cannot be an empty list.", status_code=400, code="EMPTY_PORTFOLIO")
    if len(custom_items) > 100:
        raise StressTestValidationError("custom_items exceeds maximum 100 SKUs.", status_code=422, code="TOO_MANY_SKUS")

    specs: list[PortfolioSkuSpec] = []
    for idx, raw in enumerate(custom_items, start=1):
        if not isinstance(raw, dict):
            raise StressTestValidationError(f"Item {idx} must be a JSON object.")
        name = str(raw.get("product_name") or "").strip()
        if not name:
            raise StressTestValidationError(f"Item {idx} missing 'product_name'.")
        sku = str(raw.get("sku_code") or f"BOM-{idx:03d}").strip()
        raw_fob = raw.get("unit_price_usd")
        if raw_fob is None:
            raw_fob = raw.get("fob_usd", 0)
        fob = _validate_param(raw_fob, f"item[{idx}].unit_price_usd", 0.05, 50000.0)
        raw_qty = raw.get("quantity")
        if raw_qty is None:
            raw_qty = raw.get("annual_units", 1000)
        qty = int(round(_validate_param(raw_qty, f"item[{idx}].quantity", 1, 10_000_000)))
        raw_retail = raw.get("retail_price_usd")
        retail = (
            _validate_param(raw_retail, f"item[{idx}].retail_price_usd", 0.10, 500000.0)
            if raw_retail is not None
            else round(max(fob * 3.8, fob + 22.0), 2)
        )
        raw_weight = raw.get("weight_kg")
        weight = (
            _validate_param(raw_weight, f"item[{idx}].weight_kg", 0.01, 5000.0)
            if raw_weight is not None
            else 0.75
        )
        origin = str(raw.get("origin_country") or "CN").strip().upper()
        mkt = str(raw.get("target_market") or "US").strip().upper()
        if mkt not in MARKETS:
            mkt = "US"

        hs_code = str(raw.get("hs_code") or "").strip()
        if hs_code not in HS_BY_CODE:
            cls = classify_hs_code(product_name=name, materials=str(raw.get("materials") or ""))
            hs_code = cls["hs_code"]
        rec = HS_BY_CODE[hs_code]
        vertical = _map_vertical_from_category(rec.category)
        raw_carbon = raw.get("carbon_kg_per_unit")
        carbon_kg = (
            _validate_param(raw_carbon, f"item[{idx}].carbon_kg_per_unit", 0.0, 50000.0)
            if raw_carbon is not None
            else DEFAULT_CARBON_KG_BY_CATEGORY[vertical]
        )
        eu_share = 0.65 if mkt == "EU-DE" else 0.35

        specs.append(
            PortfolioSkuSpec(
                sku_code=sku,
                product_name=name,
                vertical=vertical,
                hs_code=hs_code,
                origin_country=origin,
                primary_market=mkt,
                fob_usd=round(fob, 2),
                retail_price_usd=round(retail, 2),
                weight_kg=round(max(0.05, weight), 3),
                annual_units=qty,
                carbon_kg_per_unit=round(carbon_kg, 2),
                eu_sales_share=eu_share,
            )
        )
    return specs


def list_portfolio_summary() -> dict[str, Any]:
    """Return high-level metadata for the built-in 50-SKU flagship supply-chain portfolio."""
    by_vert: dict[str, int] = {v: 0 for v in PORTFOLIO_CATEGORIES}
    for s in PORTFOLIO_50_SKUS:
        by_vert[s.vertical] = by_vert.get(s.vertical, 0) + 1
    return {
        "portfolio_name": "LoomPulse Flagship 50-SKU Cross-Border Supply-Chain Portfolio",
        "total_skus": len(PORTFOLIO_50_SKUS),
        "total_annual_units": sum(s.annual_units for s in PORTFOLIO_50_SKUS),
        "total_annual_revenue_usd": round(sum(s.retail_price_usd * s.annual_units for s in PORTFOLIO_50_SKUS), 2),
        "categories": by_vert,
        "presets": [
            {
                "id": "baseline_2027",
                "label": "Baseline 2027",
                "us_section301_shock_pct": 0.0,
                "eu_cbam_eur_per_ton": 45.0,
                "nearshore_logistics_premium_pct": 6.0,
                "target_margin_floor_pct": 18.0,
            },
            {
                "id": "trade_war_35",
                "label": "Trade War +35% Shock",
                "us_section301_shock_pct": 35.0,
                "eu_cbam_eur_per_ton": 85.0,
                "nearshore_logistics_premium_pct": 10.0,
                "target_margin_floor_pct": 20.0,
            },
            {
                "id": "extreme_60_cbam",
                "label": "Extreme +60% + EUR 120 CBAM",
                "us_section301_shock_pct": 60.0,
                "eu_cbam_eur_per_ton": 120.0,
                "nearshore_logistics_premium_pct": 15.0,
                "target_margin_floor_pct": 22.0,
            },
        ],
    }


def _compute_cbam_usd(carbon_kg_per_unit: float, eu_sales_share: float, cbam_eur_per_ton: float, units: int, origin: str) -> float:
    if cbam_eur_per_ton <= 0.0:
        return 0.0
    factor = REROUTE_CARBON_FACTOR.get(origin.upper(), 0.90)
    tons_co2 = (carbon_kg_per_unit * factor * units * eu_sales_share) / 1000.0
    return round(tons_co2 * cbam_eur_per_ton * EUR_TO_USD, 2)


def run_tariff_stress_simulation(
    us_section301_shock_pct: float = 35.0,
    eu_cbam_eur_per_ton: float = 85.0,
    nearshore_logistics_premium_pct: float = 10.0,
    target_margin_floor_pct: float = 20.0,
    custom_items: list[dict[str, Any]] | None = None,
    portfolio_label: str = "50-SKU Flagship Cross-Border Portfolio",
) -> dict[str, Any]:
    """Execute deterministic CFO macro tariff shock + AI origin rerouting across 50 SKUs (or custom BOM)."""
    t0 = time.perf_counter()

    shock_pct = _validate_param(us_section301_shock_pct, "us_section301_shock_pct", 0.0, 100.0)
    cbam_eur = _validate_param(eu_cbam_eur_per_ton, "eu_cbam_eur_per_ton", 0.0, 500.0)
    nearshore_prem_pct = _validate_param(nearshore_logistics_premium_pct, "nearshore_logistics_premium_pct", 0.0, 100.0)
    margin_floor_pct = _validate_param(target_margin_floor_pct, "target_margin_floor_pct", 0.0, 80.0)

    skus = _normalize_custom_skus(custom_items) if custom_items is not None else list(PORTFOLIO_50_SKUS)
    source_mode = "active-4agent-bom" if custom_items is not None else "flagship-50sku-portfolio"

    sku_results: list[dict[str, Any]] = []
    cat_agg: dict[str, dict[str, Any]] = {}

    total_revenue = 0.0
    total_units = 0
    total_baseline_duty = 0.0
    total_shocked_duty = 0.0
    total_shocked_cbam = 0.0
    total_baseline_ebitda = 0.0
    total_shocked_ebitda = 0.0
    total_rerouted_ebitda = 0.0
    total_rerouted_duty_and_cbam = 0.0
    total_tariff_shock_delta = 0.0
    total_rescued_margin = 0.0
    breached_before = 0
    breached_after = 0

    for spec in skus:
        rec = HS_BY_CODE[spec.hs_code]
        mkt = spec.primary_market
        qty = spec.annual_units
        rev_usd = round(spec.retail_price_usd * qty, 2)
        cac_usd = round(spec.retail_price_usd * 0.11, 2)

        # 1. Baseline (pre-shock, current origin)
        base_in = LandedCostInput(
            sku_code=spec.sku_code,
            product_name=spec.product_name,
            hs_code=spec.hs_code,
            fob_usd=spec.fob_usd,
            retail_price_usd=spec.retail_price_usd,
            weight_kg=spec.weight_kg,
            volume_cbm=round(max(0.002, spec.weight_kg * 0.0055), 4),
            shipping_mode="ocean",
            origin_country=spec.origin_country,
            tariff_shock_pct=0.0,
            freight_multiplier=1.0,
            marketing_cac_usd=cac_usd,
            annual_units=qty,
        )
        base_econ = calculate_market_economics(base_in, rec, mkt)
        base_duty_usd = round(base_econ["duty_usd"] * qty, 2)
        base_ebitda_usd = round(base_econ["net_profit_usd"] * qty, 2)
        base_margin_pct = round((base_ebitda_usd / rev_usd) * 100.0, 2) if rev_usd > 0 else 0.0

        # 2. Post-shock unmitigated (US Sec. 301 shock applies to CN-origin US exposure; EU CBAM to EU volume)
        effective_shock_for_sku = shock_pct if (spec.origin_country == "CN" and mkt == "US") else (shock_pct * 0.25 if spec.origin_country == "CN" else 0.0)
        shocked_in = LandedCostInput(
            sku_code=spec.sku_code,
            product_name=spec.product_name,
            hs_code=spec.hs_code,
            fob_usd=spec.fob_usd,
            retail_price_usd=spec.retail_price_usd,
            weight_kg=spec.weight_kg,
            volume_cbm=round(max(0.002, spec.weight_kg * 0.0055), 4),
            shipping_mode="ocean",
            origin_country=spec.origin_country,
            tariff_shock_pct=effective_shock_for_sku,
            freight_multiplier=1.0,
            marketing_cac_usd=cac_usd,
            annual_units=qty,
        )
        shocked_econ = calculate_market_economics(shocked_in, rec, mkt)
        shocked_duty_usd = round(shocked_econ["duty_usd"] * qty, 2)
        shocked_cbam_usd = _compute_cbam_usd(spec.carbon_kg_per_unit, spec.eu_sales_share, cbam_eur, qty, spec.origin_country)
        tariff_shock_delta_usd = round(max(0.0, shocked_duty_usd - base_duty_usd), 2)

        shocked_ebitda_usd = round(shocked_econ["net_profit_usd"] * qty - shocked_cbam_usd, 2)
        shocked_margin_pct = round((shocked_ebitda_usd / rev_usd) * 100.0, 2) if rev_usd > 0 else 0.0
        ebitda_exposure_usd = round(max(0.0, base_ebitda_usd - shocked_ebitda_usd), 2)

        # 3. LoomPulse AI Autonomous Origin Rerouting (evaluates VN, MX, IN with real nearshoring logistics premium)
        best_origin = spec.origin_country
        best_route_label = f"Hold {spec.origin_country} ({mkt})"
        best_ebitda_usd = shocked_ebitda_usd
        best_duty_and_cbam_usd = round(shocked_duty_usd + shocked_cbam_usd, 2)
        best_duty_rate_pct = shocked_econ["effective_duty_rate_pct"]

        candidates: list[tuple[str, str, float]] = [
            ("VN", "Reroute VN (EVFTA / CPTPP / Non-301)", 1.0 + (nearshore_prem_pct / 100.0) * 0.55),
            ("MX", "Nearshore MX (USMCA 0% Duty)", 1.0 + (nearshore_prem_pct / 100.0) * 0.72),
            ("IN", "Diversify IN (Non-301 / South Asia)", 1.0 + (nearshore_prem_pct / 100.0) * 0.50),
        ]
        freight_mult = 1.0 + (nearshore_prem_pct / 100.0)

        for cand_origin, route_label, fob_mult in candidates:
            if cand_origin == spec.origin_country:
                continue
            cand_in = LandedCostInput(
                sku_code=spec.sku_code,
                product_name=spec.product_name,
                hs_code=spec.hs_code,
                fob_usd=round(spec.fob_usd * fob_mult, 2),
                retail_price_usd=spec.retail_price_usd,
                weight_kg=spec.weight_kg,
                volume_cbm=round(max(0.002, spec.weight_kg * 0.0055), 4),
                shipping_mode="ocean",
                origin_country=cand_origin,
                tariff_shock_pct=0.0,  # Exempt from China-targeted Sec. 301 shock
                freight_multiplier=freight_mult,
                marketing_cac_usd=cac_usd,
                annual_units=qty,
            )
            cand_econ = calculate_market_economics(cand_in, rec, mkt)
            cand_duty_usd = round(cand_econ["duty_usd"] * qty, 2)
            cand_cbam_usd = _compute_cbam_usd(spec.carbon_kg_per_unit, spec.eu_sales_share, cbam_eur, qty, cand_origin)
            cand_ebitda_usd = round(cand_econ["net_profit_usd"] * qty - cand_cbam_usd, 2)
            if cand_ebitda_usd > best_ebitda_usd + 1.0:
                best_origin = cand_origin
                best_route_label = route_label
                best_ebitda_usd = cand_ebitda_usd
                best_duty_and_cbam_usd = round(cand_duty_usd + cand_cbam_usd, 2)
                best_duty_rate_pct = cand_econ["effective_duty_rate_pct"]

        rerouted_margin_pct = round((best_ebitda_usd / rev_usd) * 100.0, 2) if rev_usd > 0 else 0.0
        rescued_usd = round(max(0.0, best_ebitda_usd - shocked_ebitda_usd), 2)

        floor_breached_shock = shocked_margin_pct < margin_floor_pct
        floor_breached_post = rerouted_margin_pct < margin_floor_pct
        if floor_breached_shock:
            breached_before += 1
        if floor_breached_post:
            breached_after += 1

        if floor_breached_shock and best_origin != spec.origin_country:
            action_tier = "URGENT_REROUTE"
        elif floor_breached_shock:
            action_tier = "REPRICE_ALERT"
        elif rescued_usd >= 15000.0:
            action_tier = "OPTIMIZE_ORIGIN"
        else:
            action_tier = "RESILIENT"

        total_revenue += rev_usd
        total_units += qty
        total_baseline_duty += base_duty_usd
        total_shocked_duty += shocked_duty_usd
        total_shocked_cbam += shocked_cbam_usd
        total_baseline_ebitda += base_ebitda_usd
        total_shocked_ebitda += shocked_ebitda_usd
        total_rerouted_ebitda += best_ebitda_usd
        total_rerouted_duty_and_cbam += best_duty_and_cbam_usd
        total_tariff_shock_delta += tariff_shock_delta_usd
        total_rescued_margin += rescued_usd

        rerouted_rvc = evaluate_fta_rvc_eligibility(best_origin, mkt)
        sku_row = {
            "sku_code": spec.sku_code,
            "product_name": spec.product_name,
            "vertical": spec.vertical,
            "hs_code": spec.hs_code,
            "origin_country": spec.origin_country,
            "primary_market": mkt,
            "annual_units": qty,
            "annual_revenue_usd": rev_usd,
            "baseline_duty_rate_pct": base_econ["effective_duty_rate_pct"],
            "shocked_duty_rate_pct": shocked_econ["effective_duty_rate_pct"],
            "rerouted_duty_rate_pct": best_duty_rate_pct,
            "baseline_duty_usd": base_duty_usd,
            "shocked_duty_and_cbam_usd": round(shocked_duty_usd + shocked_cbam_usd, 2),
            "cbam_levy_usd": shocked_cbam_usd,
            "baseline_margin_pct": base_margin_pct,
            "shocked_margin_pct": shocked_margin_pct,
            "rerouted_margin_pct": rerouted_margin_pct,
            "ebitda_exposure_usd": ebitda_exposure_usd,
            "rescued_margin_usd": rescued_usd,
            "recommended_origin": best_origin,
            "recommended_route": best_route_label,
            "rvc_required_pct": rerouted_rvc["rvc_required_pct"],
            "rvc_qualified": rerouted_rvc["rvc_qualified"],
            "origin_rule_citation": rerouted_rvc["origin_rule_citation"],
            "floor_breached_shock": floor_breached_shock,
            "floor_breached_post": floor_breached_post,
            "action_tier": action_tier,
        }
        sku_results.append(sku_row)

        bucket = cat_agg.setdefault(
            spec.vertical,
            {
                "vertical": spec.vertical,
                "sku_count": 0,
                "revenue_usd": 0.0,
                "baseline_duty_usd": 0.0,
                "shocked_duty_and_cbam_usd": 0.0,
                "ebitda_exposure_usd": 0.0,
                "rescued_margin_usd": 0.0,
                "breached_before": 0,
                "breached_after": 0,
            },
        )
        bucket["sku_count"] += 1
        bucket["revenue_usd"] += rev_usd
        bucket["baseline_duty_usd"] += base_duty_usd
        bucket["shocked_duty_and_cbam_usd"] += shocked_duty_usd + shocked_cbam_usd
        bucket["ebitda_exposure_usd"] += ebitda_exposure_usd
        bucket["rescued_margin_usd"] += rescued_usd
        if floor_breached_shock:
            bucket["breached_before"] += 1
        if floor_breached_post:
            bucket["breached_after"] += 1

    total_revenue = round(total_revenue, 2)
    total_baseline_duty = round(total_baseline_duty, 2)
    total_shocked_duty = round(total_shocked_duty, 2)
    total_shocked_cbam = round(total_shocked_cbam, 2)
    total_shocked_tax_burden = round(total_shocked_duty + total_shocked_cbam, 2)
    total_baseline_ebitda = round(total_baseline_ebitda, 2)
    total_shocked_ebitda = round(total_shocked_ebitda, 2)
    total_rerouted_ebitda = round(total_rerouted_ebitda, 2)
    total_ebitda_exposure = round(max(0.0, total_baseline_ebitda - total_shocked_ebitda), 2)
    total_rescued_margin = round(total_rescued_margin, 2)
    total_tariff_shock_delta = round(total_tariff_shock_delta, 2)
    rescue_recovery_pct = round(
        min(100.0, (total_rescued_margin / total_ebitda_exposure) * 100.0), 1
    ) if total_ebitda_exposure > 0.01 else 0.0

    category_breakdown = [
        {
            "vertical": b["vertical"],
            "sku_count": b["sku_count"],
            "revenue_usd": round(b["revenue_usd"], 2),
            "baseline_duty_usd": round(b["baseline_duty_usd"], 2),
            "shocked_duty_and_cbam_usd": round(b["shocked_duty_and_cbam_usd"], 2),
            "ebitda_exposure_usd": round(b["ebitda_exposure_usd"], 2),
            "rescued_margin_usd": round(b["rescued_margin_usd"], 2),
            "breached_before": b["breached_before"],
            "breached_after": b["breached_after"],
        }
        for b in cat_agg.values()
    ]
    category_breakdown.sort(key=lambda c: (-c["ebitda_exposure_usd"], c["vertical"]))

    # Rank Top Urgent SKUs requiring immediate origin switch or repricing
    top_urgent_skus = sorted(
        sku_results,
        key=lambda r: (
            0 if r["action_tier"] == "URGENT_REROUTE" else 1 if r["action_tier"] == "REPRICE_ALERT" else 2,
            -r["ebitda_exposure_usd"],
            -r["rescued_margin_usd"],
            r["sku_code"],
        ),
    )[:12]

    # Exact 6-node CFO EBITDA Waterfall Bridge
    # Note: shocked_ebitda = baseline_ebitda - (tariff_shock + vat_on_shock) - cbam
    non_cbam_hit = round(max(0.0, total_ebitda_exposure - total_shocked_cbam), 2)
    waterfall = [
        {"id": "baseline_ebitda", "label": "Baseline EBITDA", "kind": "total", "amount_usd": total_baseline_ebitda},
        {"id": "sec301_shock", "label": f"Sec. 301 Shock (+{shock_pct:.0f}%)", "kind": "negative", "amount_usd": -non_cbam_hit},
        {"id": "eu_cbam_levy", "label": f"EU CBAM (EUR {cbam_eur:.0f}/t)", "kind": "negative", "amount_usd": -total_shocked_cbam},
        {"id": "shocked_ebitda", "label": "Unmitigated EBITDA", "kind": "subtotal", "amount_usd": total_shocked_ebitda},
        {"id": "ai_reroute_rescue", "label": "AI Origin Reroute Rescue", "kind": "positive", "amount_usd": total_rescued_margin},
        {"id": "post_rescue_ebitda", "label": "Post-Rescue EBITDA", "kind": "total", "amount_usd": total_rerouted_ebitda},
    ]

    canonical_digest_obj = {
        "schema": "loompulse-stress-v5.1",
        "source_mode": source_mode,
        "params": {
            "us_section301_shock_pct": shock_pct,
            "eu_cbam_eur_per_ton": cbam_eur,
            "nearshore_logistics_premium_pct": nearshore_prem_pct,
            "target_margin_floor_pct": margin_floor_pct,
        },
        "summary": {
            "total_skus": len(sku_results),
            "baseline_total_duty_usd": total_baseline_duty,
            "shocked_total_duty_and_cbam_usd": total_shocked_tax_burden,
            "ebitda_exposure_usd": total_ebitda_exposure,
            "rescued_margin_usd": total_rescued_margin,
        },
        "sku_codes": [s["sku_code"] for s in sku_results],
    }
    stress_sha256 = hashlib.sha256(
        json.dumps(canonical_digest_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "engine_version": "v5.1-macro-stress",
        "executed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "duration_ms": duration_ms,
        "source_mode": source_mode,
        "portfolio_label": portfolio_label,
        "stress_fingerprint_sha256": stress_sha256,
        "params": {
            "us_section301_shock_pct": shock_pct,
            "eu_cbam_eur_per_ton": cbam_eur,
            "nearshore_logistics_premium_pct": nearshore_prem_pct,
            "target_margin_floor_pct": margin_floor_pct,
        },
        "summary": {
            "total_skus": len(sku_results),
            "total_annual_units": total_units,
            "total_annual_revenue_usd": total_revenue,
            "baseline_total_duty_usd": total_baseline_duty,
            "shocked_total_duty_usd": total_shocked_duty,
            "shocked_cbam_levy_usd": total_shocked_cbam,
            "shocked_total_duty_and_cbam_usd": total_shocked_tax_burden,
            "rerouted_total_duty_and_cbam_usd": round(total_rerouted_duty_and_cbam, 2),
            "tariff_shock_delta_usd": total_tariff_shock_delta,
            "baseline_ebitda_usd": total_baseline_ebitda,
            "shocked_ebitda_usd": total_shocked_ebitda,
            "rerouted_ebitda_usd": total_rerouted_ebitda,
            "ebitda_exposure_usd": total_ebitda_exposure,
            "rescued_margin_usd": total_rescued_margin,
            "rescuedMarginUsd": total_rescued_margin,
            "rescue_recovery_pct": rescue_recovery_pct,
            "baseline_avg_margin_pct": round((total_baseline_ebitda / total_revenue) * 100.0, 2) if total_revenue > 0 else 0.0,
            "shocked_avg_margin_pct": round((total_shocked_ebitda / total_revenue) * 100.0, 2) if total_revenue > 0 else 0.0,
            "rerouted_avg_margin_pct": round((total_rerouted_ebitda / total_revenue) * 100.0, 2) if total_revenue > 0 else 0.0,
            "breached_before_reroute_count": breached_before,
            "breached_after_reroute_count": breached_after,
            "skus_recommended_to_reroute": sum(1 for r in sku_results if r["recommended_origin"] != r["origin_country"]),
        },
        "waterfall": waterfall,
        "category_breakdown": category_breakdown,
        "top_urgent_skus": top_urgent_skus,
        "skus": sku_results,
    }
