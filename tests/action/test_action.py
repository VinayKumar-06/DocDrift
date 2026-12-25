import unittest
from unittest.mock import patch
from pathlib import Path
import yaml
from docdrift.action import MARKER, owned, publish, select_pr
from docdrift.core import analyze, Snapshot, Pull


class Publisher(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.env = {
            "GITHUB_REPOSITORY": "owner/repo",
            "GITHUB_EVENT_NAME": "workflow_run",
            "GITHUB_TOKEN": "test-value",
            "LLM_PROVIDER": "rules",
        }
        repo = {"id": 123, "full_name": "owner/repo"}
        self.run = dict(
            repository=repo,
            head_sha="a" * 40,
            head_branch="branch",
            head_repository={"id": 32, "owner": {"login": "other"}},
            event="pull_request",
            conclusion="success",
            workflow_id=7,
            path=".github/workflows/docdrift.yml",
        )
        self.event = dict(repository=repo, workflow_run=self.run)
        self.pr = dict(
            number=9,
            state="open",
            head=dict(sha="a" * 40, ref="branch", repo=dict(id=32)),
            base=dict(sha="b" * 40),
        )
        self.spec = dict(id=7, path=self.run["path"])
        self.comment = dict(
            user=dict(login="github-actions[bot]", type="Bot"),
            body=MARKER + "\nhello",
            id=4,
        )

    def test_untrusted_comment(self):
        self.assertIsNone(
            owned([self.comment | {"user": {"login": "other", "type": "User"}}])
        )

    def test_ambiguous_or_closed(self):
        self.assertIsNone(select_pr(self.run, [self.pr, self.pr]))
        self.assertIsNone(select_pr(self.run, [self.pr | dict(state="closed")]))

    async def test_untrusted_workflow(self):
        self.run["event"] = "push"
        with patch("docdrift.action.request") as http:
            self.assertIn("Skipped", await publish(self.event, self.env))
            http.assert_not_awaited()

    async def test_publish_and_update(self):
        s = Snapshot(
            Pull("owner/repo", 9), "b" * 40, "a" * 40, "README.md", ("docs",), (), 0, 0
        )
        r = await analyze(s, None)
        for comments, method in [([], "POST"), ([self.comment], "PATCH")]:
            with (
                patch(
                    "docdrift.action.request",
                    side_effect=[self.spec, [self.pr], comments, self.pr, {}],
                ) as http,
                patch("docdrift.action.check", return_value=r),
            ):
                await publish(self.event, self.env)
                self.assertEqual(http.await_args.kwargs["method"], method)
                self.assertIn(MARKER, http.await_args.kwargs["payload"]["body"])
                self.assertNotIn(
                    "test-value", http.await_args.kwargs["payload"]["body"]
                )

    async def test_stale_run(self):
        s = Snapshot(
            Pull("owner/repo", 9), "b" * 40, "a" * 40, "README.md", ("docs",), (), 0, 0
        )
        with (
            patch(
                "docdrift.action.request",
                side_effect=[self.spec, [self.pr], [], self.pr | dict(state="closed")],
            ) as http,
            patch("docdrift.action.check", return_value=await analyze(s, None)),
        ):
            self.assertIn("Skipped", await publish(self.event, self.env))
            self.assertEqual(http.await_count, 4)

    def test_workflow_boundary(self):
        root = Path("examples/workflows")
        a = (root / "docdrift.yml").read_text()
        b = (root / "docdrift-publish.yml").read_text()
        self.assertIn("pull_request", yaml.load(a, Loader=yaml.BaseLoader)["on"])
        self.assertNotIn("secrets.", a)
        self.assertNotIn("checkout@", a)
        spec = yaml.load(b, Loader=yaml.BaseLoader)
        self.assertIn("workflow_run", spec["on"])
        self.assertEqual(
            spec["jobs"]["publish"]["steps"][0]["with"]["ref"],
            "${{ github.workflow_sha }}",
        )
        self.assertNotIn("pull_request_target", a + b)
