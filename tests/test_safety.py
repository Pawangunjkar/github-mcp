"""Safety layer tests: annotations, read-only mode, confirmation gates, and HTTP access control."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
CACHE = tempfile.mkdtemp()
ISOLATED = {"MCP_READ_ONLY": "", "GITHUB_MCP_CACHE_DIR": CACHE}
os.environ.update(ISOLATED)

from github_mcp import safety, server  # noqa: E402

MODULE = "github_mcp"
WRITES = {
    "github_add_labels", "github_cancel_workflow_run", "github_close_issue", "github_close_pr",
    "github_create_branch", "github_create_file", "github_create_gist", "github_create_issue",
    "github_create_issue_comment", "github_create_pr", "github_create_pr_comment", "github_create_release",
    "github_create_repo", "github_create_tag", "github_delete_branch", "github_delete_file",
    "github_delete_gist", "github_delete_release", "github_delete_repo", "github_fork_repo",
    "github_generate_action_pipeline", "github_mark_notifications_read", "github_merge_pr",
    "github_protect_branch", "github_request_reviewers", "github_rerun_failed_jobs", "github_rerun_workflow",
    "github_review_Pending_deployment", "github_trigger_workflow", "github_update_file",
    "github_update_issue", "github_update_pr", "github_update_repo", "github_update_topics",
}
GATED = {
    "github_delete_repo": {"owner": "o", "repo": "r"},
    "github_delete_branch": {"owner": "o", "repo": "r", "branch": "b"},
    "github_delete_file": {"owner": "o", "repo": "r", "path": "p", "message": "m", "sha": "s"},
    "github_merge_pr": {"owner": "o", "repo": "r", "pr_number": 1},
    "github_delete_release": {"owner": "o", "repo": "r", "release_id": 1},
    "github_delete_gist": {"gist_id": "g"},
}


def tools(read_only: bool) -> dict:
    code = (
        "import asyncio, json\n"
        f"from {MODULE}.server import mcp\n"
        "print(json.dumps({t.name: t.annotations.readOnlyHint for t in asyncio.run(mcp.list_tools())}))"
    )
    env = {**os.environ, **ISOLATED, "MCP_READ_ONLY": str(read_only).lower(), "PYTHONPATH": str(ROOT / "src")}
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


class AnnotationTests(unittest.TestCase):
    def test_every_tool_is_annotated_and_gated_tools_are_destructive(self):
        found = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
        self.assertTrue(all(t.annotations for t in found.values()))
        for name in GATED:
            self.assertTrue(found[name].annotations.destructiveHint, name)
            self.assertIn("confirm", found[name].inputSchema["properties"], name)
            self.assertNotIn("confirm", found[name].inputSchema.get("required", []), name)

    def test_read_only_mode_removes_every_write_tool(self):
        full, limited = tools(False), tools(True)
        self.assertEqual(WRITES, set(full) - set(limited))
        self.assertTrue(limited)


class ConfirmTests(unittest.TestCase):
    def test_gated_tools_do_nothing_without_confirm(self):
        for name, args in GATED.items():
            with self.subTest(name), mock.patch.object(server, "_github") as client:
                out = getattr(server, name)(**args)
                self.assertIn("Nothing has been changed yet", out)
                self.assertEqual([], client.mock_calls)

    def test_confirm_reaches_the_tool_through_mcp(self):
        calls = []

        @safety.confirm_first("remove {what}")
        def remove(what: str, count: int = 1) -> str:
            """Remove something."""
            calls.append((what, count))
            return "removed"

        from mcp.server.fastmcp import FastMCP

        app = FastMCP("t")
        app.tool()(remove)

        def call(**args):
            return str(asyncio.run(app.call_tool("remove", args)))

        self.assertIn("remove disk", call(what="disk"))
        self.assertEqual([], calls)
        self.assertIn("removed", call(what="disk", count=2, confirm=True))
        self.assertEqual([("disk", 2)], calls)


class HttpTests(unittest.TestCase):
    def test_public_address_without_token_is_refused(self):
        env = {"MCP_TRANSPORT": "http", "HOST": "0.0.0.0", "MCP_AUTH_TOKEN": "", "MCP_ALLOW_UNAUTHENTICATED": ""}
        with mock.patch.dict(os.environ, env), mock.patch("uvicorn.run") as run:
            with self.assertRaises(SystemExit):
                safety.run(server.mcp)
            run.assert_not_called()

    def test_token_and_host_name_are_checked_on_a_real_server(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        env = {
            **os.environ, **ISOLATED, "MCP_TRANSPORT": "http", "PORT": str(port), "MCP_AUTH_TOKEN": "s3cret-token",
            "PYTHONPATH": str(ROOT / "src"),
        }
        env.pop("HOST", None)
        process = subprocess.Popen(
            [sys.executable, "-m", f"{MODULE}.server"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

        def post(token="", host=""):
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode()
            headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            if host:
                headers["Host"] = host
            request = urllib.request.Request(f"http://127.0.0.1:{port}/mcp", body, headers)
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    return response.status
            except urllib.error.HTTPError as exc:
                return exc.code

        try:
            for _ in range(150):
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2).close()
                    break
                except OSError:
                    time.sleep(0.2)
            self.assertEqual(401, post())
            self.assertEqual(401, post("wrong"))
            self.assertEqual(200, post("s3cret-token"))
            self.assertIn(post("s3cret-token", host="evil.example"), (403, 421))
        finally:
            process.kill()
            process.wait()


if __name__ == "__main__":
    unittest.main()
