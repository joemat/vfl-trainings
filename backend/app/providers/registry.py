from app.providers.base import ActivityProvider
from app.providers.garmin_connect import GarminConnectProvider


def get_provider() -> ActivityProvider:
    return GarminConnectProvider()
