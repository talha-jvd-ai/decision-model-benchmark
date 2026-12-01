import pytest

from dmb.helpers.price import parse_price_range


@pytest.mark.parametrize(
    ("text", "low", "high"),
    [
        ("Gummy immunity supplements under $20", None, 20.0),
        ("vegan protein below 30 dollars", None, 30.0),
        ("anything less than $9.99?", None, 9.99),
        ("Show me magnesium between $10 and $25", 10.0, 25.0),
        ("collagen $15-$30 please", 15.0, 30.0),
        ("fish oil from $20 to $40", 20.0, 40.0),
        ("collagen over $40", 40.0, None),
        ("something that costs at least $50", 50.0, None),
        ("probiotics $25 or less", None, 25.0),
        ("protein powder $30 and up", 30.0, None),
        ("my budget is under 25", None, 25.0),
        ("I want to spend no more than 25 dollars", None, 25.0),
        ("cheapest vitamin c under $1,200", None, 1200.0),
        ("max $15 for a multivitamin", None, 15.0),
    ],
)
def test_price_found(text, low, high):
    result = parse_price_range(text)
    assert result.min_price == low
    assert result.max_price == high


@pytest.mark.parametrize(
    "text",
    [
        "What is the price of Melatonin for Sleep Support 5 MG?",
        "vitamins for kids under 12",
        "a bottle with up to 60 servings",
        "zinc 50 mg tablets",
        "is it around $20?",
        "Vitamin D3 5000 IU softgels",
        "something I can take for over 3 months",
    ],
)
def test_no_price(text):
    assert parse_price_range(text).empty
