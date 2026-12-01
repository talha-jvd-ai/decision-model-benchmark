import json

from dmb import catalog_build
from dmb.helpers.products import Catalog, Product, short_name


def test_short_name_drops_marketing_and_pack_size():
    name = "Ubiquinol CoQ-10- Helps Energy Production, Supports Cellular & Cardiovascular Health - 100 MG (120 Softgels)"
    assert short_name(name) == "Ubiquinol CoQ-10 100 MG"
    assert short_name("Yohimbine (Yohimbe Bark) 6 MG – Supports Male Physical Response – 30 Capsules") == "Yohimbine 6 MG"
    assert short_name("BioActive Complete B-Complex (60 Vegetarian Capsules)") == "BioActive Complete B-Complex"


def _catalog():
    return Catalog(
        [
            Product(product_id="a", name="Nattokinase - 100 MG (60 Capsules)", brand="The Vitamin Shoppe"),
            Product(product_id="b", name="Nattokinase Plus - 100 MG (60 Capsules)", brand="The Vitamin Shoppe"),
            Product(product_id="c", name="Vitamin D3 - 2,000 IU (100 Softgels)", brand="The Vitamin Shoppe"),
            Product(product_id="d", name="Vitamin D3 - 2,000 IU (90 Softgels)", brand="Carlson Laboratories"),
            Product(product_id="e", name="Test – Clinically Dosed Mass and Libido Support (120 Capsules)", brand="Ryse"),
            Product(product_id="f", name="Test X180 Alpha (60 Capsules)", brand="Force Factor"),
            Product(product_id="g", name="Women's Multivitamin Gummy (70 Gummies)", brand="Vitafusion"),
            Product(product_id="h", name="Candidase (84 Capsules)", brand="Enzymedica"),
        ]
    )


def test_extra_word_breaks_a_tie():
    cat = _catalog()
    assert cat.match("How much is Nattokinase Plus 100 mg?").best.product_id == "b"
    assert cat.match("How much is Nattokinase 100 mg?").best.product_id == "a"


def test_brand_breaks_a_tie_and_commas_in_numbers():
    cat = _catalog()
    assert cat.match("Vitamin D3 2000 IU").best is None
    assert cat.match("Carlson Vitamin D3 2,000 IU price").best.product_id == "d"


def test_common_one_word_name_needs_the_brand():
    cat = _catalog()
    assert cat.match("I want to test my vitamin levels").best is None
    assert cat.match("Is Ryse Test in stock?").best.product_id == "e"
    assert cat.match("Is Candidase any good?").best.product_id == "h"


def test_possessive_and_plural():
    cat = _catalog()
    assert cat.match("Do you have the womens multivitamin gummy from Vitafusion?").best.product_id == "g"


def test_build_catalog_from_raw(tmp_path, monkeypatch):
    raw = [
        {
            "productId": "X-1",
            "productName": "Melatonin Gummies - Strawberry - 10 MG (90 Gummies)",
            "brandName": "Natrol",
            "currentPrice": 14.39,
            "averageRating": 4.5,
            "stockStatus": "In Stock",
            "breadcrumbPath": ["Home", "Vitamins & Supplements", "Sleep"],
            "productInfo": {"dietaryBadges": ["Gluten Free", "Milk Free"]},
            "specifications": {"productForm": "Gummies", "allergenClaims": ["Kosher Pareve"], "specialtyDiets": []},
        },
        {
            "productId": "X-2",
            "productName": "Arnica Montana 30C (80 Pellets)",
            "brandName": "Boiron",
            "currentPrice": 8.49,
            "stockStatus": "Out of Stock",
            "breadcrumbPath": ["Home", "Homeopathy"],
            "productInfo": {"dietaryBadges": ["Gluten Free"]},
            "specifications": {"productForm": "Pellets"},
        },
    ]
    path = tmp_path / "raw.json"
    path.write_text(json.dumps(raw))
    monkeypatch.setattr(catalog_build, "MIN_TAG_COUNT", 1)
    products, tags, report = catalog_build.build(path)
    first, second = products
    assert first.short_name == "Melatonin Gummies 10 MG" and first.form == "gummy" and first.in_stock is True
    assert first.tags == ["dairy_free", "gluten_free", "kosher"]
    assert second.form == "other" and second.in_stock is False and second.category == "Homeopathy"
    assert {t.key for t in tags} == {"gluten_free", "dairy_free", "kosher"}
    assert report["forms_mapped_to_other"] == {"Pellets": 1}
