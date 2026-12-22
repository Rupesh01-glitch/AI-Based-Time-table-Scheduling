"""Thin WSGI HTTP layer exposing the scheduler services and serving the SPA UI."""

from .app import create_wsgi_app

__all__ = ["create_wsgi_app"]
