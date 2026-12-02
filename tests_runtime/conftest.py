"""Use official Home Assistant fixtures, isolated storage and no physical devices."""
import pytest

@pytest.fixture(autouse=True)
def allow_custom_integrations(enable_custom_integrations):
    """Discover this repository as an HA custom integration."""
