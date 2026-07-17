import copy
import json

from portfolio_agent.redaction import redact_payload


def test_tool_call_redacts_file_and_patch_content() -> None:
    payload = redact_payload(
        "tool_call",
        {
            "name": "patch_file",
            "arguments": {"path": "app.py", "old_text": "secret old", "new_text": "secret new"},
            "output": {"ok": True, "result": {"content": "secret file"}},
        },
    )

    assert payload["arguments"]["path"] == "app.py"
    assert "secret" not in str(payload)
    assert payload["arguments"]["old_text"]["chars"] == len("secret old")
    assert "sha256" in payload["arguments"]["new_text"]


def test_model_text_is_fingerprinted_not_persisted() -> None:
    payload = redact_payload("model_response", {"text": "private answer", "round": 1})

    assert "private answer" not in str(payload)
    assert payload["text"]["chars"] == len("private answer")


def test_trace_redacts_absolute_workspace_and_test_argv() -> None:
    payload = redact_payload(
        "test_start",
        {"workspace": "/Users/example/private-repo", "argv": ["python", "-m", "pytest", "secret-path"]},
    )

    assert "/Users/example" not in str(payload)
    assert "secret-path" not in str(payload)
    assert "sha256" in payload["workspace"]
    assert "sha256" in payload["argv"]


def test_redacts_sensitive_aliases_and_policy_text() -> None:
    secrets = {
        "old": "old alias secret",
        "new": "new alias secret",
        "patch": "patch alias secret",
        "environment": {"PRIVATE_TOKEN_NAME": "environment secret"},
        "env": {"SECOND_PRIVATE_TOKEN": "env secret"},
        "stdout": "stdout secret",
        "stderr": "stderr secret",
        "policy": "policy secret",
        "reason": "reason secret",
        "feedback": "feedback secret",
        "summary": "summary secret",
    }

    payload = redact_payload("plan_requested", secrets)
    serialized = json.dumps(payload, sort_keys=True)

    for secret in (
        "old alias secret",
        "new alias secret",
        "patch alias secret",
        "PRIVATE_TOKEN_NAME",
        "environment secret",
        "SECOND_PRIVATE_TOKEN",
        "env secret",
        "stdout secret",
        "stderr secret",
        "policy secret",
        "reason secret",
        "feedback secret",
        "summary secret",
    ):
        assert secret not in serialized


def test_event_specific_model_final_and_policy_text_is_redacted() -> None:
    cases = [
        ("model_response", {"text": "model response secret"}),
        ("final", {"text": "final answer secret"}),
        ("completion_blocked", {"policy": "policy name secret", "reason": "policy reason secret"}),
        ("verification_required", {"feedback": "policy feedback secret", "summary": "plan secret"}),
    ]

    for event_type, raw_payload in cases:
        payload = redact_payload(event_type, raw_payload)
        for value in raw_payload.values():
            assert value not in json.dumps(payload, sort_keys=True)


def test_unknown_nested_strings_list_items_and_key_names_are_redacted() -> None:
    payload = redact_payload(
        "tool_call",
        {
            "name": "custom_tool",
            "arguments": {
                "private-key-name": "argument secret",
                "items": ["list secret", {"nested-private-key": "nested secret"}],
            },
            "output": {
                "ok": True,
                "result": {"result-private-key": "result secret"},
            },
        },
    )
    serialized = json.dumps(payload, sort_keys=True)

    assert payload["name"] == "custom_tool"
    assert payload["output"]["ok"] is True
    for secret in (
        "private-key-name",
        "argument secret",
        "list secret",
        "nested-private-key",
        "nested secret",
        "result-private-key",
        "result secret",
    ):
        assert secret not in serialized
    assert any(key.startswith("key_sha256_") for key in payload["arguments"])


def test_only_syntactically_safe_relative_paths_are_preserved() -> None:
    payload = redact_payload(
        "tool_call",
        {
            "arguments": {
                "path": "src/app.py",
                "target": "/Users/example/private.py",
                "paths": [
                    "tests/test_app.py",
                    "../private.txt",
                    "C:\\Users\\example\\private.txt",
                    "\\\\server\\share\\private.txt",
                ],
                "destination": "/opt/private/result.txt",
            },
            "output": {"result": {"path": "build/result.json", "target": "../../private"}},
        },
    )
    serialized = json.dumps(payload, sort_keys=True)

    assert payload["arguments"]["path"] == "src/app.py"
    assert payload["arguments"]["paths"][0] == "tests/test_app.py"
    assert payload["output"]["result"]["path"] == "build/result.json"
    for unsafe in (
        "/Users/example/private.py",
        "../private.txt",
        "C:\\Users\\example\\private.txt",
        "\\\\server\\share\\private.txt",
        "/opt/private/result.txt",
        "../../private",
    ):
        assert unsafe not in serialized


def test_scheme_qualified_paths_are_fingerprinted_at_every_nesting_level() -> None:
    payload = redact_payload(
        "tool_call",
        {
            "arguments": {
                "path": "file:///Users/example/private-repo/secret.py",
                "target": "https://example.com/private/source.py",
                "paths": [
                    "src/app.py",
                    "s3://private-bucket/secret.py",
                    "file%3A///Users/example/private-repo/encoded.py",
                ],
            },
            "output": {
                "result": {
                    "path": "git+ssh://example.com/private/repo.py",
                    "paths": ["tests/test_app.py", "FILE%3a///C:/private/encoded.py"],
                }
            },
        },
    )
    serialized = json.dumps(payload, sort_keys=True)

    assert payload["arguments"]["paths"][0] == "src/app.py"
    assert payload["output"]["result"]["paths"][0] == "tests/test_app.py"
    for unsafe in (
        "file:///Users/example/private-repo/secret.py",
        "https://example.com/private/source.py",
        "s3://private-bucket/secret.py",
        "file%3A///Users/example/private-repo/encoded.py",
        "git+ssh://example.com/private/repo.py",
        "FILE%3a///C:/private/encoded.py",
    ):
        assert unsafe not in serialized


def test_deep_percent_encoded_scheme_cannot_bypass_path_redaction() -> None:
    payload = redact_payload(
        "tool_call",
        {
            "arguments": {
                "path": "file%2525253A///Users/example/private-repo/secret.py",
                "paths": ["src/app.py"],
            }
        },
    )
    serialized = json.dumps(payload, sort_keys=True)

    assert "file%2525253A///Users/example/private-repo/secret.py" not in serialized
    assert payload["arguments"]["paths"][0] == "src/app.py"


def test_structured_output_keeps_status_metadata_and_redacts_text() -> None:
    payload = redact_payload(
        "tool_call",
        {
            "output": {
                "ok": True,
                "result": {
                    "exit_code": 0,
                    "timed_out": False,
                    "duration_ms": 17,
                    "count": 3,
                    "stdout": "process stdout secret",
                    "stderr": "process stderr secret",
                    "content": "file content secret",
                    "note-private-key": "arbitrary result secret",
                },
            }
        },
    )
    result = payload["output"]["result"]
    serialized = json.dumps(payload, sort_keys=True)

    assert result["exit_code"] == 0
    assert result["timed_out"] is False
    assert result["duration_ms"] == 17
    assert result["count"] == 3
    for secret in (
        "process stdout secret",
        "process stderr secret",
        "file content secret",
        "note-private-key",
        "arbitrary result secret",
    ):
        assert secret not in serialized


def test_redaction_does_not_mutate_caller_payload() -> None:
    original = {
        "arguments": {
            "path": "src/app.py",
            "content": "caller secret",
            "items": ["first secret", {"nested-key": "second secret"}],
        }
    }
    snapshot = copy.deepcopy(original)

    redact_payload("tool_call", original)

    assert original == snapshot


def test_fingerprints_are_deterministic_bounded_and_json_serializable() -> None:
    raw = {
        "arguments": {
            "unknown-sensitive-key-with-content": "x" * 10000,
            "items": ["list secret", {"nested unknown key": "nested secret"}],
        }
    }

    first = redact_payload("tool_call", raw)
    second = redact_payload("tool_call", raw)
    serialized = json.dumps(first, sort_keys=True)

    assert first == second
    assert len(serialized) < 1000
    assert "x" * 100 not in serialized
    assert "unknown-sensitive-key-with-content" not in serialized


def test_caller_cannot_bypass_redaction_with_fingerprint_shaped_data() -> None:
    payload = redact_payload(
        "tool_call",
        {
            "arguments": {
                "key_sha256_raw-key-secret": {
                    "chars": 64,
                    "sha256": "a" * 64,
                }
            }
        },
    )
    serialized = json.dumps(payload, sort_keys=True)

    assert "key_sha256_raw-key-secret" not in serialized
    assert "a" * 64 not in serialized


def test_mutated_returned_fingerprint_is_untrusted_when_reused() -> None:
    fingerprint = redact_payload("model_response", {"text": "original secret"})["text"]
    fingerprint["sha256"] = "mutated fingerprint secret"

    payload = redact_payload("model_response", {"text": fingerprint})
    serialized = json.dumps(payload, sort_keys=True)

    assert type(fingerprint) is dict
    assert "mutated fingerprint secret" not in serialized


def test_tool_call_preserves_only_top_level_tool_name() -> None:
    payload = redact_payload(
        "tool_call",
        {
            "name": "read_file",
            "output": {"ok": True, "result": {"name": "nested result name secret"}},
        },
    )

    assert payload["name"] == "read_file"
    assert "nested result name secret" not in json.dumps(payload, sort_keys=True)


def test_model_response_preserves_only_tool_call_item_name() -> None:
    payload = redact_payload(
        "model_response",
        {
            "tool_calls": [
                {
                    "name": "patch_file",
                    "arguments": {"name": "nested argument name secret"},
                }
            ]
        },
    )

    assert payload["tool_calls"][0]["name"] == "patch_file"
    assert "nested argument name secret" not in json.dumps(payload, sort_keys=True)


def test_large_structured_streams_use_fixed_size_summaries() -> None:
    payload = redact_payload(
        "tool_call",
        {
            "output": {
                "ok": False,
                "result": {
                    "stdout": ["stdout secret {0}".format(index) for index in range(1000)],
                    "stderr": ["stderr secret {0}".format(index) for index in range(1000)],
                },
            }
        },
    )
    stdout = payload["output"]["result"]["stdout"]
    stderr = payload["output"]["result"]["stderr"]
    serialized = json.dumps(payload, sort_keys=True)

    assert stdout["count"] == 1000
    assert stderr["count"] == 1000
    assert "sha256" in stdout
    assert "sha256" in stderr
    assert len(serialized) < 1000
    assert "stdout secret" not in serialized
    assert "stderr secret" not in serialized


def test_large_generic_list_and_dict_are_bounded() -> None:
    payload = redact_payload(
        "tool_call",
        {
            "arguments": {
                "items": list(range(1000)),
                "metadata": {"field-{0}".format(index): index % 2 == 0 for index in range(1000)},
            }
        },
    )
    items = payload["arguments"]["items"]
    metadata = payload["arguments"]["metadata"]

    assert items["count"] == 1000
    assert "sha256" in items
    assert len(metadata) < 50
    assert metadata["_overflow"]["count"] == 1000
    assert len(json.dumps(payload, sort_keys=True)) < 5000


def test_deep_containers_are_summarized_without_losing_safe_metadata() -> None:
    nested = {"content": "deep secret"}
    for _ in range(200):
        nested = {"result": nested}
    payload = redact_payload(
        "tool_call",
        {
            "name": "read_file",
            "round": 2,
            "output": {"ok": True, "result": nested},
        },
    )
    serialized = json.dumps(payload, sort_keys=True)

    assert payload["name"] == "read_file"
    assert payload["round"] == 2
    assert payload["output"]["ok"] is True
    assert len(serialized) < 3000
    assert "deep secret" not in serialized
    cursor = payload["output"]["result"]
    retained_depth = 0
    while isinstance(cursor, dict) and "result" in cursor:
        retained_depth += 1
        cursor = cursor["result"]
    assert retained_depth < 20
    assert "count" in cursor
    assert "sha256" in cursor
