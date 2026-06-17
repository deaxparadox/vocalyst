"""Celery application + Beat schedule for the campaign scheduling engine.

Linux / macOS — worker + beat in one process (dev)::

    celery -A modules.campaign.celery_app:celery_app worker --beat -l info

Windows — ``--beat`` is not supported; run two terminals (``solo`` pool is set
automatically)::

    celery -A modules.campaign.celery_app:celery_app worker -l info
    celery -A modules.campaign.celery_app:celery_app beat   -l info

Production (recommended) — separate worker and beat processes::

    celery -A modules.campaign.celery_app:celery_app worker -l info
    celery -A modules.campaign.celery_app:celery_app beat   -l info

Broker / backend default to ``REDIS_URL`` so a single Redis instance backs
memory, rate limiting and the task queue unless overridden.
"""

from __future__ import annotations

import sys

from celery import Celery

from config.settings import settings

_broker = settings.CELERY_BROKER_URL or settings.REDIS_URL
_backend = settings.CELERY_RESULT_BACKEND or settings.REDIS_URL

celery_app = Celery(
    "aifficient",
    broker=_broker,
    backend=_backend,
)

_celery_conf: dict = {
    "timezone": "UTC",
    "enable_utc": True,
    "task_track_started": True,
    "beat_schedule": {
        "campaign-beat-heartbeat": {
            "task": "campaign.beat_heartbeat",
            "schedule": 30.0,
        },
        "campaign-scheduler-tick": {
            "task": "campaign.scheduler_tick",
            "schedule": settings.CAMPAIGN_SCHEDULER_INTERVAL_SECONDS,
        },
    },
}

# Celery's default prefork pool uses billiard semaphores that often fail on
# Windows (PermissionError / invalid handle), especially under OneDrive paths.
if sys.platform == "win32":
    _celery_conf["worker_pool"] = "solo"

celery_app.conf.update(**_celery_conf)

# Register every SQLAlchemy model before tasks touch the DB. Celery workers
# do not import ``main:app``, so without this import mapper resolution fails
# with NoReferencedTableError (e.g. campaigns.organization_id → organizations).
import database.models  # noqa: F401,E402

# Register tasks (import for side effects). Kept at the bottom to avoid a
# circular import: ``tasks`` imports ``celery_app`` from this module.
from modules.campaign import tasks as _tasks  # noqa: E402,F401
from modules.knowledge import tasks as _knowledge_tasks  # noqa: E402,F401
