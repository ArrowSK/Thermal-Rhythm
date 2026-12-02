"""Run in isolated HA configuration directory with the repository integration."""
from pathlib import Path
import pytest

@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    config=Path(hass_tmp_config_dir)
    target=config/"custom_components"
    target.mkdir(exist_ok=True)
    (target/"thermal_rhythm").symlink_to(Path(__file__).resolve().parents[1]/"custom_components"/"thermal_rhythm",target_is_directory=True)
    return str(config)

@pytest.fixture(autouse=True)
def allow_custom_integrations(enable_custom_integrations):
    """Discover the custom integration from the isolated config directory."""
