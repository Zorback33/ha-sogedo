"""L'icône de l'intégration est servie par Home Assistant depuis le dossier brand/."""

from pathlib import Path

from homeassistant.setup import async_setup_component

BRAND_DIR = Path(__file__).parent.parent / "custom_components" / "sogedo" / "brand"


async def test_icon_is_served(hass, hass_client):
    assert await async_setup_component(hass, "brands", {})
    client = await hass_client()
    for image in ("icon.png", "icon@2x.png", "dark_icon.png"):  # dark -> repli sur icon.png
        resp = await client.get(f"/api/brands/integration/sogedo/{image}")
        assert resp.status == 200, image
        body = await resp.read()
        expected = "icon@2x.png" if image == "icon@2x.png" else "icon.png"
        assert body == (BRAND_DIR / expected).read_bytes()
