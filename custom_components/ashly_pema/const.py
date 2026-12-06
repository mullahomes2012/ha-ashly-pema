"""Constants for the Ashly Pema integration."""
DOMAIN = "ashly_pema"

CONF_MAC = "mac"
CONF_CHANNELS = "channels"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_MATRIX = "matrix"

DEFAULT_USER = "admin"
DEFAULT_CHANNELS = 8
DEFAULT_SCAN_INTERVAL = 5  # seconds
NAME_REFRESH_EVERY = 60  # polls between channel-name refreshes

PLATFORMS = ["switch", "button", "number", "sensor"]
