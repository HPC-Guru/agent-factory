"""Container healthcheck: `python -m agent_factory.healthcheck api|worker`.

api: GET /healthz on the local port. worker: arq's own health key in Redis, which the worker
refreshes every `health_check_interval` seconds while it is processing its queue.
"""

from __future__ import annotations

import sys
import urllib.request

from agent_factory.compat import run
from agent_factory.config import get_settings


def check_api() -> bool:
    url = f"http://127.0.0.1:{get_settings().api_port}/healthz"
    with urllib.request.urlopen(url, timeout=4) as response:
        return bool(response.status == 200)


async def _check_worker() -> bool:
    from arq.connections import RedisSettings, create_pool
    from arq.constants import default_queue_name, health_check_key_suffix

    pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
    try:
        value = await pool.get(default_queue_name + health_check_key_suffix)
        return value is not None
    finally:
        await pool.aclose()


def main() -> None:
    role = sys.argv[1] if len(sys.argv) > 1 else "api"
    try:
        healthy = check_api() if role == "api" else run(_check_worker())
    except OSError as exc:
        print(f"unhealthy: {exc}")
        sys.exit(1)
    sys.exit(0 if healthy else 1)


if __name__ == "__main__":
    main()
