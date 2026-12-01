import pytest

from dmb.helpers.products import Catalog, Product


@pytest.fixture
def small_catalog() -> Catalog:
    return Catalog(
        [
            Product(product_id="p1", name="Melatonin for Sleep Support 5 MG", brand="Natrol", form="tablet", price=9.99),
            Product(product_id="p2", name="Melatonin 3 MG Gummies", brand="Olly", form="gummy", price=14.99),
            Product(product_id="p3", name="Vegan One Multivitamin", brand="Garden of Life", form="tablet", price=29.99),
            Product(product_id="p4", name="Magnesium Glycinate 200 MG", brand="Doctor's Best", form="capsule", price=19.49),
            Product(product_id="p5", name="Electrolyte Hydration Drink Mix Lemon", brand="Liquid I.V.", form="powder", price=24.99),
        ]
    )
