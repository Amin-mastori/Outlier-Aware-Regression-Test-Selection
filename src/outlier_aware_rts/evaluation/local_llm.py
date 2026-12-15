"""Score normalized pre-run regression-test features with a local Qwen GGUF model."""

from __future__ import annotations

import hashlib
import json
import math
import socket
import subprocess
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import OpenerDirector, ProxyHandler, Request, build_opener

import psutil
from pydantic import BaseModel, ConfigDict, Field

from outlier_aware_rts.features import METADATA_FEATURE_NAMES, MetadataFeatureMatrix


class ModelSpec(BaseModel):
    """Pinned model, runtime asset, and CPU inference settings."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    filename: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    runtime_release: str = Field(pattern=r"^b[0-9]+$")
    runtime_asset_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    threads: int = Field(ge=1)
    context_tokens: int = Field(ge=256)
    seed: int = Field(ge=0)
    score_decimals: int = Field(ge=1, le=9)


def prompts(features: MetadataFeatureMatrix) -> tuple[str, ...]:
    """Build identifier-free prompts from the same three signals used by linear risk."""
    if features.feature_names != METADATA_FEATURE_NAMES:
        raise ValueError("The LLM requires the frozen three-column feature order.")

    return tuple(
        "<|im_start|>system\n"
        "You triage regression tests before execution. Judge failure risk using only "
        "the three supplied signals. Values are scaled from 0 to 1, with higher "
        "values indicating stronger evidence. Output one digit: 1 for high priority "
        "or 0 for low priority.<|im_end|>\n"
        "<|im_start|>user\n"
        f"Historical failure frequency: {history:.6f}\n"
        f"Recency of prior failures: {recency:.6f}\n"
        f"Relevance to changed code: {change:.6f}\n"
        "Which priority fits this test?<|im_end|>\n"
        "<|im_start|>assistant\n"
        for history, recency, change in features.values
    )


def prompt_digest(rows: Sequence[str]) -> str:
    """Bind the saved scores to the exact ordered prompts."""
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def priority_score(result: dict[str, Any], decimals: int) -> float:
    """Read the isolated probability mass of the high-priority digit."""
    probabilities = result.get("completion_probabilities")
    if (
        result.get("truncated")
        or result.get("content") not in {"0", "1"}
        or not probabilities
        or len(probabilities) != 1
    ):
        raise ValueError("Expected one untruncated model token.")

    choices = {
        row["token"]: float(row["prob"])
        for row in probabilities[0]["top_probs"]
        if row["token"] in {"0", "1"}
    }
    if set(choices) != {"0", "1"} or any(
        not math.isfinite(value) or not 0 <= value <= 1 for value in choices.values()
    ):
        raise ValueError(f"Expected two finite priority probabilities, got {choices!r}.")
    mass = choices["0"] + choices["1"]
    if mass <= 0:
        raise ValueError("The model assigned zero mass to both priority digits.")
    return round(choices["1"] / mass, decimals)


class LocalModel:
    """One loopback-only llama.cpp instance and a fixed one-token protocol."""

    def __init__(
        self, process: subprocess.Popen[bytes], port: int, config: ModelSpec, version: str
    ) -> None:
        self.process = process
        self.base_url = f"http://127.0.0.1:{port}"
        self.config = config
        self.version = version
        self.startup_seconds = 0.0
        self._opener: OpenerDirector = build_opener(ProxyHandler({}))

    def _request(
        self, endpoint: str, payload: dict[str, Any] | None = None, *, timeout: float
    ) -> dict[str, Any]:
        request = Request(
            self.base_url + endpoint,
            data=None if payload is None else json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self._opener.open(request, timeout=timeout) as response:
            result = json.load(response)
        if not isinstance(result, dict):
            raise ValueError("llama.cpp returned an unexpected response.")
        return result

    def wait_ready(self) -> None:
        deadline = time.monotonic() + 90
        while self.process.poll() is None and time.monotonic() < deadline:
            try:
                if self._request("/health", timeout=1).get("status") == "ok":
                    return
            except URLError:
                pass
            time.sleep(0.10)
        raise RuntimeError("The local model did not become ready. See llama-server.log.")

    def score(self, prompt: str) -> float:
        response = self._request(
            "/completion",
            {
                "prompt": prompt,
                "n_predict": 1,
                "n_probs": 32,
                "temperature": 1.0,
                "samplers": ["temperature"],
                "grammar": 'root ::= "0" | "1"',
                "post_sampling_probs": True,
                "cache_prompt": False,
                "seed": self.config.seed,
            },
            timeout=30,
        )
        return priority_score(response, self.config.score_decimals)

    def peak_rss_bytes(self) -> int:
        for line in Path(f"/proc/{self.process.pid}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) * 1024
        return int(psutil.Process(self.process.pid).memory_info().rss)


@contextmanager
def serve_model(
    binary: Path, weights: Path, config: ModelSpec, log_path: Path
) -> Iterator[LocalModel]:
    """Run the pinned model locally and stop its process when capture ends."""
    with weights.open("rb") as stream:
        measured = hashlib.file_digest(stream, "sha256").hexdigest()
    if measured != config.sha256:
        raise ValueError("The GGUF does not match the model pinned in the experiment plan.")

    version = subprocess.run(
        [str(binary.resolve()), "--version"],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    version_output = (version.stdout + version.stderr).splitlines()
    expected_version = config.runtime_release[1:]
    marker = next((line for line in version_output if line.startswith("version:")), "")
    if f"(build {expected_version}," not in marker:
        raise ValueError(f"The experiment expects llama.cpp {config.runtime_release}.")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    with log_path.open("wb") as log:
        started = time.perf_counter()
        process = subprocess.Popen(
            [
                str(binary.resolve()),
                "--model",
                str(weights.resolve()),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--threads",
                str(config.threads),
                "--threads-batch",
                str(config.threads),
                "--ctx-size",
                str(config.context_tokens),
                "--parallel",
                "1",
                "--no-webui",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        model = LocalModel(process, port, config, marker)
        try:
            model.wait_ready()
            model.startup_seconds = time.perf_counter() - started
            yield model
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
