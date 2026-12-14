"""Tests for public landing, legal, and icon/favicon routes."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_public_web_pages(client: AsyncClient) -> None:
    """Verify /, /privacy, and /terms return HTML with Telegram and favicon links."""
    home = await client.get("/")
    assert home.status_code == 200
    assert "text/html" in home.headers["content-type"]
    assert "https://t.me/" in home.text
    assert "/favicon.svg" in home.text
    assert "fJD5SR9Uqi06nbqYA0JeS8GFDmJ1eTa-iMxkAt7tFRc" in home.text

    privacy = await client.get("/privacy")
    assert privacy.status_code == 200
    assert "Privacy Policy" in privacy.text

    terms = await client.get("/terms")
    assert terms.status_code == 200
    assert "Terms of Service" in terms.text


@pytest.mark.asyncio
async def test_public_icon_and_favicons(client: AsyncClient) -> None:
    """Verify /logo.svg, /favicon.svg, /favicon.ico, and /app-icon.png are served."""
    logo = await client.get("/logo.svg")
    assert logo.status_code == 200
    assert "image/svg+xml" in logo.headers["content-type"]

    svg = await client.get("/favicon.svg")
    assert svg.status_code == 200
    assert "image/svg+xml" in svg.headers["content-type"]

    ico = await client.get("/favicon.ico")
    assert ico.status_code == 200

    png = await client.get("/app-icon.png")
    assert png.status_code == 200
    assert "image/png" in png.headers["content-type"]
