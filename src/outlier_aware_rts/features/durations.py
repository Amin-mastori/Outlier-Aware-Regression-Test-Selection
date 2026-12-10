"""Validated duration observations for a revision-ordered reconstruction."""

from __future__ import annotations

from fractions import Fraction
from statistics import median
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

TravisID = Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]
RevisionID = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
SHA256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
PositiveSeconds = Annotated[float, Field(gt=0.0, allow_inf_nan=False)]
DurationEstimator = Literal["median", "p90"]


class DurationJob(BaseModel):
    """Identity for one recorded CI job on one Git revision."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    job_id: TravisID
    build_id: TravisID
    revision: RevisionID


class DurationObservation(BaseModel):
    """One positive recorded duration from a selected source job."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    job_id: TravisID
    seconds: PositiveSeconds


class DurationProfile(BaseModel):
    """Positive duration histories bound to a frozen source roster and target."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1] = 1
    mode: Literal["revision_ordered_reconstruction"] = "revision_ordered_reconstruction"
    original_ci_completion_verified: Literal[False] = False
    reference_selection_sha256: SHA256
    source_manifest_sha256: SHA256
    rtptorrent_member_sha256: SHA256
    travistorrent_sha256: SHA256
    matrix_position: int = Field(ge=0)
    matrix_size: int = Field(gt=0)
    target: DurationJob
    source_jobs: tuple[DurationJob, ...] = Field(min_length=2)
    observations: dict[str, tuple[DurationObservation, ...]] = Field(min_length=1)

    @model_validator(mode="after")
    def check_source_boundary(self) -> Self:
        if self.matrix_position >= self.matrix_size:
            raise ValueError("matrix position is outside the job matrix")
        for field in ("job_id", "build_id", "revision"):
            values = [getattr(job, field) for job in self.source_jobs]
            if len(set(values)) != len(values) or getattr(self.target, field) in values:
                raise ValueError("source jobs must have distinct jobs, builds, and revisions")

        source_job_ids = {job.job_id for job in self.source_jobs}
        for test_id, samples in self.observations.items():
            job_ids = {sample.job_id for sample in samples}
            if (
                not test_id.strip()
                or not job_ids.issubset(source_job_ids)
                or len(job_ids) != len(samples)
                or self.source_jobs[0].job_id not in job_ids
            ):
                raise ValueError("each test requires one anchor sample and distinct source samples")
        return self

    @property
    def anchor_costs(self) -> dict[str, float]:
        """Return the costs used by the original, single-job comparison."""
        anchor = self.source_jobs[0].job_id
        return {
            key: next(sample.seconds for sample in samples if sample.job_id == anchor)
            for key, samples in self.observations.items()
        }

    @property
    def reference_seconds(self) -> float:
        """Keep the old suite duration as a fixed absolute budget reference."""
        return float(
            sum((Fraction(str(value)) for value in self.anchor_costs.values()), Fraction())
        )

    def estimate(self, estimator: DurationEstimator) -> dict[str, float]:
        """Estimate each cost by the median or the nearest-rank 90th percentile."""
        if estimator not in ("median", "p90"):
            raise ValueError("unknown historical duration estimator")
        result: dict[str, float] = {}
        for key, samples in self.observations.items():
            positive = sorted(sample.seconds for sample in samples)
            if estimator == "median":
                result[key] = median(positive)
            else:
                rank = (9 * len(positive) + 9) // 10
                result[key] = positive[rank - 1]
        return result
