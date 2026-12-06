"""App configuration and SQLite concurrency setup for the events app."""

from django.apps import AppConfig


def _configure_sqlite_pragmas(sender, connection, **kwargs):
    """Enable WAL mode, busy timeout, and foreign keys on SQLite connections."""
    if connection.vendor != "sqlite":
        return
    db_name = str(connection.settings_dict.get("NAME", ""))
    is_memory = db_name == ":memory:" or "mode=memory" in db_name
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.execute("PRAGMA busy_timeout = 10000;")
        if not is_memory:
            cursor.execute("PRAGMA journal_mode = WAL;")
            cursor.execute("PRAGMA synchronous = NORMAL;")


class EventsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "events"
    verbose_name = "Symposium Events, Zones & Audit"

    def ready(self):
        from django.db.backends.signals import connection_created

        connection_created.connect(
            _configure_sqlite_pragmas,
            dispatch_uid="volunteerconnect_sqlite_pragmas",
        )
