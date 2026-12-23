"""Protecția din conftest.py: contează doar numele bazei. Nu se conectează la nicio bază."""
import pytest

from conftest import e_baza_de_test


@pytest.mark.parametrize("conexiune, permis", [
    ("host=127.0.0.1 dbname=roew_test user=roew password=x", True),
    ("host=db dbname=roew user=roew password=x", False),
    ("host=db dbname=roew user=roew password=parola_test", False),
    ("host=server-test dbname=roew user=test password=x", False),
    ("host=db dbname=test_roew user=roew password=x", False),
    ("host=db dbname=contest user=roew password=x", False),
    ("host=db user=roew password=x", False),
])
def test_doar_o_baza_de_test_e_acceptata(conexiune, permis):
    assert e_baza_de_test(conexiune) is permis
