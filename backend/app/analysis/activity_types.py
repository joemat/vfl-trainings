RUNNING_TYPES = frozenset(
    {"running", "trail_running", "treadmill_running", "track_running", "virtual_run"}
)


def is_running(activity_type: str) -> bool:
    return activity_type in RUNNING_TYPES
