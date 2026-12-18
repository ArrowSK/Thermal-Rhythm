"""Refresh the stock Climate Control views using Home Assistant's Lovelace API."""

import hashlib
import json
import logging

from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.lovelace.dashboard import LovelaceStorage
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .dashboard import DASHBOARD_PATH, dashboard_spec

_LOGGER = logging.getLogger(__name__)
_HOUSEHOLD = "custom:thermal-rhythm-household-card"
_ADMIN = "custom:thermal-rhythm-admin-card"


def _fingerprint(view):
    payload = json.dumps(view, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def _refresh_views(config, generated, legacy, managed, previous=None, prior_127=None, prior_131=None):
    """Replace stock views in their existing positions and preserve any custom edit."""
    fresh = {view["path"]: view for view in generated["views"]}
    old = {view["path"]: view for view in legacy["views"]}
    prior = {view["path"]: view for view in previous["views"]} if previous else {}
    prior_new = {view["path"]: view for view in prior_127["views"]} if prior_127 else {}
    stock_131 = {v["path"]: v for v in prior_131["views"]} if prior_131 else {}
    overview = old["overview"]
    # The 0.9.6 browser updater prepended missing thermostat cards on older installs.
    upgraded_overview = {**overview, "cards": sorted(
        overview["cards"], key=lambda card: card["type"] != _HOUSEHOLD)}
    alternate = {"overview": upgraded_overview}
    views = []
    fingerprints = {}
    seen = set()
    for view in config["views"]:
        path = view.get("path") if isinstance(view, dict) else None
        if not isinstance(path, str) or path not in fresh:
            views.append(view)
            continue
        if path in seen:
            # An ambiguous layout should never be claimed by the integration.
            return config, managed
        seen.add(path)
        key = _fingerprint(view)
        if view == fresh[path] or view == old[path] or view == alternate.get(path) or view == prior.get(path) or view == prior_new.get(path) or view == stock_131.get(path) or key == managed.get(path):
            view = fresh[path]
            fingerprints[path] = _fingerprint(view)
        views.append(view)
    return {**config, "views": views}, fingerprints


async def async_refresh_dashboard(hass):
    """Refresh after HA has finished loading the zone and equipment entities."""
    try:
        data = hass.data.get(LOVELACE_DATA)
        dashboard = data.dashboards.get(DASHBOARD_PATH) if data else None
        if not isinstance(dashboard, LovelaceStorage) or dashboard.config is None:
            return

        # Register the current bundled module before publishing cards that use it.
        # A known older integration resource can be updated in place.
        from .panel import LEGACY_PATHS, PATH
        await data.resources.async_get_info()
        resources = list(data.resources.async_items())
        if not any(item.get("url") == PATH and item.get("type") == "module" for item in resources):
            old_resource = next((item for item in resources
                                 if item.get("url") in LEGACY_PATHS and item.get("type") == "module"), None)
            if old_resource is None or not old_resource.get("id"):
                _LOGGER.warning("Climate Control resource is missing; dashboard refresh was skipped")
                return
            await data.resources.async_update_item(old_resource["id"], {"url": PATH})

        entries = [entry for entry in hass.config_entries.async_entries(DOMAIN)
                   if entry.disabled_by is None]
        if not entries or any(
            (zone := getattr(entry, "runtime_data", None)) is None or zone.closed
            for entry in entries
        ):
            return

        # Scope fingerprints to the actual Lovelace dashboard so a replacement at
        # the same URL cannot inherit ownership. HA handles storage and backups.
        dashboard_id = dashboard.config["id"]
        store = Store(hass, 1, f"{DOMAIN}.dashboard_views")
        previous = await store.async_load()
        previous = previous if isinstance(previous, dict) else {}
        managed = previous.get("views") if previous.get("dashboard_id") == dashboard_id else {}
        managed = managed if isinstance(managed, dict) else {}

        config = await dashboard.async_load(False)
        views = config.get("views")
        if not isinstance(views, list) or not any(
            isinstance(view, dict) and view.get("path") == "configuration"
            and isinstance(view.get("cards"), list)
            and any(isinstance(card, dict) and card.get("type") == _ADMIN for card in view["cards"])
            for view in views
        ):
            return

        updated, fingerprints = _refresh_views(
            config, dashboard_spec(hass), dashboard_spec(hass, legacy=True), managed, dashboard_spec(hass, previous=True), dashboard_spec(hass, prior_127=True),
            dashboard_spec(hass, prior_131=True),
        )
        if updated != config:
            if await dashboard.async_load(False) != config:
                _LOGGER.info("Climate Control changed during refresh; keeping the user's current dashboard")
                return
            await dashboard.async_save(updated)
        ownership = {"dashboard_id": dashboard_id, "views": fingerprints}
        if ownership != previous:
            await store.async_save(ownership)
        from .panel import async_hide_bootstrap_panel
        await async_hide_bootstrap_panel(hass)
    except (HomeAssistantError, OSError, ValueError):
        _LOGGER.warning("Climate Control dashboard could not be refreshed at startup", exc_info=True)
