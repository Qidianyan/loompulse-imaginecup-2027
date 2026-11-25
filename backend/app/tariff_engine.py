"""LoomPulse AI — 8-Market Landed-Cost Unit Economics & Tariff Shock Simulator.

Computes deterministic, auditable unit economics across all 8 destination markets:
  FOB + International Freight (volumetric/actual weight) + Marine Insurance -> CIF
  CIF * (MFN Duty + Additional Tariff + Shock Delta) -> Total Import Duty
  (CIF + Total Import Duty) * VAT/GST Rate -> Import VAT/GST
  + Customs Brokerage + Destination Fulfillment + Marketplace/Payment Fee
  -> Fully Landed Cost, Net Profit, Net Margin %, Margin Erosion vs Zero-Duty Baseline,
     and Break-Even ROAS.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .hs_knowledge import HS_BY_CODE, HSRecord, MARKET_ORDER, MARKETS


@dataclass(frozen=True)
class LandedCostInput:
    sku_code: str
    product_name: str
    hs_code: str
    fob_usd: float
    retail_price_usd: float
    weight_kg: float
    volume_cbm: float = 0.006
    shipping_mode: str = "ocean"  # ocean | air | express
    origin_country: str = "CN"
    tariff_shock_pct: float = 0.0  # percentage points added to duty (e.g. 10.0 = +10%)
    freight_multiplier: float = 1.0  # e.g. 1.25 = +25% freight spike
    marketing_cac_usd: float = 0.0
    annual_units: int = 5000


def _origin_additional_multiplier(origin_country: str, market_code: str) -> float:
    """Apply country-of-origin additional tariff rules accurately.

    - China (CN): Full Section 301 / IEEPA / EU AD schedules apply.
    - Vietnam (VN), Mexico (MX), India (IN), Malaysia (MY), Thailand (TH):
      Exempt from China-specific Section 301 / EU CN-AD surcharges; MX gets USMCA 0% into US.
    """
    origin = origin_country.upper().strip()
    if origin == "CN":
        return 1.0
    if origin == "MX" and market_code == "US":
        return 0.0
    if origin in {"VN", "MY", "TH", "IN", "ID", "MX", "PL", "TR"}:
        return 0.0
    return 0.5


def _origin_mfn_multiplier(origin_country: str, market_code: str) -> float:
    origin = origin_country.upper().strip()
    if origin == "MX" and market_code == "US":
        return 0.0  # USMCA preferential duty-free
    if origin == "VN" and market_code == "EU-DE":
        return 0.35  # EVFTA phased tariff preference
    if origin == "VN" and market_code == "UK":
        return 0.35  # UKVFTA phased preference
    if origin == "VN" and market_code in {"JP", "AU"}:
        return 0.25  # CPTPP / RCEP tariff preference
    return 1.0


def calculate_market_economics(
    spec: LandedCostInput,
    hs_record: HSRecord,
    market_code: str,
) -> dict[str, Any]:
    market = MARKETS[market_code]
    mode = spec.shipping_mode.lower().strip()
    if mode not in {"ocean", "air", "express"}:
        mode = "ocean"

    # Volumetric weight (kg): air/express standard 167 kg/cbm, ocean 333 kg/cbm
    vol_factor = 333.0 if mode == "ocean" else 167.0
    chargeable_kg = max(spec.weight_kg, spec.volume_cbm * vol_factor, 0.15)

    rate_per_kg = {
        "ocean": market.ocean_rate_per_kg_usd,
        "air": market.air_rate_per_kg_usd,
        "express": market.express_rate_per_kg_usd,
    }[mode]

    freight_usd = round(chargeable_kg * rate_per_kg * max(spec.freight_multiplier, 0.2), 2)
    insurance_usd = round((spec.fob_usd + freight_usd) * 0.0065, 2)
    cif_usd = round(spec.fob_usd + freight_usd + insurance_usd, 2)

    mfn_base = hs_record.mfn_rates[market_code] * _origin_mfn_multiplier(spec.origin_country, market_code)
    addl_base = hs_record.additional_rates[market_code] * _origin_additional_multiplier(
        spec.origin_country, market_code
    )
    shock_decimal = spec.tariff_shock_pct / 100.0
    effective_duty_rate = max(0.0, mfn_base + addl_base + shock_decimal)

    # US applies duties on FOB customs value; most other destinations assess duty on CIF value
    dutiable_value_usd = spec.fob_usd if market_code == "US" else cif_usd
    duty_usd = round(dutiable_value_usd * effective_duty_rate, 2)

    # US CBP Merchandise Processing Fee (0.3464%) + Harbor Maintenance Fee (0.125% ocean)
    if market_code == "US":
        mpf_rate = 0.003464 + (0.00125 if mode == "ocean" else 0.0)
        vat_gst_usd = round(spec.fob_usd * mpf_rate, 2)
    else:
        vat_gst_usd = round((cif_usd + duty_usd) * market.vat_gst_rate, 2)

    brokerage_usd = round(market.customs_brokerage_usd, 2)
    fulfillment_usd = round(
        market.fulfillment_base_usd + max(0.0, spec.weight_kg - 0.5) * market.fulfillment_per_kg_usd, 2
    )
    platform_fee_usd = round(spec.retail_price_usd * market.platform_fee_rate, 2)

    landed_cost_usd = round(
        cif_usd + duty_usd + vat_gst_usd + brokerage_usd,
        2,
    )
    total_unit_cost_usd = round(
        landed_cost_usd + fulfillment_usd + platform_fee_usd + spec.marketing_cac_usd,
        2,
    )
    net_profit_usd = round(spec.retail_price_usd - total_unit_cost_usd, 2)
    net_margin_pct = round((net_profit_usd / spec.retail_price_usd) * 100.0, 2) if spec.retail_price_usd > 0 else 0.0

    # Zero-duty baseline comparison to quantify tariff & tax margin erosion
    zero_duty_cost = cif_usd + brokerage_usd + fulfillment_usd + platform_fee_usd + spec.marketing_cac_usd
    zero_duty_margin_pct = (
        ((spec.retail_price_usd - zero_duty_cost) / spec.retail_price_usd) * 100.0
        if spec.retail_price_usd > 0
        else 0.0
    )
    margin_erosion_pct = round(max(0.0, zero_duty_margin_pct - net_margin_pct), 2)

    # Contribution before marketing CAC for Break-Even ROAS calculation
    pre_ad_contribution = spec.retail_price_usd - (landed_cost_usd + fulfillment_usd + platform_fee_usd)
    break_even_roas = (
        round(spec.retail_price_usd / pre_ad_contribution, 2)
        if pre_ad_contribution > 0.01
        else None
    )

    if net_margin_pct >= 24.0:
        margin_grade = "HEALTHY"
    elif net_margin_pct >= 12.0:
        margin_grade = "WATCH"
    else:
        margin_grade = "EROSION_ALERT"

    annual_profit_usd = round(net_profit_usd * spec.annual_units, 2)
    annual_duty_bill_usd = round(duty_usd * spec.annual_units, 2)

    return {
        "market_code": market.code,
        "market_name": market.name,
        "region": market.region,
        "currency": market.currency,
        "vat_name": market.vat_name,
        "shipping_mode": mode,
        "chargeable_kg": round(chargeable_kg, 2),
        "fob_usd": round(spec.fob_usd, 2),
        "freight_usd": freight_usd,
        "insurance_usd": insurance_usd,
        "cif_usd": cif_usd,
        "mfn_duty_rate_pct": round(mfn_base * 100.0, 2),
        "additional_duty_rate_pct": round(addl_base * 100.0, 2),
        "shock_duty_rate_pct": round(spec.tariff_shock_pct, 2),
        "effective_duty_rate_pct": round(effective_duty_rate * 100.0, 2),
        "duty_usd": duty_usd,
        "vat_gst_rate_pct": round(market.vat_gst_rate * 100.0, 2),
        "vat_gst_usd": vat_gst_usd,
        "brokerage_usd": brokerage_usd,
        "landed_cost_usd": landed_cost_usd,
        "fulfillment_usd": fulfillment_usd,
        "platform_fee_usd": platform_fee_usd,
        "marketing_cac_usd": round(spec.marketing_cac_usd, 2),
        "total_unit_cost_usd": total_unit_cost_usd,
        "retail_price_usd": round(spec.retail_price_usd, 2),
        "net_profit_usd": net_profit_usd,
        "net_margin_pct": net_margin_pct,
        "margin_erosion_pct": margin_erosion_pct,
        "break_even_roas": break_even_roas,
        "margin_grade": margin_grade,
        "annual_profit_usd": annual_profit_usd,
        "annual_duty_bill_usd": annual_duty_bill_usd,
    }


def simulate_all_markets(spec: LandedCostInput) -> dict[str, Any]:
    hs_record = HS_BY_CODE.get(spec.hs_code)
    if hs_record is None:
        raise ValueError(f"Unknown HS code: {spec.hs_code}")

    rows = [calculate_market_economics(spec, hs_record, code) for code in MARKET_ORDER]
    sorted_by_margin = sorted(rows, key=lambda r: r["net_margin_pct"], reverse=True)
    best_market = sorted_by_margin[0]
    worst_market = sorted_by_margin[-1]

    # Origin diversification comparison: compare CN vs VN for US/EU optimization insight
    alt_origin = "VN" if spec.origin_country.upper() == "CN" else "CN"
    alt_spec = LandedCostInput(
        sku_code=spec.sku_code,
        product_name=spec.product_name,
        hs_code=spec.hs_code,
        fob_usd=round(spec.fob_usd * (1.06 if alt_origin == "VN" else 0.94), 2),
        retail_price_usd=spec.retail_price_usd,
        weight_kg=spec.weight_kg,
        volume_cbm=spec.volume_cbm,
        shipping_mode=spec.shipping_mode,
        origin_country=alt_origin,
        tariff_shock_pct=spec.tariff_shock_pct,
        freight_multiplier=spec.freight_multiplier,
        marketing_cac_usd=spec.marketing_cac_usd,
        annual_units=spec.annual_units,
    )
    us_current = next(r for r in rows if r["market_code"] == "US")
    us_alt = calculate_market_economics(alt_spec, hs_record, "US")
    annual_origin_delta = round((us_alt["net_profit_usd"] - us_current["net_profit_usd"]) * spec.annual_units, 2)

    avg_margin = round(sum(r["net_margin_pct"] for r in rows) / len(rows), 2)
    erosion_alerts = [r["market_code"] for r in rows if r["margin_grade"] == "EROSION_ALERT"]

    return {
        "sku_code": spec.sku_code,
        "product_name": spec.product_name,
        "hs_code": hs_record.hs_code,
        "hs_title": hs_record.title,
        "tariff_citation": hs_record.tariff_citation,
        "origin_country": spec.origin_country.upper(),
        "shipping_mode": spec.shipping_mode,
        "annual_units": spec.annual_units,
        "markets": rows,
        "summary": {
            "best_market": best_market["market_code"],
            "best_market_name": best_market["market_name"],
            "best_net_margin_pct": best_market["net_margin_pct"],
            "worst_market": worst_market["market_code"],
            "worst_market_name": worst_market["market_name"],
            "worst_net_margin_pct": worst_market["net_margin_pct"],
            "average_net_margin_pct": avg_margin,
            "erosion_alert_markets": erosion_alerts,
            "origin_shift_simulation": {
                "current_origin": spec.origin_country.upper(),
                "alternative_origin": alt_origin,
                "assumed_alt_fob_usd": alt_spec.fob_usd,
                "us_current_margin_pct": us_current["net_margin_pct"],
                "us_alt_margin_pct": us_alt["net_margin_pct"],
                "annual_us_profit_delta_usd": annual_origin_delta,
            },
        },
    }
