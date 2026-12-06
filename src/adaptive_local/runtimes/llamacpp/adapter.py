from __future__ import annotations

import json
import os
import re
import signal
import socket
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator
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
        backend: str = "cpu",
        device_ids: tuple[str, ...] = (),
        gpu_layers: int = 0,
        cuda_verified: bool = False,
        multi_gpu_verified: bool = False,
        split_mode: str = "none",
        tensor_split: tuple[float, ...] = (),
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
        self.backend = backend
        self.device_ids = device_ids
        self.gpu_layers = gpu_layers
        self.cuda_verified = cuda_verified
        self.multi_gpu_verified = multi_gpu_verified
        self.split_mode = split_mode
        self.tensor_split = tensor_split
        self.load_timeout_seconds = load_timeout_seconds
        self.runtime_id = runtime_id
        self.process: subprocess.Popen[str] | None = None
        self.model: LocalModel | None = None
        self.port: int | None = None
        initial = LifecycleState.STOPPED if self.available() else LifecycleState.UNAVAILABLE
        self.lifecycle = Lifecycle(initial)
        self._cancel = threading.Event()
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
            RuntimeCapability(
                capability_id="gpu-layer-offload",
                status=(
                    SupportStatus.VERIFIED
                    if self.backend == "cuda" and self.cuda_verified
                    else SupportStatus.UNKNOWN
                ),
                evidence=(
                    ("CUDA build and device must be verified by a real contract run",)
                    if self.backend == "cuda"
                    else ()
                ),
                limitation="not enabled without verified CUDA runtime evidence",
            ),
            RuntimeCapability(
                capability_id="multi-gpu-placement",
                status=(
                    SupportStatus.VERIFIED
                    if self.backend == "cuda" and self.cuda_verified and self.multi_gpu_verified
                    else SupportStatus.UNKNOWN
                ),
                evidence=(
                    ("requires exact binary, device and effective-placement evidence",)
                    if self.backend == "cuda"
                    else ()
                ),
                limitation="never enabled solely from executable discovery or CUDA availability",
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
        if config.backend not in {"cpu", "cuda"}:
            unsupported.append("backend")
        if config.backend == "cuda" and not self.cuda_verified:
            unsupported.append("backend")
        if config.backend == "cpu" and config.gpu_layers:
            unsupported.append("gpu_layers")
        if config.backend == "cpu" and config.device_ids:
            unsupported.append("device_ids")
        if len(config.device_ids) > 1 and not self.multi_gpu_verified:
            unsupported.append("device_ids")
        if config.split_mode != "none" and not self.multi_gpu_verified:
            unsupported.append("split_mode")
        if config.split_mode not in {"none", "layer", "tensor"}:
            unsupported.append("split_mode")
        for name in ("flash_attention", "kv_cache_type"):
            if getattr(config, name) is not None:
                unsupported.append(name)
        effective = {
            "backend": config.backend,
            "device_ids": config.device_ids,
            "gpu_layers": config.gpu_layers,
            "split_mode": config.split_mode,
            "tensor_split": config.tensor_split,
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

    def _observed_gpu_layers(self) -> int | None:
        """Read a runtime-emitted diagnostic; requested flags are not readback evidence."""
        if self._stderr is None:
            return None
        self._stderr.flush()
        self._stderr.seek(0)
        text = self._stderr.read()
        self._stderr.seek(0, os.SEEK_END)
        match = re.search(r"offloaded\s+(\d+)\s+layers", text, flags=re.IGNORECASE)
        return int(match.group(1)) if match else None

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
        if self.backend == "cuda":
            if not self.cuda_verified:
                raise UnsupportedCapabilityError("CUDA placement is not verified for this runtime")
            if self.gpu_layers <= 0:
                raise UnsupportedCapabilityError(
                    "CUDA placement requires an explicit positive gpu_layers value"
                )
            command.extend(("--gpu-layers", str(self.gpu_layers)))
            if self.device_ids:
                command.extend(("--device", ",".join(self.device_ids)))
            if len(self.device_ids) > 1:
                if not self.multi_gpu_verified:
                    raise UnsupportedCapabilityError(
                        "multi-GPU placement is not verified for this runtime"
                    )
                if self.split_mode == "layer":
                    command.extend(("--split-mode", "layer"))
                elif self.split_mode == "tensor":
                    command.extend(("--split-mode", "tensor"))
                    command.extend(("--tensor-split", ",".join(map(str, self.tensor_split))))
                else:
                    raise UnsupportedCapabilityError("multi-GPU requires an explicit split mode")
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
                    observed_layers = self._observed_gpu_layers()
                    self._effective_configuration = {
                        "threads": self.threads,
                        "threads_batch": self.threads_batch or self.threads,
                        "context_length": self.context_length,
                        "batch_size": self.batch_size,
                        "microbatch_size": self.microbatch_size,
                        "mmap": self.mmap,
                        "numa": self.numa,
                        "backend": self.backend,
                        "device_ids": self.device_ids,
                        "gpu_layers": self.gpu_layers,
                        "split_mode": self.split_mode,
                        "tensor_split": self.tensor_split,
                        "observed_gpu_layers": observed_layers,
                        "placement_readback": (
                            "runtime_stderr" if observed_layers is not None else "unavailable"
                        ),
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
            "messages": [{"role": "user", "content": request.prompt}],
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "seed": request.seed,
            "stream": stream,
            **({"stream_options": {"include_usage": True}} if stream else {}),
        }

    def generate(self, request: GenerationRequest) -> GenerationResult:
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
        )

    def stream(self, request: GenerationRequest) -> Iterator[str]:
        payload = self._payload(request, True)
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
                    choices = body.get("choices") or []
                    text = choices[0].get("delta", {}).get("content", "") if choices else ""
                    if text:
                        yield text
        except httpx.TimeoutException as error:
            raise InferenceTimeoutError(
                f"inference timed out after {request.timeout_seconds:g}s"
            ) from error
        except httpx.HTTPError as error:
            raise RuntimeCrashedError(f"llama.cpp stream failed: {error}") from error

    def stream_events(self, request: GenerationRequest) -> Iterator[StreamEvent]:
        if self.lifecycle.state != LifecycleState.READY:
            raise RuntimeUnavailableError(f"runtime is not ready: {self.lifecycle.state}")
        self.lifecycle.transition(LifecycleState.GENERATING)
        self._cancel.clear()
        started = time.perf_counter()
        sequence = 0
        try:
            for text in self.stream(request):
                if self._cancel.is_set():
                    raise GenerationCancelledError("generation was cancelled")
                yield StreamEvent(sequence, StreamEventType.TEXT, text=text)
                sequence += 1
            self.lifecycle.transition(LifecycleState.READY)
            yield StreamEvent(
                sequence,
                StreamEventType.TERMINAL,
                finish_reason="stop",
                elapsed_seconds=time.perf_counter() - started,
            )
        except Exception as error:
            if self._cancel.is_set():
                raise GenerationCancelledError("generation was cancelled") from error
            if self.lifecycle.state == LifecycleState.GENERATING:
                self.lifecycle.transition(LifecycleState.FAILED)
            raise

    def cancel(self) -> bool:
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
