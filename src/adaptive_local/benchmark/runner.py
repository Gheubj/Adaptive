from __future__ import annotations

import hashlib
import platform
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import psutil

from adaptive_local.benchmark.quality import evaluate
from adaptive_local.benchmark.reporting import build_report
from adaptive_local.benchmark.sampling import ResourceSampler
from adaptive_local.benchmark.schemas import (
    BenchmarkConfiguration,
    BenchmarkRun,
    ExperimentManifest,
    InferenceMetrics,
    ModelProvenance,
    RuntimeProvenance,
    WorkloadManifest,
)
from adaptive_local.benchmark.sentinel import run_cpu_sentinel
from adaptive_local.benchmark.statistics import randomized_blocks
from adaptive_local.benchmark.storage import ExperimentStore
from adaptive_local.benchmark.workloads import suite_checksum
from adaptive_local.models import LocalModel
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class BenchmarkRunner:
    """Run frozen local workloads with crash-resilient, append-only recording."""

    def __init__(
        self,
        runtime_path: Path,
        model: LocalModel,
        output_directory: Path,
        configurations: tuple[BenchmarkConfiguration, ...],
        *,
        seed: int = 3407,
        sample_interval_seconds: float | None = 0.1,
        load_timeout_seconds: float = 60,
        desktop_sentinel: bool = False,
        single_resident_model: bool = False,
    ):
        self.runtime_path = runtime_path
        self.model = model
        self.output_directory = output_directory
        self.configurations = configurations
        self.seed = seed
        self.sample_interval_seconds = sample_interval_seconds
        self.load_timeout_seconds = load_timeout_seconds
        self.desktop_sentinel = desktop_sentinel
        self.single_resident_model = single_resident_model

    def _adapter(self, config: BenchmarkConfiguration) -> LlamaCppAdapter:
        return LlamaCppAdapter(
            self.runtime_path,
            threads=config.threads,
            threads_batch=config.threads_batch,
            affinity_cpu_ids=config.affinity_cpu_ids,
            context_length=config.context_length,
            batch_size=config.batch_size,
            microbatch_size=config.microbatch_size,
            mmap=config.mmap,
            numa=config.numa,
            load_timeout_seconds=self.load_timeout_seconds,
        )

    def _manifest(
        self, experiment_id: str, suite_id: str, workloads: tuple[WorkloadManifest, ...]
    ) -> ExperimentManifest:
        probe = self._adapter(self.configurations[0])
        metadata = probe.metadata()
        return ExperimentManifest(
            experiment_id=experiment_id,
            created_at=datetime.now(UTC),
            suite_id=suite_id,
            suite_checksum=suite_checksum(workloads),
            model=ModelProvenance(
                model_id=self.model.model_id,
                path=str(self.model.path.resolve()),
                file_sha256=_sha256(self.model.path),
                size_bytes=self.model.path.stat().st_size,
                family=self.model.family,
                quantization=self.model.quantization,
                context_length=self.model.context_length,
            ),
            runtime=RuntimeProvenance(
                runtime=metadata.runtime_id,
                version=metadata.version,
                compute_backend="cpu",
                parameters={"transport": "loopback HTTP", "streaming": True},
                evidence={"executable": str(self.runtime_path.resolve())},
            ),
            configurations=self.configurations,
            randomization_seed=self.seed,
            primary_metrics=(
                "ttft_seconds",
                "decode_tokens_per_second_runtime",
                "request_latency_seconds",
            ),
            invalid_run_reasons=("timeout", "runtime_error", "empty_response", "resource_limit"),
            protocol_notes=(
                "TTFT is observed at the client on the first non-empty streamed content chunk.",
                "Chunk intervals are not exact token ITL when a chunk contains multiple tokens.",
                "Memory peaks are periodic observed peaks rather than exact maxima.",
            ),
        )

    def _one(
        self,
        store: ExperimentStore,
        experiment_id: str,
        adapter: LlamaCppAdapter,
        config: BenchmarkConfiguration,
        workload: WorkloadManifest,
        repetition: int,
        run_kind: str,
        load_seconds: float | None = None,
    ) -> BenchmarkRun:
        run_id = str(uuid.uuid4())
        request = GenerationRequest(
            prompt=workload.prompt,
            max_tokens=workload.sampling.max_output_tokens,
            temperature=workload.sampling.temperature,
            seed=workload.sampling.seed,
            timeout_seconds=workload.resource_budget.timeout_seconds,
        )
        sampler = None
        if self.sample_interval_seconds is not None:
            sampler = ResourceSampler(
                run_id,
                adapter.process.pid if adapter.process else None,
                self.sample_interval_seconds,
            )
            sampler.start()
        error = None
        response = ""
        result = None
        sentinel_future = None
        sentinel_pool = None
        if self.desktop_sentinel and run_kind != "warmup":
            sentinel_pool = ThreadPoolExecutor(max_workers=1)
            sentinel_future = sentinel_pool.submit(run_cpu_sentinel, 1.0)
        try:
            result = adapter.generate_stream_measured(request)
        except Exception as caught:  # every failed real run must remain in the dataset
            error = f"{type(caught).__name__}: {caught}"
        samples = sampler.stop() if sampler else ()
        desktop = sentinel_future.result() if sentinel_future else None
        if sentinel_pool:
            sentinel_pool.shutdown()
        for sample in samples:
            store.append("resource_samples.jsonl", sample)
        intervals = ()
        if result:
            response = result.text
            intervals = tuple(
                current - previous
                for previous, current in zip(
                    result.content_chunk_times_seconds,
                    result.content_chunk_times_seconds[1:],
                    strict=False,
                )
            )
        generated = result.generated_tokens if result else None
        ttft = result.first_content_seconds if result else None
        client_rate = None
        tpot = None
        if (
            result
            and generated
            and generated > 1
            and ttft is not None
            and result.elapsed_seconds > ttft
        ):
            tpot = (result.elapsed_seconds - ttft) / (generated - 1)
            client_rate = 1 / tpot
        rss = [
            sample.process_tree_rss_bytes
            for sample in samples
            if sample.process_tree_rss_bytes is not None
        ]
        available = [sample.system_available_ram_bytes for sample in samples]
        metrics = InferenceMetrics(
            model_loading_seconds=load_seconds,
            request_latency_seconds=result.elapsed_seconds if result else None,
            ttft_seconds=ttft,
            tpot_seconds=tpot,
            chunk_intervals_seconds=intervals,
            exact_token_itl_available=False,
            end_to_end_seconds=result.elapsed_seconds if result else None,
            prompt_tokens=result.prompt_tokens if result else None,
            generated_tokens=generated,
            prefill_tokens_per_second_runtime=result.prompt_tokens_per_second if result else None,
            decode_tokens_per_second_client=client_rate,
            decode_tokens_per_second_runtime=result.tokens_per_second if result else None,
            requests_per_second=1 / result.elapsed_seconds
            if result and result.elapsed_seconds
            else None,
            observed_peak_process_rss_bytes=max(rss) if rss else None,
            minimum_available_ram_bytes=min(available) if available else None,
        )
        status = "failed" if error else "invalid" if not response.strip() else "success"
        run = BenchmarkRun(
            run_id=run_id,
            experiment_id=experiment_id,
            configuration_id=config.configuration_id,
            workload_id=workload.workload_id,
            repetition=repetition,
            run_kind=run_kind,
            started_at=datetime.now(UTC),
            status=status,
            invalid_reason="empty_response"
            if status == "invalid"
            else "runtime_error"
            if error
            else None,
            response_text=response,
            metrics=metrics,
            desktop=desktop,
            sampling_interval_seconds=self.sample_interval_seconds,
            error=error,
        )
        store.append("runs.jsonl", run)
        store.append("quality_results.jsonl", evaluate(run_id, workload, response))
        return run

    def run(
        self,
        suite_id: str,
        workloads: tuple[WorkloadManifest, ...],
        *,
        repetitions: int = 10,
        warmups: int = 2,
        cold_runs: int = 5,
    ) -> Path:
        if not self.model.path.is_file():
            raise FileNotFoundError(f"model file not found: {self.model.path}")
        experiment_id = (
            f"{suite_id}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
        )
        directory = self.output_directory / experiment_id
        store = ExperimentStore(directory)
        manifest = self._manifest(experiment_id, suite_id, workloads)
        store.write_manifest("experiment.json", manifest)
        store.write_manifest("workloads.json", workloads)
        store.write_manifest("configurations.json", self.configurations)
        store.write_manifest(
            "environment.json",
            {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "logical_cpus": psutil.cpu_count(),
                "physical_cpus": psutil.cpu_count(logical=False),
                "total_ram_bytes": psutil.virtual_memory().total,
            },
        )
        if self.single_resident_model:
            self._run_single_resident(
                store, experiment_id, workloads, repetitions=repetitions, warmups=warmups
            )
            build_report(directory)
            return directory
        adapters: dict[str, LlamaCppAdapter] = {}
        loads: dict[str, float] = {}
        try:
            for config in self.configurations:
                adapter = self._adapter(config)
                started = time.perf_counter()
                adapter.load(self.model)
                loads[config.configuration_id] = time.perf_counter() - started
                adapters[config.configuration_id] = adapter
                for repetition in range(warmups):
                    self._one(
                        store,
                        experiment_id,
                        adapter,
                        config,
                        workloads[0],
                        repetition,
                        "warmup",
                        loads[config.configuration_id],
                    )
            order = randomized_blocks(
                tuple(config.configuration_id for config in self.configurations),
                repetitions,
                self.seed,
            )
            by_id = {config.configuration_id: config for config in self.configurations}
            for workload in workloads:
                for repetition, block in enumerate(order):
                    for config_id in block:
                        config = by_id[config_id]
                        self._one(
                            store,
                            experiment_id,
                            adapters[config_id],
                            config,
                            workload,
                            repetition,
                            "warm",
                            loads[config_id],
                        )
        finally:
            for adapter in adapters.values():
                adapter.unload()
        if cold_runs:
            for config in self.configurations:
                for repetition in range(cold_runs):
                    adapter = self._adapter(config)
                    try:
                        started = time.perf_counter()
                        adapter.load(self.model)
                        load_seconds = time.perf_counter() - started
                        self._one(
                            store,
                            experiment_id,
                            adapter,
                            config,
                            workloads[0],
                            repetition,
                            "process_cold",
                            load_seconds,
                        )
                    finally:
                        adapter.unload()
        build_report(directory)
        return directory

    def _run_single_resident(
        self,
        store: ExperimentStore,
        experiment_id: str,
        workloads: tuple[WorkloadManifest, ...],
        *,
        repetitions: int,
        warmups: int,
    ) -> None:
        """Alternate configurations while keeping at most one loaded model resident."""
        for config in self.configurations:
            adapter = self._adapter(config)
            try:
                started = time.perf_counter()
                adapter.load(self.model)
                load_seconds = time.perf_counter() - started
                for repetition in range(warmups):
                    self._one(
                        store,
                        experiment_id,
                        adapter,
                        config,
                        workloads[0],
                        repetition,
                        "warmup",
                        load_seconds,
                    )
            finally:
                adapter.unload()
        order = randomized_blocks(
            tuple(config.configuration_id for config in self.configurations),
            repetitions,
            self.seed,
        )
        by_id = {config.configuration_id: config for config in self.configurations}
        for workload in workloads:
            for repetition, block in enumerate(order):
                for config_id in block:
                    config = by_id[config_id]
                    adapter = self._adapter(config)
                    try:
                        started = time.perf_counter()
                        adapter.load(self.model)
                        load_seconds = time.perf_counter() - started
                        self._one(
                            store,
                            experiment_id,
                            adapter,
                            config,
                            workload,
                            repetition,
                            "warm",
                            load_seconds,
                        )
                    finally:
                        adapter.unload()
