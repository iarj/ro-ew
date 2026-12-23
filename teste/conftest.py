"""Protecția bazei de date: testele golesc tabelele, deci pornesc doar pe o bază de test."""
import pytest
from psycopg.conninfo import conninfo_to_dict

from app import config


def nume_baza(conexiune):
    """Numele bazei la care s-ar conecta aplicația. Se citește ca în psycopg, nu se caută în text:
    parola, userul sau numele serverului pot conține și ele „test”."""
    return conninfo_to_dict(conexiune).get("dbname") or ""


def e_baza_de_test(conexiune):
    return nume_baza(conexiune).endswith("_test")


def pytest_sessionstart(session):
    # Înaintea oricărui test, pentru toate fișierele din teste/, inclusiv cele adăugate mai târziu.
    if not e_baza_de_test(config.DB):
        pytest.exit(f"Testele golesc tabelele, iar baza „{nume_baza(config.DB)}” nu se termină în „_test”."
                    " Folosește o bază separată: DB_NUME=roew_test (vezi CONTRIBUTING.md, secțiunea Teste).", returncode=4)
