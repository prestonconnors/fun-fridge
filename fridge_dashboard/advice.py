"""Deterministic weather-to-advice rules."""

from __future__ import annotations

from typing import Any

from .config import ADVICE_HOURS


def build_advice(
    *,
    current_feels_like: float,
    minimum_feels_like: float,
    maximum_precipitation_probability: float,
    current_precipitation: float,
    forecast_precipitation: float,
    maximum_uv: float,
    maximum_gust_mph: float,
    forecast_hours: int = ADVICE_HOURS,
) -> dict[str, Any]:
    return {
        "umbrella": _umbrella_advice(
            maximum_precipitation_probability,
            current_precipitation,
            forecast_hours,
        ),
        "sunscreen": _sunscreen_advice(maximum_uv, forecast_hours),
        "clothing": _clothing_advice(
            current_feels_like,
            minimum_feels_like,
            maximum_precipitation_probability,
            forecast_precipitation,
            maximum_uv,
            maximum_gust_mph,
        ),
    }


def _umbrella_advice(
    probability: float,
    current_precipitation: float,
    forecast_hours: int,
) -> dict[str, str]:
    if current_precipitation > 0 or probability >= 40:
        detail = (
            "Precipitation is happening now."
            if current_precipitation > 0
            else f"Up to {round(probability):.0f}% chance in the next {forecast_hours} hours."
        )
        return {"level": "take", "title": "Take an umbrella", "detail": detail, "tone": "alert"}
    if probability >= 20:
        return {
            "level": "maybe",
            "title": "Umbrella: maybe",
            "detail": f"Up to {round(probability):.0f}% chance in the next {forecast_hours} hours.",
            "tone": "caution",
        }
    return {
        "level": "no",
        "title": "No umbrella",
        "detail": f"Rain is unlikely for the next {forecast_hours} hours.",
        "tone": "good",
    }


def _sunscreen_advice(maximum_uv: float, forecast_hours: int) -> dict[str, str]:
    if maximum_uv >= 8:
        return {
            "level": "extra",
            "title": "Sunscreen + cover",
            "detail": "SPF 15+, hat, sunglasses, and seek shade.",
            "tone": "alert",
        }
    if maximum_uv >= 6:
        return {
            "level": "high",
            "title": "Sunscreen + hat",
            "detail": "SPF 15+ and sunglasses are recommended.",
            "tone": "caution",
        }
    if maximum_uv >= 3:
        return {
            "level": "yes",
            "title": "Use sunscreen",
            "detail": "Broad-spectrum SPF 15+ is recommended.",
            "tone": "caution",
        }
    return {
        "level": "no",
        "title": "Sunscreen optional",
        "detail": f"UV stays low for the next {forecast_hours} hours.",
        "tone": "good",
    }


def _temperature_band(feels_like: float) -> tuple[int, str, str]:
    if feels_like < 32:
        return 0, "Bundle up", "Insulated coat, warm layers, hat, and gloves"
    if feels_like < 45:
        return 1, "Wear a coat", "Coat and long sleeves"
    if feels_like < 55:
        return 2, "Wear a jacket", "Jacket and long sleeves"
    if feels_like < 65:
        return 3, "Bring a light layer", "Light jacket or sweater"
    if feels_like < 75:
        return 4, "Short sleeves", "Short sleeves with a light layer handy"
    if feels_like < 85:
        return 5, "Dress light", "Short sleeves and light clothing"
    return 6, "Dress for heat", "Light, breathable clothing and water"


def _clothing_advice(
    current_feels_like: float,
    minimum_feels_like: float,
    precipitation_probability: float,
    forecast_precipitation: float,
    maximum_uv: float,
    maximum_gust_mph: float,
) -> dict[str, Any]:
    current_band, title, primary = _temperature_band(current_feels_like)
    minimum_band, _, minimum_detail = _temperature_band(minimum_feels_like)
    items = [primary]
    accessories: list[str] = []

    def add_accessory(name: str) -> None:
        if name not in accessories:
            accessories.append(name)

    if minimum_band < current_band:
        items.append(f"Later: {minimum_detail.lower()}")
    if min(current_band, minimum_band) <= 3:
        add_accessory("outerwear")
    if minimum_feels_like < 32:
        add_accessory("hat")
        add_accessory("gloves")
    if precipitation_probability >= 40 or forecast_precipitation >= 0.05:
        items.append("Water-resistant shoes")
        add_accessory("shoes")
    if maximum_gust_mph >= 25:
        items.append("Wind-resistant outer layer")
        add_accessory("outerwear")
    if maximum_uv >= 6:
        items.append("Sun hat and sunglasses")
        add_accessory("hat")
        add_accessory("sunglasses")

    return {
        "title": title,
        "detail": " · ".join(items),
        "tone": "caution" if current_band <= 1 or current_band >= 6 else "neutral",
        "items": items,
        "accessories": accessories,
    }
