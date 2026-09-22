import pytest

from fridge_dashboard.advice import build_advice


def advice(**overrides):
    values = {
        "current_feels_like": 70,
        "minimum_feels_like": 68,
        "maximum_precipitation_probability": 5,
        "current_precipitation": 0,
        "forecast_precipitation": 0,
        "maximum_uv": 1,
        "maximum_gust_mph": 8,
    }
    values.update(overrides)
    return build_advice(**values)


@pytest.mark.parametrize(
    ("probability", "current", "forecast", "expected"),
    [
        (0, 0.01, 0, "take"),
        (40, 0, 0, "take"),
        (20, 0, 0, "maybe"),
        (5, 0, 0.01, "no"),
        (19, 0, 0, "no"),
    ],
)
def test_umbrella_thresholds(probability, current, forecast, expected):
    result = advice(
        maximum_precipitation_probability=probability,
        current_precipitation=current,
        forecast_precipitation=forecast,
    )
    assert result["umbrella"]["level"] == expected


@pytest.mark.parametrize(
    ("uv", "expected"),
    [(2.9, "no"), (3, "yes"), (6, "high"), (8, "extra")],
)
def test_sunscreen_thresholds(uv, expected):
    assert advice(maximum_uv=uv)["sunscreen"]["level"] == expected


def test_advice_describes_twelve_hour_window():
    result = advice(maximum_precipitation_probability=20, maximum_uv=1)
    assert "next 12 hours" in result["umbrella"]["detail"]
    assert "next 12 hours" in result["sunscreen"]["detail"]


@pytest.mark.parametrize(
    ("temperature", "title"),
    [
        (31.9, "Bundle up"),
        (32, "Wear a coat"),
        (45, "Wear a jacket"),
        (55, "Bring a light layer"),
        (65, "Short sleeves"),
        (75, "Dress light"),
        (85, "Dress for heat"),
    ],
)
def test_clothing_temperature_bands(temperature, title):
    assert advice(current_feels_like=temperature)["clothing"]["title"] == title


def test_clothing_adds_later_weather_accessories():
    result = advice(
        current_feels_like=78,
        minimum_feels_like=52,
        maximum_precipitation_probability=50,
        forecast_precipitation=0.1,
        maximum_uv=7,
        maximum_gust_mph=27,
    )
    detail = result["clothing"]["detail"]
    assert "Later: jacket and long sleeves" in detail
    assert "Water-resistant shoes" in detail
    assert "Wind-resistant outer layer" in detail
    assert "Sun hat and sunglasses" in detail
    assert result["clothing"]["accessories"] == [
        "outerwear",
        "shoes",
        "hat",
        "sunglasses",
    ]


def test_clothing_adds_cold_weather_accessory_icons():
    result = advice(current_feels_like=31, minimum_feels_like=28)
    assert result["clothing"]["accessories"] == ["outerwear", "hat", "gloves"]
