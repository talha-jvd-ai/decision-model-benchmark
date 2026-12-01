def test_exact_name_in_question(small_catalog):
    result = small_catalog.match("What is the price of Melatonin for Sleep Support 5 MG?")
    assert result.best is not None
    assert result.best.product_id == "p1"


def test_brand_and_partial_name(small_catalog):
    result = small_catalog.match("Does the Olly melatonin 3 mg gummies have sugar?")
    assert result.best is not None
    assert result.best.product_id == "p2"


def test_generic_question_has_no_confident_match(small_catalog):
    result = small_catalog.match("Something to help me sleep")
    assert result.best is None


def test_empty_catalog_returns_nothing():
    from dmb.helpers.products import Catalog

    assert Catalog([]).match("Melatonin 5 MG").best is None


def test_candidates_are_ranked(small_catalog):
    result = small_catalog.match("melatonin")
    ids = [c.product_id for c in result.candidates[:2]]
    assert set(ids) == {"p1", "p2"}
