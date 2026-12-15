"""Aggregate-only local evaluation for synthetic pairs or reviewed speech."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import re
import stat
import sys
from time import perf_counter
import unicodedata

from . import __version__
from .asr import BackendExecutionError, EmptyTranscriptionError, create_backend
from .audio import MAX_FILE_BYTES, read_pcm16_wav
from .eval_metrics import NORMALIZATION_VERSION, Metrics, validate_text
from .model_files import load_manifest

MAX_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_SAMPLES = 1000
_SHA256 = re.compile(r"[0-9a-f]{64}")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_SPLITS = {"upstream-reproduction", "independent-candidate"}
_RUNTIME_PACKAGES = ("numpy", "safetensors", "torch", "transformers", "huggingface-hub")


class EvaluationError(ValueError):
    """Safe, content-free error for a rejected evaluation."""


@dataclass(frozen=True)
class Sample:
    reference: str
    hypothesis: str | None = None
    audio: Path | None = None
    sha256: str | None = None


@dataclass(frozen=True)
class Dataset:
    purpose: str
    split: str
    manifest_sha256: str
    samples: tuple[Sample, ...]


def _read_bounded(path: Path, limit: int) -> bytes:
    # Reject devices, symlinks, FIFOs and oversized input before reading.
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise EvaluationError("evaluation input must be a regular non-symlink file")
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise EvaluationError("evaluation input must be a regular file")
            if os.fstat(handle.fileno()).st_size > limit:
                raise EvaluationError("evaluation input exceeds its size limit")
            data = handle.read(limit + 1)
    except OSError as error:
        raise EvaluationError("evaluation input could not be read") from error
    if len(data) > limit:
        raise EvaluationError("evaluation input exceeds its size limit")
    return data


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise EvaluationError("duplicate JSON object key")
        result[key] = value
    return result


def _fields(value: object, expected: set[str]) -> dict:
    if not isinstance(value, dict) or set(value) != expected:
        raise EvaluationError("unexpected or missing manifest fields")
    return value


def _audio_path(value: object, root: Path) -> Path:
    # Portable relative paths only; no URL, traversal or symbolic links.
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise EvaluationError("audio must be a relative WAV path")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise EvaluationError("audio must be a relative path inside the manifest directory")
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise EvaluationError("audio path must not contain symbolic links")
    if path.suffix.lower() != ".wav":
        raise EvaluationError("audio must be a WAV file")
    return path


def load_dataset(path: Path, *, run: bool, confirmed: bool) -> Dataset:
    """Strict manifest: one row per utterance; no identifying metadata fields."""
    raw = _read_bounded(path, MAX_MANIFEST_BYTES)
    try:
        parsed = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except EvaluationError:
        raise
    except (ValueError, RecursionError) as error:
        raise EvaluationError("manifest must be valid UTF-8 JSON") from error
    value = _fields(parsed, {"schema_version", "purpose", "split", "samples"})
    if type(value["schema_version"]) is not int or value["schema_version"] != 1:
        raise EvaluationError("unsupported evaluation manifest schema version")
    purpose, split = value["purpose"], value["split"]
    if purpose == "synthetic":
        if run or split != "synthetic":
            raise EvaluationError("synthetic manifests are for score mode only")
    elif purpose == "licensed-non-sensitive":
        if not isinstance(split, str) or split not in _SPLITS:
            raise EvaluationError("speech split must be upstream-reproduction or independent-candidate")
        if not confirmed:
            raise EvaluationError("speech requires --confirm-reviewed-non-sensitive after data-card review")
    else:
        raise EvaluationError("unsupported evaluation purpose")
    rows = value["samples"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_SAMPLES:
        raise EvaluationError("manifest must contain 1 to 1000 samples")

    root = path.parent.resolve()
    seen_ids: set[str] = set()
    seen_hashes: set[str] = set()
    samples = []
    for index, item in enumerate(rows, 1):
        try:
            expected = {"id", "reference", "audio", "sha256"} if run else {"id", "reference", "hypothesis"}
            row = _fields(item, expected)
            sample_id = row["id"]
            if not isinstance(sample_id, str) or not _ID.fullmatch(sample_id) or sample_id in seen_ids:
                raise EvaluationError("sample IDs must be unique opaque ASCII identifiers")
            seen_ids.add(sample_id)
            reference = validate_text(row["reference"], reference=True)
            if run:
                digest = row["sha256"]
                if not isinstance(digest, str) or not _SHA256.fullmatch(digest) or digest in seen_hashes:
                    raise EvaluationError("audio SHA-256 must be valid and unique within the manifest")
                seen_hashes.add(digest)
                samples.append(Sample(reference, audio=_audio_path(row["audio"], root), sha256=digest))
            else:
                samples.append(Sample(reference, hypothesis=validate_text(row["hypothesis"])))
        except (ValueError, OSError) as error:
            raise EvaluationError(f"manifest row {index}: {error}") from error
    return Dataset(purpose, split, hashlib.sha256(raw).hexdigest(), tuple(samples))


def _upstream() -> dict:
    # Historical self-report documented in DATA_CARD.md, not a local result.
    return {
        "evidence": "publisher-self-reported-not-independently-reproduced",
        "source": "https://huggingface.co/lucio/xls-r-uyghur-cv7",
        "dataset": "Common Voice 7 Uyghur; test reused for validation and evaluation",
        "wer_percent": 25.845,
        "cer_percent": 4.795,
        "normalization": "not independently verified",
    }


def _runtime(*, include_asr: bool) -> dict:
    result = {
        "app_version": __version__,
        "python_version": platform.python_version(),
        "unicode_version": unicodedata.unidata_version,
        "os": platform.system(),
        "os_release": platform.release(),
        "architecture": platform.machine(),
        "logical_cpu_count": os.cpu_count(),
    }
    if include_asr:
        versions = {}
        for name in _RUNTIME_PACKAGES:
            try:
                versions[name] = metadata.version(name)
            except metadata.PackageNotFoundError:
                versions[name] = None
        result["asr_package_versions"] = versions
    return result


def _peak_rss_bytes() -> int | None:
    """Process lifetime peak RSS, not heap/model-only memory; Linux/macOS only."""
    if sys.platform not in {"linux", "darwin"}:
        return None
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except (ImportError, OSError):
        return None
    return int(value if sys.platform == "darwin" else value * 1024)


def _report(
    dataset: Dataset, metrics: Metrics, *, kind: str, failed: int, commit: str | None,
    performance: dict | None, model: dict | None, network_denial: str,
) -> dict:
    total = len(dataset.samples)
    return {
        "schema_version": 1,
        "evidence_kind": kind,
        "data_purpose": dataset.purpose,
        "split_label": dataset.split,
        "independence_verified": False,
        "manifest_sha256": dataset.manifest_sha256,
        "normalization_version": NORMALIZATION_VERSION,
        "operator_supplied_app_commit": commit,
        "runtime": _runtime(include_asr=model is not None),
        "network_denial": network_denial,
        "local_results": {
            "status": "partial" if failed else "complete",
            "requested_samples": total,
            "failed_samples": failed,
            "scoring_coverage_percent": 100 * metrics.scored / total,
            **metrics.report(),
        },
        "performance": performance,
        "verified_local_model": model,
        "upstream_reported_accuracy": _upstream(),
        "sensitive_use_approved": False,
    }


def score_dataset(dataset: Dataset, *, commit: str | None = None) -> dict:
    metrics = Metrics()
    for sample in dataset.samples:
        if sample.hypothesis is None:
            raise EvaluationError("score requires supplied hypotheses")
        metrics.add(sample.reference, sample.hypothesis)
    kind = "synthetic-text-regression" if dataset.purpose == "synthetic" else "supplied-text-pairs"
    return _report(
        dataset, metrics, kind=kind, failed=0, commit=commit, performance=None,
        model=None, network_denial="not-measured-by-scorer",
    )


def _check_audio(sample: Sample) -> float:
    if sample.audio is None or sample.sha256 is None:
        raise EvaluationError("run requires hashed local audio")
    data = _read_bounded(sample.audio, MAX_FILE_BYTES)
    if hashlib.sha256(data).hexdigest() != sample.sha256:
        raise EvaluationError("audio SHA-256 mismatch")
    return read_pcm16_wav(sample.audio).duration


def run_dataset(
    dataset: Dataset, *, model_dir: Path, commit: str, network_denial: str,
) -> dict:
    """Verify first; preflight all clips; time the existing CPU decoder.

    No actual transcript or original filename is written. Unexpected execution
    errors abort; expected inference failures are counted, not silently omitted.
    """
    if dataset.purpose != "licensed-non-sensitive":
        raise EvaluationError("run requires a reviewed licensed non-sensitive speech manifest")
    start = perf_counter()
    backend = create_backend("hf-wav2vec2", model_dir=model_dir)
    verification_seconds = perf_counter() - start
    durations = []
    for index, sample in enumerate(dataset.samples, 1):
        try:
            durations.append(_check_audio(sample))
        except (ValueError, RuntimeError, OSError) as error:
            raise EvaluationError(f"audio preflight failed at manifest row {index}: {error}") from error

    metrics = Metrics()
    failed = 0
    processing_seconds = 0.0
    scorable_seconds = 0.0
    scored_audio_seconds = 0.0
    for sample, duration in zip(dataset.samples, durations):
        assert sample.audio is not None
        start = perf_counter()
        try:
            transcript = backend.transcribe(sample.audio)
            hypothesis = " ".join(segment.text for segment in transcript.segments)
        except EmptyTranscriptionError:
            hypothesis = ""
        except BackendExecutionError:
            hypothesis = None
        elapsed = perf_counter() - start
        processing_seconds += elapsed
        # Check for an accidental change during the run (not a defense against
        # a malicious concurrent local writer; use a trusted stable directory).
        _check_audio(sample)
        if hypothesis is not None:
            try:
                metrics.add(sample.reference, hypothesis)
            except ValueError:
                hypothesis = None  # invalid/oversized backend output
        if hypothesis is None:
            failed += 1
        else:
            scorable_seconds += elapsed
            scored_audio_seconds += duration

    manifest = load_manifest()  # already verified by create_backend
    model = {
        "model_id": manifest.model_id,
        "revision": manifest.revision,
        "files": [asdict(file) for file in manifest.files],
        "backend": "hf-wav2vec2",
        "device": "cpu",
        "decoding": "greedy-ctc",
    }
    total_duration = sum(durations)
    performance = {
        "scope": "backend wall time including WAV read, model load per clip, inference and decode; not pure inference",
        "verification_seconds": verification_seconds,
        "audio_seconds": total_duration,
        "scored_audio_seconds": scored_audio_seconds,
        "processing_seconds_all_attempts": processing_seconds,
        "processing_seconds_scored_samples": scorable_seconds,
        "rtf_all_attempts": processing_seconds / total_duration,
        "rtf_scored_samples": scorable_seconds / scored_audio_seconds if scored_audio_seconds else None,
        "peak_process_rss_bytes": _peak_rss_bytes(),
    }
    return _report(
        dataset, metrics, kind="local-verified-model-run", failed=failed, commit=commit,
        performance=performance, model=model, network_denial=network_denial,
    )


def add_arguments(parser) -> None:
    modes = parser.add_subparsers(dest="evaluation_mode", required=True)
    for mode in ("score", "run"):
        command = modes.add_parser(mode, help=(
            "score supplied text pairs without a model" if mode == "score"
            else "evaluate the verified local ASR on reviewed speech"
        ))
        command.add_argument("manifest", type=Path, help="local JSON evaluation manifest")
        command.add_argument("--output", type=Path, required=True, help="new local aggregate JSON report")
        command.add_argument("--confirm-reviewed-non-sensitive", action="store_true",
                             help="attest completed data-card licence, consent and safety review")
        command.add_argument("--app-commit", required=mode == "run",
                             help="full 40-character Git commit of this local checkout")
        if mode == "run":
            command.add_argument("--model-dir", type=Path, required=True)
            command.add_argument("--network-denial", choices=("not-tested", "operator-reported-os-denial"),
                                 default="not-tested", help="operator declaration, not verified by the toolkit")


def execute(arguments) -> int:
    """CLI entry; always create a new report, never overwrite a local file."""
    from .storage import atomic_write_text

    if arguments.app_commit is not None and not _COMMIT.fullmatch(arguments.app_commit):
        raise EvaluationError("--app-commit must be a full lowercase 40-character Git SHA")
    if os.path.lexists(arguments.output):
        raise EvaluationError("report output already exists; choose a new path")
    should_run = arguments.evaluation_mode == "run"
    dataset = load_dataset(arguments.manifest, run=should_run, confirmed=arguments.confirm_reviewed_non_sensitive)
    if should_run:
        report = run_dataset(dataset, model_dir=arguments.model_dir, commit=arguments.app_commit,
                             network_denial=arguments.network_denial)
    else:
        report = score_dataset(dataset, commit=arguments.app_commit)
    atomic_write_text(arguments.output, json.dumps(report, indent=2, ensure_ascii=True, allow_nan=False) + "\n")
    print("Created local aggregate evaluation report; not approved for sensitive use.")
    if report["local_results"]["failed_samples"]:
        print("Evaluation incomplete: inspect failure count and scoring coverage.", file=sys.stderr)
        return 1
    return 0
