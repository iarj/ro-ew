"""Versiunea și fișierele de care depinde release-ul. Fără bază de date."""
import re
from pathlib import Path

from app import config

RADACINA = Path(__file__).resolve().parent.parent


def test_imaginea_din_compose_are_versiunea_aplicatiei():
    assert re.findall(r"^    image: (.+)$", (RADACINA / "compose.imagine.yaml").read_text(), re.M) == [
        f"ghcr.io/iarj/ro-ew:{config.VERSIUNE}"], "compose.imagine.yaml se schimbă la release, odată cu VERSIUNE"


def test_imaginea_de_baza_e_fixata():
    """Fără amprentă, Dependabot nu vede reconstruirile aceleiași versiuni, deci nici actualizările de securitate."""
    assert re.search(r"^FROM python:[\w.-]+@sha256:[0-9a-f]{64}$", (RADACINA / "Dockerfile").read_text(), re.M)


def test_compose_implicit_construieste_local():
    text = (RADACINA / "compose.yaml").read_text()
    assert "build: ." in text and "ghcr.io" not in text
