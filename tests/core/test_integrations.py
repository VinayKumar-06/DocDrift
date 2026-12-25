import base64
from dataclasses import replace
import json
import os
import socket
import unittest
from unittest.mock import patch

from docdrift.core import CheckError, Config, analyze, check
from docdrift.core.network import PublicHTTPS, _status
from docdrift.core.providers import PRESETS, decode, wire, test_connection as probe
from docdrift.core.vault import Binding, Vault
from test_decisions import snapshot, candidate, file


def config(name="openai", **env):
    return Config.from_env(
        {
            "LLM_PROVIDER": name,
            "LLM_API_KEY": "secret-fixture",
            "LLM_MODEL": "model-id",
            **env,
        }
    )


def response(items):
    return {
        "status": "completed",
        "output": [
            {
                "type": "message",
                "content": [
                    {"type": "output_text", "text": json.dumps({"findings": items})}
                ],
            }
        ],
    }


class ProviderContracts(unittest.TestCase):
    def test_preset_routing(self):
        for name in PRESETS:
            c = config(name)
            url, headers, body = wire(c, "system", "data", 30)
            self.assertTrue(url.startswith(PRESETS[name][1] + "/"))
            self.assertNotIn(c.key, repr(c) + repr(body) + url)
            self.assertIn(c.key, str(headers))
            self.assertNotIn("tools", body)
            if name == "anthropic":
                self.assertIn("x-api-key", headers)
                self.assertIn("anthropic-version", headers)
            else:
                self.assertIn("Authorization", headers)

    def test_custom_protocol(self):
        urls = []
        for protocol in ("chat", "responses"):
            c = config(
                "custom", LLM_BASE_URL="https://example.org/v1/", LLM_PROTOCOL=protocol
            )
            urls.append(c.endpoint_id)
        self.assertNotEqual(*urls)

    def test_bad_settings(self):
        for env in [
            dict(LLM_BASE_URL="https://wrong.example"),
            dict(LLM_PROVIDER="other"),
            dict(LLM_MODEL=""),
            dict(LLM_API_KEY="a\nb"),
            dict(LLM_API_KEY=""),
        ]:
            with self.assertRaises(CheckError):
                config(**env)
        for url in [
            "http://example.org",
            "https://localhost",
            "https://a@b.org",
            "https://example.org/v1?data=x",
            "https://example.org/a/../b",
        ]:
            with self.assertRaises(CheckError):
                config("custom", LLM_BASE_URL=url)

    def test_normalization(self):
        payload = '{"findings":[]}'
        for protocol, data in [
            ("responses", response([])),
            (
                "messages",
                {
                    "stop_reason": "end_turn",
                    "content": [{"type": "text", "text": payload}],
                },
            ),
            (
                "chat",
                {
                    "choices": [
                        {"message": {"content": payload}, "finish_reason": "stop"}
                    ]
                },
            ),
        ]:
            with self.subTest(protocol=protocol):
                data["usage"] = {"prompt_tokens": 9, "completion_tokens": 3}
                self.assertEqual(
                    decode(protocol, data),
                    ([], {"input_tokens": 9, "output_tokens": 3}),
                )

    def test_incomplete_and_malformed(self):
        for protocol, data in [
            ("messages", {"stop_reason": "max_tokens"}),
            ("responses", {"status": "incomplete"}),
            ("chat", {"choices": [{"message": {"refusal": "no"}}]}),
            ("responses", response([{}] * 31)),
            ("responses", {}),
            ("chat", None),
        ]:
            with self.assertRaises(CheckError):
                decode(protocol, data)
        for value in [
            '{"findings":[],"findings":[]}',
            "[]",
            '{"findings":null}',
            "not json",
        ]:
            data = response([])
            data["output"][0]["content"][0]["text"] = value
            with self.assertRaises(CheckError):
                decode("responses", data)

    def test_local_addresses_blocked(self):
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        with (
            patch("socket.getaddrinfo", return_value=addresses),
            self.assertRaises(CheckError),
        ):
            PublicHTTPS("example.org", timeout=1).connect()

    def test_rate_limit(self):
        class Limit:
            status = 403

            def getheader(self, key, default=None):
                return {"X-RateLimit-Remaining": "0", "Retry-After": "15"}.get(
                    key, default
                )

        with self.assertRaises(CheckError) as err:
            _status(Limit(), "github")
        self.assertEqual(
            (err.exception.code, err.exception.retry_after), ("github_rate_limit", 15)
        )


class Credentials(unittest.TestCase):
    def setUp(self):
        self.keys = {1: os.urandom(32), 2: os.urandom(32)}
        self.vault = Vault(self.keys, 1)
        self.binding = Binding("session", "id", "gemini", "url-id", "model")
        self.secret = os.urandom(24).hex()
        self.record = self.vault.seal(self.binding, self.secret)

    def test_authenticated_roundtrip(self):
        self.assertEqual(self.secret, self.vault.open(self.binding, self.record))
        self.assertNotIn(self.secret.encode(), self.record.ciphertext)
        other = self.vault.seal(self.binding, self.secret)
        self.assertNotEqual(self.record.nonce, other.nonce)

    def test_wrong_binding(self):
        for name in ("session_id", "connection_id", "provider", "endpoint_id", "model"):
            with self.assertRaises(CheckError):
                self.vault.open(replace(self.binding, **{name: "other"}), self.record)

    def test_reject_damage(self):
        for record in (
            replace(self.record, key_version=9),
            replace(self.record, nonce=b""),
            replace(self.record, ciphertext=self.record.ciphertext[:-1]),
        ):
            with self.assertRaises(CheckError):
                self.vault.open(self.binding, record)

    def test_rotation(self):
        updated = Vault(self.keys, 2).rotate(self.binding, self.record)
        active = Vault({2: self.keys[2]}, 2)
        self.assertEqual(self.secret, active.open(self.binding, updated))
        with self.assertRaises(CheckError):
            active.open(self.binding, self.record)

    def test_bad_master_key(self):
        with self.assertRaises(CheckError):
            Vault({1: b"too short"}, 1)


class EngineContracts(unittest.IsolatedAsyncioTestCase):
    url = "https://github.com/owner/repo/pull/1"

    def replies(self):
        repo = {"private": False, "visibility": "public", "full_name": "owner/repo"}
        pr = {
            "base": {"repo": repo, "sha": "a" * 40},
            "head": {"repo": repo, "sha": "b" * 40},
            "number": 1,
            "changed_files": 1,
        }
        raw = "\n".join(snapshot().lines).encode()
        return [
            pr,
            {"tree": {"sha": "c" * 40}},
            {"tree": [{"path": "README.md", "mode": "100644", "sha": "d" * 40}]},
            {"encoding": "base64", "content": base64.b64encode(raw).decode()},
            [file("@@ -7 +8 @@\n-Port = 3000\n+Port = 8000")],
            pr,
        ]

    async def test_pipeline(self):
        events = []
        with (
            patch("docdrift.core.github.request", side_effect=self.replies()) as gh,
            patch(
                "docdrift.core.providers.request", return_value=response([candidate()])
            ) as llm,
        ):
            result = await check(self.url, config(), progress=events.append)
        self.assertEqual(
            events,
            [
                "fetching_pr",
                "reading_readme",
                "reading_diff",
                "matching",
                "analyzing",
                "validating",
            ],
        )
        self.assertIn("b" * 40, gh.await_args_list[1].args[0])
        self.assertEqual(llm.await_count, 1)
        self.assertEqual(
            (result.sync_score, result.stage, len(result.findings)), (50, "complete", 1)
        )

    async def test_private_fork_rejected_before_model(self):
        replies = self.replies()
        replies[0]["head"]["repo"] = {"private": True}
        with (
            patch("docdrift.core.github.request", side_effect=replies),
            patch("docdrift.core.providers.request") as llm,
            self.assertRaises(CheckError),
        ):
            await check(self.url, config())
        llm.assert_not_awaited()

    async def test_changed_pr(self):
        replies = self.replies()
        replies[-1] = replies[0] | {"changed_files": 2}
        with (
            patch("docdrift.core.github.request", side_effect=replies),
            self.assertRaises(CheckError) as err,
        ):
            await check(self.url, config())
        self.assertEqual(err.exception.code, "snapshot_changed")

    async def test_probe_has_no_pr(self):
        with patch(
            "docdrift.core.providers.request", return_value=response([])
        ) as call:
            self.assertEqual(await probe(config()), {})
            self.assertNotIn("README", repr(call.await_args.kwargs["payload"]))

    async def test_empty_diff(self):
        s = replace(snapshot(), changes=(), files_in_scope=0, files_fully_checked=0)
        with patch("docdrift.core.providers.request") as llm:
            self.assertEqual((await analyze(s, config())).sync_score, 100)
            llm.assert_not_awaited()

    async def test_partial_not_clean(self):
        with patch("docdrift.core.providers.request", return_value=response([])):
            result = await analyze(replace(snapshot(), files_in_scope=2), config())
        self.assertIsNone(result.sync_score)
        self.assertEqual(result.stage, "partial")

    async def test_no_model_fallback(self):
        with (
            patch(
                "docdrift.core.providers.request",
                side_effect=CheckError("model_auth", "denied"),
            ) as llm,
            self.assertRaises(CheckError),
        ):
            await analyze(snapshot(), config())
        self.assertEqual(llm.await_count, 1)
