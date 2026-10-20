"""ASGI entry point: `uvicorn agent_factory.api.main:app`."""

from agent_factory.api.app import create_app

app = create_app()
