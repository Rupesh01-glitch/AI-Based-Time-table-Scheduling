"""In-memory WSGI end-to-end API tests covering routes, RBAC, overrides, diffs, and exports."""

from __future__ import annotations

import io
import json
import unittest

from api import create_wsgi_app
from scripts.seed import seed_database
from services import AppContainer


def wsgi_request(
    app,
    method: str,
    path: str,
    query: str = "",
    body: dict | None = None,
    role: str = "admin",
    username: str = "test_user",
) -> tuple[int, dict | bytes, dict[str, str]]:
    payload = json.dumps(body).encode("utf-8") if body is not None else b""
    captured: dict = {}

    def start_response(status_line, headers):
        captured["status"] = int(status_line.split(" ", 1)[0])
        captured["headers"] = {k.lower(): v for k, v in headers}

    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "CONTENT_LENGTH": str(len(payload)),
        "CONTENT_TYPE": "application/json",
        "HTTP_X_ACTOR_ROLE": role,
        "HTTP_X_ACTOR_NAME": username,
        "wsgi.input": io.BytesIO(payload),
    }
    raw = b"".join(app(environ, start_response))
    ctype = captured["headers"].get("content-type", "")
    if "application/json" in ctype:
        return captured["status"], json.loads(raw.decode("utf-8")), captured["headers"]
    return captured["status"], raw, captured["headers"]


class TestAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.container = AppContainer(database_url="sqlite:///:memory:")
        self.seed = seed_database(self.container)
        self.app = create_wsgi_app(self.container)

    def tearDown(self) -> None:
        self.container.close()

    def test_meta_exposes_config_driven_ui_contract(self) -> None:
        status, data, _ = wsgi_request(self.app, "GET", "/api/meta", role="student")
        self.assertEqual(status, 200)
        self.assertEqual(data["actor"]["role_code"], "student")
        self.assertIn("room_types", data)
        self.assertIn("exporters", data)
        self.assertIn("constraints", data)
        self.assertNotIn("entity:write", data["actor"]["permissions"])

    def test_rbac_enforced_on_api_endpoints(self) -> None:
        status, _, _ = wsgi_request(
            self.app,
            "POST",
            "/api/entities/departments",
            body={"code": "CIV", "name": "Civil"},
            role="student",
        )
        self.assertEqual(status, 403)

        status, created, _ = wsgi_request(
            self.app,
            "POST",
            "/api/entities/departments",
            body={"code": "CIV", "name": "Civil"},
            role="admin",
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["code"], "CIV")

    def test_runs_generate_diff_and_export(self) -> None:
        s1, run1, _ = wsgi_request(
            self.app,
            "POST",
            "/api/runs/generate",
            body={"label": "API Generated Draft"},
            role="admin",
        )
        self.assertEqual(s1, 201)
        self.assertEqual(run1["status"], "draft")

        s2, diff, _ = wsgi_request(
            self.app,
            "GET",
            "/api/runs/diff",
            query=f"base={self.seed['initial_run_id']}&target={run1['id']}",
            role="faculty",
        )
        self.assertEqual(s2, 200)
        self.assertIn("summary", diff)

        s3, csv_bytes, hdrs = wsgi_request(
            self.app,
            "GET",
            f"/api/runs/{run1['id']}/export/csv",
            role="student",
        )
        self.assertEqual(s3, 200)
        self.assertIn("text/csv", hdrs["content-type"])
        self.assertIn(b"session_id", csv_bytes)

    def test_static_ui_index_served(self) -> None:
        status, html_bytes, hdrs = wsgi_request(self.app, "GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", hdrs["content-type"])
        self.assertIn(b"<!doctype html>", html_bytes.lower())


if __name__ == "__main__":
    unittest.main()
