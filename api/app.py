"""Thin WSGI router and REST handlers delegating all business rules to services."""

from __future__ import annotations

import json
import mimetypes
import re
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs

from config import ConfigValidationError
from services import Actor, AppContainer, PermissionDeniedError
from services.entity_service import ValidationError

UI_DIR = Path(__file__).resolve().parent.parent / "ui"

HandlerFn = Callable[[dict[str, Any], dict[str, str], dict[str, Any], Actor], tuple[int, Any, dict[str, str]]]


class Router:
    """Lightweight regex router supporting path parameters and JSON/binary responses."""

    def __init__(self) -> None:
        self._routes: list[tuple[str, re.Pattern[str], HandlerFn]] = []

    def add(self, method: str, pattern: str, handler: HandlerFn) -> None:
        regex = re.sub(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}", r"(?P<\1>[^/]+)", pattern)
        self._routes.append((method.upper(), re.compile(f"^{regex}$"), handler))

    def match(self, method: str, path: str) -> tuple[HandlerFn, dict[str, str]] | None:
        upper = method.upper()
        for route_method, regex, handler in self._routes:
            if route_method != upper:
                continue
            m = regex.match(path)
            if m:
                return handler, m.groupdict()
        return None


def _json_response(status: int, payload: Any, extra_headers: dict[str, str] | None = None) -> tuple[int, bytes, dict[str, str]]:
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if extra_headers:
        headers.update(extra_headers)
    return status, json.dumps(payload).encode("utf-8"), headers


def _parse_json_body(environ: dict[str, Any]) -> dict[str, Any]:
    length = int(environ.get("CONTENT_LENGTH") or 0)
    if length <= 0:
        return {}
    raw = environ["wsgi.input"].read(length)
    if not raw:
        return {}
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("JSON request body must be an object.")
    return data


def _resolve_actor(environ: dict[str, Any], container: AppContainer) -> Actor:
    role_code = environ.get("HTTP_X_ACTOR_ROLE", "").strip()
    username = environ.get("HTTP_X_ACTOR_NAME", "").strip() or "local_user"
    if not role_code:
        # Fallback for browser download links passing query param? Only role selection demo header or default.
        return container.rbac.default_actor()
    roles = {r["code"]: r for r in container.rbac.list_roles()}
    if role_code not in roles:
        raise PermissionDeniedError(f"Unknown role '{role_code}'.")
    return Actor(
        username=username,
        role_code=role_code,
        display_name=roles[role_code]["label"],
    )


def _status_text(code: int) -> str:
    return {
        200: "200 OK",
        201: "201 Created",
        204: "204 No Content",
        400: "400 Bad Request",
        403: "403 Forbidden",
        404: "404 Not Found",
        409: "409 Conflict",
        500: "500 Internal Server Error",
    }.get(code, f"{code} Status")


def _serve_static(path: str) -> tuple[int, bytes, dict[str, str]]:
    rel = "index.html" if path in ("/", "") else path.lstrip("/")
    target = (UI_DIR / rel).resolve()
    if not str(target).startswith(str(UI_DIR.resolve())) or not target.is_file():
        return _json_response(404, {"error": f"Static asset '{path}' not found."})
    mime, _ = mimetypes.guess_type(str(target))
    if target.suffix == ".js":
        mime = "application/javascript; charset=utf-8"
    elif target.suffix == ".css":
        mime = "text/css; charset=utf-8"
    elif target.suffix == ".html":
        mime = "text/html; charset=utf-8"
    return 200, target.read_bytes(), {"Content-Type": mime or "application/octet-stream"}


def create_wsgi_app(container: AppContainer):
    """Build a WSGI callable wired to the given AppContainer."""
    router = Router()

    def handle_meta(_env, _params, _body, actor):
        perms = sorted(container.rbac.get_permissions(actor.role_code))
        return 200, {
            "app_name": container.config.raw["app"]["name"],
            "config_version": container.config.config_version,
            "run_statuses": container.config.run_statuses,
            "feature_flags": container.config.feature_flags,
            "room_types": container.config.room_types,
            "room_block_reasons": container.config.room_block_reasons,
            "credit_rules": container.config.credit_rules,
            "ui": container.config.ui,
            "actor": {
                "username": actor.username,
                "role_code": actor.role_code,
                "display_name": actor.display_name,
                "permissions": perms,
            },
            "roles": container.rbac.list_roles(),
            "constraints": container.constraint_registry.list_metadata(),
            "exporters": container.exporter_registry.list_available(container.config),
        }, {}

    def handle_get_config(_env, _params, _body, actor):
        container.rbac.require_permission(actor, "config:read")
        return 200, container.config.to_dict(), {}

    def handle_update_config(_env, _params, body, actor):
        updated = container.update_config(actor, body)
        return 200, updated.to_dict(), {}

    def handle_list_roles(_env, _params, _body, actor):
        container.rbac.require_permission(actor, "config:read")
        return 200, {"roles": container.rbac.list_roles()}, {}

    def handle_list_audit(env, _params, _body, actor):
        container.rbac.require_permission(actor, "audit:read")
        qs = parse_qs(env.get("QUERY_STRING", ""))
        limit = int(qs.get("limit", ["100"])[0])
        return 200, {"events": container.audit.list_recent(limit=limit)}, {}

    def handle_list_entities(_env, params, _body, actor):
        container.rbac.require_permission(actor, "entity:read")
        items = container.entities.list_entities(params["entity"])
        return 200, {"items": items}, {}

    def handle_create_entity(_env, params, body, actor):
        item = container.entities.create_entity(actor, params["entity"], body)
        return 201, item, {}

    def handle_update_entity(_env, params, body, actor):
        updated = container.entities.update_entity(actor, params["entity"], int(params["id"]), body)
        if updated is None:
            return 404, {"error": "Entity not found."}, {}
        return 200, updated, {}

    def handle_delete_entity(_env, params, _body, actor):
        deleted = container.entities.delete_entity(actor, params["entity"], int(params["id"]))
        if not deleted:
            return 404, {"error": "Entity not found."}, {}
        return 200, {"deleted": True}, {}

    def handle_import_entity(_env, params, body, actor):
        if "csv_text" in body:
            result = container.importers.import_csv_text(actor, params["entity"], str(body["csv_text"]))
        else:
            records = body.get("records")
            if not isinstance(records, list):
                raise ValidationError("Provide either 'records' (list) or 'csv_text' (string).")
            result = container.importers.import_records(actor, params["entity"], records)
        return 200, result, {}

    def handle_list_room_blocks(env, params, _body, actor):
        qs = parse_qs(env.get("QUERY_STRING", ""))
        include_inactive = qs.get("include_inactive", ["false"])[0].lower() in ("true", "1", "yes")
        result = container.room_blocks.list_blocks_for_room(
            actor=actor,
            room_id=int(params["id"]),
            include_inactive=include_inactive,
        )
        return 200, result, {}

    def handle_create_room_block(_env, params, body, actor):
        result = container.room_blocks.create_block(
            actor=actor,
            room_id=int(params["id"]),
            payload=body,
        )
        return 201, result, {}

    def handle_update_room_block(_env, params, body, actor):
        result = container.room_blocks.update_block(
            actor=actor,
            block_id=int(params["block_id"]),
            payload=body,
        )
        return 200, result, {}

    def handle_delete_room_block(_env, params, _body, actor):
        result = container.room_blocks.delete_block(
            actor=actor,
            block_id=int(params["block_id"]),
        )
        return 200, result, {}

    def handle_list_runs(env, _params, _body, actor):
        container.rbac.require_permission(actor, "run:read")
        qs = parse_qs(env.get("QUERY_STRING", ""))
        status = qs.get("status", [None])[0]
        return 200, {"runs": container.scheduling.list_runs(status=status)}, {}

    def handle_generate_run(_env, _params, body, actor):
        run = container.scheduling.generate_run(
            actor=actor,
            label=body.get("label"),
            time_grid_id=int(body["time_grid_id"]) if body.get("time_grid_id") is not None else None,
            batch_ids=body.get("batch_ids"),
            status=body.get("status", "draft"),
        )
        return 201, run, {}

    def handle_diff_runs(env, _params, _body, actor):
        qs = parse_qs(env.get("QUERY_STRING", ""))
        if "base" not in qs or "target" not in qs:
            raise ValueError("Query parameters 'base' and 'target' are required.")
        diff = container.diffs.diff_runs(
            actor=actor,
            base_run_id=int(qs["base"][0]),
            target_run_id=int(qs["target"][0]),
        )
        return 200, diff, {}

    def handle_get_run(_env, params, _body, actor):
        container.rbac.require_permission(actor, "run:read")
        run = container.scheduling.get_run_detail(int(params["id"]))
        if run is None:
            return 404, {"error": f"Run #{params['id']} not found."}, {}
        return 200, run, {}

    def handle_update_run_status(_env, params, body, actor):
        target_status = str(body.get("status", "")).strip()
        if not target_status:
            raise ValueError("Field 'status' is required.")
        run = container.scheduling.transition_status(actor, int(params["id"]), target_status)
        return 200, run, {}

    def handle_validate_move(_env, params, body, actor):
        result = container.overrides.validate_move(
            actor=actor,
            run_id=int(params["id"]),
            session_id=str(body["session_id"]),
            target_day_key=str(body["target_day_key"]),
            target_slot_indices=[int(i) for i in body["target_slot_indices"]],
            target_room_id=int(body["target_room_id"]) if body.get("target_room_id") is not None else None,
            swap_with_session_id=body.get("swap_with_session_id"),
        )
        return 200, result, {}

    def handle_save_override(_env, params, body, actor):
        result = container.overrides.save_override_revision(
            actor=actor,
            run_id=int(params["id"]),
            session_id=str(body["session_id"]),
            target_day_key=str(body["target_day_key"]),
            target_slot_indices=[int(i) for i in body["target_slot_indices"]],
            target_room_id=int(body["target_room_id"]) if body.get("target_room_id") is not None else None,
            swap_with_session_id=body.get("swap_with_session_id"),
            label=body.get("label"),
        )
        status = 201 if result["saved"] else 409
        return status, result, {}

    def handle_export_run(_env, params, _body, actor):
        container.rbac.require_permission(actor, "export:run")
        run = container.scheduling.get_run_detail(int(params["id"]))
        if run is None:
            return 404, {"error": f"Run #{params['id']} not found."}, {}
        exporter = container.exporter_registry.get(params["format_id"], container.config)
        payload = exporter.export(run)
        return 200, payload.content, {
            "Content-Type": payload.mime_type,
            "Content-Disposition": f'attachment; filename="{payload.filename}"',
        }

    # Register API routes (static paths before parameterized ones).
    router.add("GET", "/api/meta", handle_meta)
    router.add("GET", "/api/config", handle_get_config)
    router.add("PUT", "/api/config", handle_update_config)
    router.add("GET", "/api/roles", handle_list_roles)
    router.add("GET", "/api/audit", handle_list_audit)

    router.add("GET", "/api/runs/diff", handle_diff_runs)
    router.add("POST", "/api/runs/generate", handle_generate_run)
    router.add("GET", "/api/runs", handle_list_runs)
    router.add("GET", "/api/runs/{id}/export/{format_id}", handle_export_run)
    router.add("POST", "/api/runs/{id}/validate-move", handle_validate_move)
    router.add("POST", "/api/runs/{id}/override", handle_save_override)
    router.add("PATCH", "/api/runs/{id}/status", handle_update_run_status)
    router.add("GET", "/api/runs/{id}", handle_get_run)

    router.add("GET", "/api/rooms/{id}/blocks", handle_list_room_blocks)
    router.add("POST", "/api/rooms/{id}/blocks", handle_create_room_block)
    router.add("PATCH", "/api/rooms/blocks/{block_id}", handle_update_room_block)
    router.add("DELETE", "/api/rooms/blocks/{block_id}", handle_delete_room_block)

    router.add("POST", "/api/entities/{entity}/import", handle_import_entity)
    router.add("GET", "/api/entities/{entity}", handle_list_entities)
    router.add("POST", "/api/entities/{entity}", handle_create_entity)
    router.add("PUT", "/api/entities/{entity}/{id}", handle_update_entity)
    router.add("DELETE", "/api/entities/{entity}/{id}", handle_delete_entity)

    def wsgi_app(environ: dict[str, Any], start_response: Callable):
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/")

        if not path.startswith("/api/"):
            status, body_bytes, headers = _serve_static(path)
            start_response(_status_text(status), list(headers.items()))
            return [body_bytes]

        matched = router.match(method, path)
        if matched is None:
            status, body_bytes, headers = _json_response(404, {"error": f"No route for {method} {path}."})
            start_response(_status_text(status), list(headers.items()))
            return [body_bytes]

        handler, params = matched
        try:
            actor = _resolve_actor(environ, container)
            body = _parse_json_body(environ) if method in ("POST", "PUT", "PATCH") else {}
            status, result, extra_headers = handler(environ, params, body, actor)
            if isinstance(result, bytes):
                headers = {"Content-Type": "application/octet-stream"}
                headers.update(extra_headers)
                start_response(_status_text(status), list(headers.items()))
                return [result]
            status, body_bytes, headers = _json_response(status, result, extra_headers)
        except PermissionDeniedError as exc:
            status, body_bytes, headers = _json_response(403, {"error": str(exc)})
        except (KeyError,) as exc:
            status, body_bytes, headers = _json_response(404, {"error": str(exc).strip("'")})
        except (ConfigValidationError, ValidationError, ValueError, json.JSONDecodeError) as exc:
            status, body_bytes, headers = _json_response(400, {"error": str(exc)})
        except RuntimeError as exc:
            status, body_bytes, headers = _json_response(409, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            status, body_bytes, headers = _json_response(500, {"error": f"Internal error: {exc}"})

        start_response(_status_text(status), list(headers.items()))
        return [body_bytes]

    return wsgi_app
