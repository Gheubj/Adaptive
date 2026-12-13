from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx

from adaptive_local.errors import (
    InferenceTimeoutError,
    ModelNotFoundError,
    RuntimeCrashedError,
    RuntimeUnavailableError,
    UnsupportedCapabilityError,
)
from adaptive_local.models import LocalModel
from adaptive_local.resources.ownership import OwnedProcess, OwnedProcessRegistry
from adaptive_local.runtimes.artifacts import sha256_file
from adaptive_local.runtimes.base import (
    GenerationRequest,
    GenerationResult,
    RuntimeAdapter,
    RuntimeMetadata,
    StreamEvent,
    StreamEventType,
    StreamingGenerationResult,
)
from adaptive_local.runtimes.errors import (
    GenerationCancelledError,
    InvalidRuntimeConfigurationError,
    UnsupportedOperationError,
)
from adaptive_local.runtimes.lifecycle import Lifecycle
from adaptive_local.runtimes.schemas import (
    LifecycleState,
    MemoryEstimate,
    RuntimeCapability,
    RuntimeConfig,
    RuntimeConfigurationChange,
    RuntimeConfigurationChangeAssessment,
    SupportStatus,
    ValidatedRuntimeConfig,
)


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


class LlamaCppAdapter(RuntimeAdapter):
    """Minimal llama.cpp adapter. Its HTTP transport is internal and loopback-only."""

    def __init__(
        self,
        executable: Path,
        *,
        threads: int = 6,
        threads_batch: int | None = None,
        affinity_cpu_ids: tuple[int, ...] = (),
        context_length: int = 2048,
        batch_size: int | None = None,
        microbatch_size: int | None = None,
        mmap: bool | None = None,
        numa: str | None = None,
        lookup_ngram_min: int | None = None,
        lookup_ngram_max: int | None = None,
        verified_lookup_ngram: bool = False,
        cache_prompt: bool = False,
        load_timeout_seconds: float = 60,
        runtime_id: str = "llama.cpp",
    ):
        self.executable = executable
        self.threads = threads
        self.threads_batch = threads_batch
        self.affinity_cpu_ids = affinity_cpu_ids
        self.context_length = context_length
        self.batch_size = batch_size
        self.microbatch_size = microbatch_size
        self.mmap = mmap
        self.numa = numa
        if (lookup_ngram_min is None) != (lookup_ngram_max is None):
            raise ValueError("lookup n-gram bounds must be supplied together")
        if lookup_ngram_min is not None and (
            lookup_ngram_min < 1 or lookup_ngram_min > lookup_ngram_max
        ):
            raise ValueError("invalid lookup n-gram bounds")
        self.lookup_ngram_min = lookup_ngram_min
        self.lookup_ngram_max = lookup_ngram_max
        self.verified_lookup_ngram = verified_lookup_ngram
        self.cache_prompt = cache_prompt
        self.load_timeout_seconds = load_timeout_seconds
        self.runtime_id = runtime_id
        self.process: subprocess.Popen[str] | None = None
        self.model: LocalModel | None = None
        self.port: int | None = None
        initial = LifecycleState.STOPPED if self.available() else LifecycleState.UNAVAILABLE
        self.lifecycle = Lifecycle(initial)
        self._cancel = threading.Event()
        self._generation_state_lock = threading.RLock()
        self._last_stream_finish_reason: str | None = None
        self._last_stream_prompt_tokens: int | None = None
        self._last_stream_generated_tokens: int | None = None
        self._stderr = None
        self._effective_configuration: dict[str, object] | None = None
        self._owned_process: OwnedProcess | None = None
        self._owned_registry = OwnedProcessRegistry()
        self._registration_cleanup_error: str | None = None

    def detect_capabilities(self) -> tuple[RuntimeCapability, ...]:
        status = SupportStatus.DETECTED if self.available() else SupportStatus.UNSUPPORTED
        evidence = (str(self.executable),) if self.available() else ()
        return (
            RuntimeCapability(capability_id="gguf", status=status, evidence=evidence),
            RuntimeCapability(capability_id="streaming", status=status, evidence=evidence),
            RuntimeCapability(
                capability_id="cancellation",
                status=SupportStatus.VERIFIED if self.available() else status,
                evidence=("owned-process termination fallback",) if self.available() else (),
                limitation="cancellation stops the owned server and requires model reload",
            ),
            RuntimeCapability(
                capability_id="dynamic-resource-update",
                status=SupportStatus.UNSUPPORTED,
                limitation="llama-server requires restart for Phase 3 parameters",
            ),
        )

    def owned_process_identity(self) -> tuple[OwnedProcessRegistry, OwnedProcess] | None:
        """Return verified ownership evidence for opt-in process-local controls."""
        if self._owned_process is None or not self._owned_registry.validate(self._owned_process):
            return None
        return self._owned_registry, self._owned_process

    def validate_configuration(self, config: RuntimeConfig) -> ValidatedRuntimeConfig:
        unsupported = []
        if config.runtime_id != self.runtime_id:
            raise InvalidRuntimeConfigurationError(f"runtime_id must be {self.runtime_id}")
        if config.backend != "cpu":
            unsupported.append("backend")
        if config.gpu_layers:
            unsupported.append("gpu_layers")
        if config.device_ids:
            unsupported.append("device_ids")
        for name in ("flash_attention", "kv_cache_type"):
            if getattr(config, name) is not None:
                unsupported.append(name)
        effective = {
            "backend": "cpu",
            "cpu_threads": config.cpu_threads,
            "context_size": config.context_size,
            "batch_size": config.batch_size,
            "microbatch_size": config.microbatch_size,
            "mmap": config.mmap,
            "numa": config.numa,
            "seed": config.seed,
            "startup_timeout": config.startup_timeout,
            "request_timeout": config.request_timeout,
        }
        return ValidatedRuntimeConfig(
            requested=config,
            effective=effective,
            unsupported_parameters=tuple(unsupported),
            warnings=("unsupported parameters are rejected rather than ignored",)
            if unsupported
            else (),
            valid=not unsupported,
        )

    def classify_configuration_change(
        self, current: RuntimeConfig, candidate: RuntimeConfig
    ) -> RuntimeConfigurationChangeAssessment:
        """Describe llama-server's verified, process-scoped configuration limits."""
        changed = tuple(
            name
            for name in RuntimeConfig.model_fields
            if getattr(current, name) != getattr(candidate, name)
        )
        if not changed:
            return RuntimeConfigurationChangeAssessment(
                change=RuntimeConfigurationChange.LIVE_SUPPORTED,
                reason="candidate matches the current effective configuration",
            )

        try:
            validated = self.validate_configuration(candidate)
        except InvalidRuntimeConfigurationError as error:
            return RuntimeConfigurationChangeAssessment(
                change=RuntimeConfigurationChange.UNSUPPORTED,
                changed_fields=changed,
                reason=str(error),
            )
        if not validated.valid:
            return RuntimeConfigurationChangeAssessment(
                change=RuntimeConfigurationChange.UNSUPPORTED,
                changed_fields=changed,
                reason="candidate contains unsupported llama.cpp parameters: "
                + ", ".join(validated.unsupported_parameters),
            )

        live_fields = {"startup_timeout", "request_timeout"}
        quality_or_identity_fields = {
            "model_id",
            "model_path",
            "artifact_id",
            "context_size",
            "seed",
        }
        if set(changed).issubset(live_fields):
            return RuntimeConfigurationChangeAssessment(
                change=RuntimeConfigurationChange.LIVE_SUPPORTED,
                changed_fields=changed,
                reason="client-side timeout controls do not change the running llama-server",
            )
        return RuntimeConfigurationChangeAssessment(
            change=RuntimeConfigurationChange.RESTART_REQUIRED,
            changed_fields=changed,
            requires_explicit_authorization=bool(set(changed) & quality_or_identity_fields),
            reason="llama-server applies runtime resource and model settings at process startup",
        )

    def estimate_memory(self, config: RuntimeConfig) -> MemoryEstimate:
        size = config.model_path.stat().st_size if config.model_path.is_file() else None
        if size is None:
            return MemoryEstimate(
                confidence="unknown",
                source="model file unavailable",
                limitations=("runtime allocation cannot be estimated",),
            )
        context_allowance = config.context_size * 1024 * 64
        return MemoryEstimate(
            minimum_bytes=size,
            maximum_bytes=size + context_allowance + 512 * 1024**2,
            confidence="low",
            source="weight file size plus bounded context/process allowance",
            limitations=(
                "not a runtime-reported allocation",
                "architecture-dependent KV size unknown",
            ),
        )

    def available(self) -> bool:
        return self.executable.is_file() and os.access(self.executable, os.X_OK)

    def validate(self, model: LocalModel) -> tuple[str, ...]:
        problems = []
        if not self.available():
            problems.append(f"llama.cpp runtime unavailable: {self.executable}")
        if not model.path.is_file():
            problems.append(f"model file not found: {model.path}")
        elif model.path.suffix.lower() != ".gguf":
            problems.append(f"unsupported model format: {model.path.suffix or 'none'}")
        return tuple(problems)

    def _base_url(self) -> str:
        if self.port is None:
            raise RuntimeUnavailableError("llama.cpp runtime is not loaded")
        return f"http://127.0.0.1:{self.port}"

    def load(self, model: LocalModel) -> None:
        problems = self.validate(model)
        if problems:
            if any("model file not found" in item for item in problems):
                raise ModelNotFoundError("; ".join(problems))
            if any("format" in item for item in problems):
                raise UnsupportedCapabilityError("; ".join(problems))
            raise RuntimeUnavailableError("; ".join(problems))
        if self.process and self.process.poll() is None and self.model == model:
            return
        self.unload()
        self.lifecycle.transition(LifecycleState.STARTING)
        self._cancel.clear()
        self.port = _free_loopback_port()
        self._stderr = tempfile.TemporaryFile(mode="w+")
        command = [
            str(self.executable),
            "-m",
            str(model.path),
            "--host",
            "127.0.0.1",
            "--port",
            str(self.port),
            "-t",
            str(self.threads),
            "-c",
            str(self.context_length),
            "--metrics",
        ]
        if self.threads_batch is not None:
            command.extend(("--threads-batch", str(self.threads_batch)))
        if self.batch_size is not None:
            command.extend(("--batch-size", str(self.batch_size)))
        if self.microbatch_size is not None:
            command.extend(("--ubatch-size", str(self.microbatch_size)))
        if self.affinity_cpu_ids:
            command.extend(("--cpu-range", ",".join(map(str, self.affinity_cpu_ids))))
        if self.mmap is not None:
            command.extend(("--load-mode", "mmap" if self.mmap else "none"))
        if self.numa is not None:
            command.extend(("--numa", self.numa))
        if self.lookup_ngram_min is not None:
            if not self.verified_lookup_ngram:
                raise RuntimeUnavailableError(
                    "n-gram lookup requires exact verified runtime compatibility evidence"
                )
            command.extend(("--lookup-ngram-min", str(self.lookup_ngram_min)))
            command.extend(("--lookup-ngram-max", str(self.lookup_ngram_max)))
        self.process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=self._stderr,
            text=True,
            start_new_session=True,
        )
        try:
            self._owned_process = self._owned_registry.register(self.process)
        except Exception as error:
            # This is still the exact Popen handle created above. Do not route cleanup through
            # ownership checks that cannot succeed; terminate only this direct child handle.
            try:
                self.process.terminate()
                self.process.wait(timeout=5)
            except (OSError, subprocess.SubprocessError) as cleanup_error:
                self._registration_cleanup_error = (
                    f"{cleanup_error.__class__.__name__}: {cleanup_error}"
                )
                # Keep the direct child handle: losing it would prevent a bounded later cleanup.
                self.lifecycle.transition(LifecycleState.FAILED)
                raise RuntimeUnavailableError(
                    "could not establish owned runtime identity; direct-child cleanup incomplete"
                ) from error
            self.process = None
            self.lifecycle.transition(LifecycleState.FAILED)
            raise RuntimeUnavailableError("could not establish owned runtime identity") from error
        self.model = model
        deadline = time.monotonic() + self.load_timeout_seconds
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                diagnostic = self.process.stderr or self._stderr
                diagnostic.seek(0)
                error = diagnostic.read()
                self.lifecycle.transition(LifecycleState.FAILED)
                self.unload()
                raise RuntimeCrashedError(f"llama.cpp exited during model load: {error[-2000:]}")
            try:
                if httpx.get(f"{self._base_url()}/health", timeout=1).status_code == 200:
                    self._effective_configuration = {
                        "threads": self.threads,
                        "threads_batch": self.threads_batch or self.threads,
                        "context_length": self.context_length,
                        "batch_size": self.batch_size,
                        "microbatch_size": self.microbatch_size,
                        "mmap": self.mmap,
                        "numa": self.numa,
                        "cache_prompt": self.cache_prompt,
                        "host": "127.0.0.1",
                    }
                    self.lifecycle.transition(LifecycleState.READY)
                    return
            except httpx.HTTPError:
                time.sleep(0.1)
        self.lifecycle.transition(LifecycleState.FAILED)
        self.unload()
        raise InferenceTimeoutError(
            f"llama.cpp did not load the model within {self.load_timeout_seconds:g}s"
        )

    def _payload(self, request: GenerationRequest, stream: bool) -> dict[str, object]:
        if not self.model or not self.process or self.process.poll() is not None:
            raise RuntimeUnavailableError("no model is loaded")
        return {
            "model": self.model.model_id,
            "messages": (
                [{"role": role, "content": content} for role, content in request.messages]
                if request.messages is not None
                else [{"role": "user", "content": request.prompt}]
            ),
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "seed": request.seed,
            "cache_prompt": self.cache_prompt,
            "stream": stream,
            **({"stream_options": {"include_usage": True}} if stream else {}),
        }

    @contextmanager
    def _generation_scope(self):
        """Use the same cancellation lifecycle for ordinary and streamed requests."""
        with self._generation_state_lock:
            if self.lifecycle.state != LifecycleState.READY:
                raise RuntimeUnavailableError(f"runtime is not ready: {self.lifecycle.state}")
            self._cancel.clear()
            self.lifecycle.transition(LifecycleState.GENERATING)
        try:
            yield
            if self._cancel.is_set():
                raise GenerationCancelledError("generation was cancelled")
        except Exception as error:
            if self._cancel.is_set():
                raise GenerationCancelledError("generation was cancelled") from error
            with self._generation_state_lock:
                if self.lifecycle.state == LifecycleState.GENERATING:
                    self.lifecycle.transition(LifecycleState.FAILED)
            raise
        finally:
            with self._generation_state_lock:
                if self.lifecycle.state == LifecycleState.GENERATING:
                    self.lifecycle.transition(LifecycleState.READY)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        with self._generation_scope():
            return self._generate(request)

    def _generate(self, request: GenerationRequest) -> GenerationResult:
        payload = self._payload(request, False)
        started = time.perf_counter()
        try:
            response = httpx.post(
                f"{self._base_url()}/v1/chat/completions",
                json=payload,
                timeout=request.timeout_seconds,
            )
        except httpx.TimeoutException as error:
            raise InferenceTimeoutError(
                f"inference timed out after {request.timeout_seconds:g}s"
            ) from error
        except httpx.HTTPError as error:
            raise RuntimeCrashedError(f"llama.cpp request failed: {error}") from error
        if response.status_code != 200:
            raise RuntimeCrashedError(
                f"llama.cpp returned HTTP {response.status_code}: {response.text[:1000]}"
            )
        body = response.json()
        usage, timings = body.get("usage", {}), body.get("timings", {})
        return GenerationResult(
            text=body["choices"][0]["message"]["content"],
            prompt_tokens=usage.get("prompt_tokens"),
            generated_tokens=usage.get("completion_tokens"),
            elapsed_seconds=time.perf_counter() - started,
            tokens_per_second=timings.get("predicted_per_second"),
            prompt_tokens_per_second=timings.get("prompt_per_second"),
            finish_reason=body["choices"][0].get("finish_reason"),
        )

    def stream(self, request: GenerationRequest) -> Iterator[str]:
        with self._generation_scope():
            yield from self._stream(request)

    def _stream(self, request: GenerationRequest) -> Iterator[str]:
        payload = self._payload(request, True)
        self._last_stream_finish_reason = None
        self._last_stream_prompt_tokens = None
        self._last_stream_generated_tokens = None
        done = False
        try:
            with httpx.stream(
                "POST",
                f"{self._base_url()}/v1/chat/completions",
                json=payload,
                timeout=request.timeout_seconds,
            ) as response:
                if response.status_code != 200:
                    raise RuntimeCrashedError(
                        f"llama.cpp returned HTTP {response.status_code}: {response.read()[:1000]}"
                    )
                for line in response.iter_lines():
                    if self._cancel.is_set():
                        raise GenerationCancelledError("generation was cancelled")
                    if not line.startswith("data: "):
                        continue
                    if line == "data: [DONE]":
                        done = True
                        break
                    body = json.loads(line[6:])
                    if body.get("error"):
                        raise RuntimeCrashedError("llama.cpp returned a streaming error")
                    usage = body.get("usage")
                    if isinstance(usage, dict):
                        prompt = usage.get("prompt_tokens")
                        generated = usage.get("completion_tokens")
                        if (
                            type(prompt) is int
                            and prompt >= 0
                            and type(generated) is int
                            and generated >= 0
                        ):
                            self._last_stream_prompt_tokens = prompt
                            self._last_stream_generated_tokens = generated
                    choices = body.get("choices") or []
                    if not choices:
                        continue
                    choice = choices[0]
                    if choice.get("finish_reason") is not None:
                        self._last_stream_finish_reason = choice["finish_reason"]
                    text = choice.get("delta", {}).get("content", "")
                    if text:
                        yield text
                if not done:
                    raise RuntimeCrashedError("llama.cpp stream closed before [DONE]")
        except httpx.TimeoutException as error:
            raise InferenceTimeoutError(
                f"inference timed out after {request.timeout_seconds:g}s"
            ) from error
        except httpx.HTTPError as error:
            raise RuntimeCrashedError(f"llama.cpp stream failed: {error}") from error

    def stream_events(self, request: GenerationRequest) -> Iterator[StreamEvent]:
        started = time.perf_counter()
        sequence = 0
        for text in self.stream(request):
            yield StreamEvent(sequence, StreamEventType.TEXT, text=text)
            sequence += 1
        yield StreamEvent(
            sequence,
            StreamEventType.TERMINAL,
            finish_reason=self._last_stream_finish_reason,
            prompt_tokens=self._last_stream_prompt_tokens,
            generated_tokens=self._last_stream_generated_tokens,
            elapsed_seconds=time.perf_counter() - started,
        )

    def cancel(self) -> bool:
        with self._generation_state_lock:
            if self.lifecycle.state != LifecycleState.GENERATING:
                return False
            self.lifecycle.transition(LifecycleState.CANCELLING)
            self._cancel.set()
            process = self.process
        if process and process.poll() is None:
            self._signal_owned(process, signal.SIGTERM)
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                self._signal_owned(process, signal.SIGKILL)
                process.wait(2)
        self.process = None
        self.model = None
        self.port = None
        self.lifecycle.transition(LifecycleState.STOPPED)
        return True

    def health_check(self) -> bool:
        if not self.process or self.process.poll() is not None or self.port is None:
            return False
        try:
            return httpx.get(f"{self._base_url()}/health", timeout=2).status_code == 200
        except httpx.HTTPError:
            return False

    def update_resources(self, **_changes: object) -> None:
        raise UnsupportedOperationError("llama.cpp resource changes require restart")

    def _signal_owned(
        self, process: subprocess.Popen[str], requested_signal: signal.Signals
    ) -> None:
        if self._owned_process is None or not self._owned_registry.validate(self._owned_process):
            raise RuntimeUnavailableError("refusing to signal an unverified process")
        if isinstance(process.pid, int):
            os.killpg(process.pid, requested_signal)
        elif requested_signal == signal.SIGTERM:
            process.terminate()
        else:
            process.kill()

    def generate_stream_measured(self, request: GenerationRequest) -> StreamingGenerationResult:
        payload = self._payload(request, True)
        started = time.perf_counter()
        pieces: list[str] = []
        chunk_times: list[float] = []
        usage: dict[str, object] = {}
        timings: dict[str, object] = {}
        try:
            with httpx.stream(
                "POST",
                f"{self._base_url()}/v1/chat/completions",
                json=payload,
                timeout=request.timeout_seconds,
            ) as response:
                if response.status_code != 200:
                    raise RuntimeCrashedError(
                        f"llama.cpp returned HTTP {response.status_code}: {response.read()[:1000]}"
                    )
                for line in response.iter_lines():
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    body = json.loads(line[6:])
                    usage = body.get("usage") or usage
                    timings = body.get("timings") or timings
                    choices = body.get("choices") or []
                    text = choices[0].get("delta", {}).get("content", "") if choices else ""
                    if text:
                        pieces.append(text)
                        chunk_times.append(time.perf_counter() - started)
        except httpx.TimeoutException as error:
            raise InferenceTimeoutError(
                f"inference timed out after {request.timeout_seconds:g}s"
            ) from error
        except httpx.HTTPError as error:
            raise RuntimeCrashedError(f"llama.cpp stream failed: {error}") from error
        elapsed = time.perf_counter() - started
        return StreamingGenerationResult(
            text="".join(pieces),
            prompt_tokens=usage.get("prompt_tokens"),
            generated_tokens=usage.get("completion_tokens"),
            elapsed_seconds=elapsed,
            first_content_seconds=chunk_times[0] if chunk_times else None,
            content_chunk_times_seconds=tuple(chunk_times),
            tokens_per_second=timings.get("predicted_per_second"),
            prompt_tokens_per_second=timings.get("prompt_per_second"),
        )

    def stop(self) -> None:
        self.unload()

    def unload(self) -> None:
        process = self.process
        if process and process.poll() is None:
            if self.lifecycle.state not in {LifecycleState.STOPPING, LifecycleState.CANCELLING}:
                self.lifecycle.transition(LifecycleState.STOPPING)
            # A registration failure retains only the exact direct Popen child.  It is
            # safe to retry bounded direct-child cleanup, but never to signal by PID.
            if self._owned_process is None and self._registration_cleanup_error:
                process.terminate()
            else:
                self._signal_owned(process, signal.SIGTERM)
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                if self._owned_process is None and self._registration_cleanup_error:
                    process.kill()
                else:
                    self._signal_owned(process, signal.SIGKILL)
                process.wait(5)
        elif process and self.lifecycle.state not in {
            LifecycleState.FAILED,
            LifecycleState.STOPPED,
            LifecycleState.UNAVAILABLE,
        }:
            self.lifecycle.transition(LifecycleState.FAILED)
        self.process = None
        if self._owned_process is not None:
            self._owned_registry.forget(self._owned_process)
            self._owned_process = None
        self.model = None
        self.port = None
        if self._stderr:
            self._stderr.close()
            self._stderr = None
        if self.lifecycle.state != LifecycleState.UNAVAILABLE:
            if self.lifecycle.state == LifecycleState.FAILED:
                self.lifecycle.transition(LifecycleState.STOPPED)
            elif self.lifecycle.state == LifecycleState.STARTING:
                self.lifecycle.transition(LifecycleState.STOPPING)
                self.lifecycle.transition(LifecycleState.STOPPED)
            elif self.lifecycle.state != LifecycleState.STOPPED:
                self.lifecycle.transition(LifecycleState.STOPPED)

    def metadata(self) -> RuntimeMetadata:
        version = None
        if self.available():
            try:
                completed = subprocess.run(
                    [str(self.executable), "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                version = (completed.stdout or completed.stderr).splitlines()[0] or None
            except (OSError, subprocess.SubprocessError):
                version = None
        return RuntimeMetadata(
            runtime_id=self.runtime_id,
            version=version,
            executable=str(self.executable),
            capabilities=("gguf", "text-generation", "streaming", "cancellation", "timeout"),
            loaded_model=self.model.model_id if self.model else None,
            build=version,
            binary_sha256=sha256_file(self.executable) if self.available() else None,
            lifecycle_state=self.lifecycle.state.value,
            effective_configuration=self._effective_configuration,
        )

    def __enter__(self) -> LlamaCppAdapter:
        return self

    def __exit__(self, *_args: object) -> None:
        self.unload()
