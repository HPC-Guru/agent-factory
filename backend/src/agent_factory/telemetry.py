"""OpenTelemetry tracing (enabled when OTEL_EXPORTER_OTLP_ENDPOINT is set).

LangSmith tracing needs no code: LangGraph reads LANGSMITH_TRACING / LANGSMITH_API_KEY itself.
"""

from __future__ import annotations

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from agent_factory.config import Settings

_state = {"configured": False}


def configure_tracing(settings: Settings, *, service_suffix: str) -> bool:
    if _state["configured"] or not settings.otel_exporter_otlp_endpoint:
        return False
    resource = Resource.create(
        {
            "service.name": f"{settings.otel_service_name}-{service_suffix}",
            "deployment.environment": settings.app_env.value,
        }
    )
    provider = TracerProvider(resource=resource)
    endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/") + "/v1/traces"
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)
    HTTPXClientInstrumentor().instrument()
    _state["configured"] = True
    return True
