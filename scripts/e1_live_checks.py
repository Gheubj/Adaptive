"""Extended real E1 protocol. No synthetic results are accepted as live evidence."""

from __future__ import annotations

import hashlib
import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import psutil

from adaptive_local.models import LocalModel
from adaptive_local.runtimes.base import GenerationRequest, StreamEventType
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter

MODEL = "approved"
SEED = 3407
PROMPT = "Explain in one short sentence why repeatable measurements matter."
LONG_PROMPT = "Write a long numbered list of one hundred different everyday objects."


def require(condition, code):
    if not condition:
        raise RuntimeError(code)


def payload(prompt, *, stream=False, tokens=24):
    return {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": tokens,
        "temperature": 0,
        "seed": SEED,
        "stream": stream,
    }


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def sse(lines):
    for line in lines:
        if line.startswith("data: "):
            data = line[6:]
            yield data if data == "[DONE]" else json.loads(data)


def read_stream(events):
    pieces = []
    finish = None
    first = None
    done = False
    request_id = None
    for event in events:
        if event == "[DONE]":
            done = True
            break
        require("error" not in event, "unexpected_stream_error")
        request_id = request_id or event["id"]
        require(event["id"] == request_id, "mixed_request_ids")
        choice = event["choices"][0]
        text = choice["delta"].get("content", "")
        if text:
            first = first if first is not None else time.perf_counter()
            pieces.append(text)
        if choice["finish_reason"] is not None:
            finish = choice["finish_reason"]
    require(done and finish in {"stop", "length"} and bool(pieces), "incomplete_stream")
    return "".join(pieces), first, request_id


def http_answer(client, base, prompt, *, stream=False, tokens=24):
    start = time.perf_counter()
    options = payload(prompt, stream=stream, tokens=tokens)
    if stream:
        with client.stream("POST", base + "/v1/chat/completions", json=options) as response:
            response.raise_for_status()
            text, first, request_id = read_stream(sse(response.iter_lines()))
        return {
            "text": text,
            "request_id": request_id,
            "wall_seconds": time.perf_counter() - start,
            "ttft_seconds": first - start,
        }
    response = client.post(base + "/v1/chat/completions", json=options)
    response.raise_for_status()
    body = response.json()
    choice = body["choices"][0]
    require(choice["finish_reason"] in {"stop", "length"}, "invalid_finish_reason")
    text = choice["message"]["content"]
    require(bool(text.strip()), "empty_answer")
    return {
        "text": text,
        "request_id": body["id"],
        "wall_seconds": time.perf_counter() - start,
        "completion_tokens": body["usage"]["completion_tokens"],
    }


def observed_runtime(memory):
    children = psutil.Process(memory.process.pid).children(recursive=True)
    require(len(children) == 1, "expected_one_owned_runtime")
    return children[0]


def wait_stopped(process):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            if not process.is_running() or process.status() == psutil.STATUS_ZOMBIE:
                return
        except psutil.NoSuchProcess:
            return
        time.sleep(0.05)
    raise RuntimeError("cancelled_runtime_survived")


def cancel_and_recover(client, base, memory, *, disconnect):
    before = observed_runtime(memory)
    start = time.perf_counter()
    with client.stream(
        "POST", base + "/v1/chat/completions", json=payload(LONG_PROMPT, stream=True, tokens=512)
    ) as response:
        response.raise_for_status()
        events = sse(response.iter_lines())
        request_id = None
        for event in events:
            require(event != "[DONE]" and "error" not in event, "no_cancellable_stream")
            if event["choices"][0]["delta"].get("content"):
                request_id = event["id"]
                break
        require(request_id is not None, "no_cancellable_content")
        if not disconnect:
            cancellation = client.post(base + f"/v1/requests/{request_id}/cancel")
            cancellation.raise_for_status()
            require(cancellation.json()["cancelled"] is True, "cancel_not_accepted")
            terminal = list(events)
            require("[DONE]" not in terminal, "cancel_reported_success")
            require(
                any(
                    isinstance(x, dict) and x.get("error", {}).get("type") == "request_cancelled"
                    for x in terminal
                ),
                "cancel_terminal_error_missing",
            )
    wait_stopped(before)
    cleanup_seconds = time.perf_counter() - start
    recovered = http_answer(client, base, "Reply with exactly: ok", tokens=8)
    require(recovered["text"].strip().lower() == "ok", "recovery_answer_failed")
    require(recovered["request_id"] != request_id, "request_id_reused")
    stale = client.post(base + f"/v1/requests/{request_id}/cancel")
    stale.raise_for_status()
    require(stale.json()["cancelled"] is False, "stale_cancel_accepted")
    return {
        "passed": True,
        "cleanup_seconds_from_request_start": cleanup_seconds,
        "recovery_seconds": recovered["wall_seconds"],
        "stale_cancel_rejected": True,
    }


def check_clients(client, base, token):
    prompts = ("Reply with exactly: ok", "Reply with exactly: yes")
    expected = [http_answer(client, base, prompt, tokens=8)["text"] for prompt in prompts]
    require([x.strip().lower() for x in expected] == ["ok", "yes"], "isolation_control_quality")

    barrier = threading.Barrier(2, timeout=10)

    def isolated(prompt):
        with httpx.Client(
            timeout=150, trust_env=False, headers={"Authorization": f"Bearer {token}"}
        ) as independent:
            barrier.wait()
            return http_answer(independent, base, prompt, stream=True, tokens=8)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(isolated, prompts))
    require([x["text"] for x in results] == expected, "concurrent_output_mismatch")
    require(results[0]["request_id"] != results[1]["request_id"], "mixed_client_ids")
    return {
        "passed": True,
        "independent_http_clients": 2,
        "output_equivalence": True,
        "cache_reuse_claimed": False,
        "execution": "serialized managed session",
    }


def core_stream(adapter, request):
    start = time.perf_counter()
    first = None
    finish = None
    pieces = []
    for event in adapter.stream_events(request):
        if event.event_type == StreamEventType.TEXT:
            if event.text:
                first = first if first is not None else time.perf_counter()
                pieces.append(event.text)
        elif event.event_type == StreamEventType.TERMINAL:
            finish = event.finish_reason
        else:
            raise RuntimeError("core_stream_error")
    require(first is not None and finish in {"stop", "length"}, "core_stream_incomplete")
    return {
        "stream_wall_seconds": time.perf_counter() - start,
        "stream_ttft_seconds": first - start,
        "stream_output_sha256": digest("".join(pieces)),
    }


def warm_pairs(runtime, model, config, private, running_api, evidence):
    """Compare resident core and API, not a fictional persistent CLI command."""
    orders = [("core", "api")] * 2 + [("api", "core")] * 2
    random.Random(SEED).shuffle(orders)
    request = GenerationRequest(PROMPT, max_tokens=24, temperature=0, seed=SEED)
    for block, order in enumerate(orders, 1):
        pair = {"block": block, "order": order, "rows": {}}
        evidence.append(pair)
        for mode in order:
            if mode == "core":
                with LlamaCppAdapter(
                    runtime, threads=1, context_length=2048, cache_prompt=False
                ) as adapter:
                    adapter.load(LocalModel(MODEL, model))
                    adapter.generate(request)  # excluded warmup
                    started = time.perf_counter()
                    answer = adapter.generate(request)
                    elapsed = time.perf_counter() - started
                    row = {
                        "wall_seconds": elapsed,
                        "completion_tokens": answer.generated_tokens,
                        "output_sha256": digest(answer.text),
                    }
                    row.update(core_stream(adapter, request))
                    resident = psutil.Process(adapter.process.pid)
                    row["resident_runtime_rss_bytes"] = resident.memory_info().rss
            else:
                with running_api(config, private) as (client, base, _, memory, _):
                    http_answer(client, base, PROMPT)  # excluded warmup
                    answer = http_answer(client, base, PROMPT)
                    row = {key: answer[key] for key in ("wall_seconds", "completion_tokens")}
                    row["output_sha256"] = digest(answer["text"])
                    streamed = http_answer(client, base, PROMPT, stream=True)
                    row.update(
                        stream_wall_seconds=streamed["wall_seconds"],
                        stream_ttft_seconds=streamed["ttft_seconds"],
                        stream_output_sha256=digest(streamed["text"]),
                        resident_runtime_rss_bytes=observed_runtime(memory).memory_info().rss,
                    )
            require(
                row["wall_seconds"] > 0
                and isinstance(row["completion_tokens"], int)
                and row["completion_tokens"] > 0,
                "invalid_warm_sample",
            )
            row["effective_tokens_per_second"] = row["completion_tokens"] / row["wall_seconds"]
            pair["rows"][mode] = row
        core, api = pair["rows"]["core"], pair["rows"]["api"]
        pair["output_equivalent"] = core["output_sha256"] == api["output_sha256"]
        pair["stream_output_equivalent"] = (
            core["stream_output_sha256"] == api["stream_output_sha256"]
        )
        require(
            pair["output_equivalent"]
            and pair["stream_output_equivalent"]
            and core["completion_tokens"] == api["completion_tokens"],
            "warm_output_mismatch",
        )


def check_resource_rejection(config, private, running_api):
    # Set an intentionally prohibitive reservation; never allocate extra memory.
    # This proves the configured admission gate over real HTTP, not OS pressure control.
    strict_config = private / "strict-admission.toml"
    reserve = psutil.virtual_memory().total * 2
    strict_config.write_text(
        config.read_text() + f"\n[adaptive.resource_policy]\nsafety_reserve_bytes={reserve}\n"
    )
    with running_api(strict_config, private) as (client, base, _, memory, _):
        with client.stream(
            "POST", base + "/v1/chat/completions", json=payload(PROMPT, stream=True)
        ) as response:
            require(response.status_code == 503, "resource_rejection_not_http_503")
            require(
                json.loads(response.read())["error"]["type"] == "resource_exhausted",
                "wrong_error_type",
            )
        require(
            not psutil.Process(memory.process.pid).children(), "runtime_started_after_rejection"
        )
    return {"passed": True, "configured_reserve_rejection": True, "runtime_not_started": True}
