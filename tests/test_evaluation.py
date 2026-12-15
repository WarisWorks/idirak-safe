"""Synthetic text, synthetic PCM and mocked ASR; no human speech or weights."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import wave

from idirak_safe.asr import BackendExecutionError, BackendUnavailableError, EmptyTranscriptionError
from idirak_safe.cli import main
from idirak_safe.eval_metrics import Edits, Metrics, edit_counts, normalize, validate_text
from idirak_safe.evaluation import EvaluationError, load_dataset, run_dataset, score_dataset
from idirak_safe.model import Segment, Transcript
from idirak_safe.model_files import load_manifest


class MetricTests(unittest.TestCase):
    def test_unicode_typography_punctuation_and_marks(self):
        self.assertEqual(normalize("  \u200f\ufbfc\u0640\u064e،\tئ\u200dۇ!  "), "ی ئۇ")
        self.assertEqual(normalize("ا\u0654 ي\u0654"), "أ ئ")
        self.assertEqual(normalize("ئۆز\u0651"), "ئۆز")
        self.assertEqual(normalize("ب\ufe70ۇ"), "بۇ")

    def test_no_lexical_folding_or_digit_changes(self):
        for a, b in (("ئ", "ا"), ("و", "ۇ"), ("ە", "ې"), ("ي", "ی"), ("1", "١"),
                     ("بارىمەن", "بارمايمەن"), ("A", "a")):
            with self.subTest(a=a, b=b):
                self.assertNotEqual(normalize(a), normalize(b))

    def test_all_edit_operations_and_denominator(self):
        self.assertEqual(edit_counts("abc", "axc"), Edits(1, 0, 0, 3))
        self.assertEqual(edit_counts("abc", "ac"), Edits(0, 1, 0, 3))
        self.assertEqual(edit_counts("ac", "abc"), Edits(0, 0, 1, 2))
        self.assertEqual(edit_counts("abc", ""), Edits(0, 3, 0, 3))
        self.assertEqual(edit_counts("", "abc"), Edits(0, 0, 3, 0))
        self.assertIsNone(edit_counts("", "abc").report()["error_rate_percent"])
        self.assertEqual(edit_counts("a", "abc").report()["error_rate_percent"], 200)

    def test_tie_policy(self):
        self.assertEqual(edit_counts("ab", "ba"), Edits(2, 0, 0, 2))

    def test_micro_average_not_mean_of_utterance_rates(self):
        metrics = Metrics()
        metrics.add("ب", "")
        metrics.add("كىتاب", "كىتاب")
        report = metrics.report()
        self.assertAlmostEqual(report["normalized"]["cer"]["error_rate_percent"], 100 / 6)
        self.assertEqual(report["normalized"]["wer"]["error_rate_percent"], 50)
        self.assertEqual(report["empty_output_samples"], 1)
        self.assertEqual(report["exact_normalized_matches"], 1)

    def test_pure_boundaries_and_literal_scores(self):
        metrics = Metrics()
        metrics.add("بۇ كىتاب!", "بۇكىتاب")
        metrics.add("بۇكىتاب", "بۇ كىتاب")
        metrics.add("كىتاب", "كىتا")
        report = metrics.report()
        boundary = report["pure_word_boundary_errors"]
        self.assertEqual(boundary["eligible_samples"], 2)
        self.assertEqual(boundary["excluded_samples"], 1)
        self.assertEqual(boundary["insertions"], 1)
        self.assertEqual(boundary["deletions"], 1)
        self.assertEqual(boundary["error_rate_percent"], 200)
        self.assertGreater(report["literal"]["cer"]["errors"], report["normalized"]["cer"]["errors"])

    def test_empty_after_normalization_and_zero_denominator(self):
        metrics = Metrics()
        metrics.add("بۇ", "،")
        self.assertEqual(metrics.report()["normalized_empty_samples"], 1)
        self.assertEqual(metrics.report()["empty_output_samples"], 0)
        self.assertIsNone(Metrics().report()["normalized"]["wer"]["error_rate_percent"])

    def test_invalid_text(self):
        for text in ("", "،", "\u200f", "  ", "\0", "\ud800", "ب" * 2049):
            with self.subTest(text=repr(text)):
                with self.assertRaises(ValueError):
                    validate_text(text, reference=True)


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.input = self.root / "manifest.json"
        self.output = self.root / "report.json"

    def _write(self, rows, *, speech=False, split=None):
        self.input.write_text(json.dumps({
            "schema_version": 1,
            "purpose": "licensed-non-sensitive" if speech else "synthetic",
            "split": split or ("independent-candidate" if speech else "synthetic"),
            "samples": rows,
        }), encoding="utf-8")

    def _score_row(self, **changes):
        return {"id": "opaque-1", "reference": "بۇ كىتاب", "hypothesis": "بۇ كىتاب", **changes}

    def _speech_row(self, index, reference="بۇ كىتاب"):
        path = self.root / f"local-{index}.wav"
        with wave.open(str(path), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(16000)
            f.writeframes(bytes([index, 0]) * 16000)
        return {"id": f"opaque-{index}", "reference": reference, "audio": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    def _cli(self, *args):
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            return main(list(args))

    def test_score_cli_no_network_and_no_raw_data(self):
        self._write([self._score_row()])
        with patch.object(socket, "socket", side_effect=AssertionError("network used")), \
             patch.object(socket, "create_connection", side_effect=AssertionError("network used")):
            self.assertEqual(self._cli("evaluate", "score", str(self.input), "--output", str(self.output)), 0)
        raw = self.output.read_text()
        result = json.loads(raw)
        self.assertEqual(result["evidence_kind"], "synthetic-text-regression")
        self.assertEqual(result["local_results"]["normalized"]["wer"]["error_rate_percent"], 0)
        self.assertEqual(result["upstream_reported_accuracy"]["wer_percent"], 25.845)
        self.assertEqual(result["upstream_reported_accuracy"]["cer_percent"], 4.795)
        self.assertIsNone(result["performance"])
        self.assertIsNone(result["verified_local_model"])
        self.assertNotIn("opaque-1", raw)
        self.assertNotIn("manifest.json", raw)
        self.assertNotIn("بۇ كىتاب", raw)
        self.assertNotIn("بۇ كىتاب".encode("unicode_escape").decode(), raw)
        self.assertFalse(result["sensitive_use_approved"])
        self.assertEqual(self._cli("evaluate", "score", str(self.input), "--output", str(self.output)), 2)
        self.assertEqual(self.output.read_text(), raw)

    def test_bundled_synthetic_fixture_exact_totals(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "synthetic_evaluation.json"
        report = score_dataset(load_dataset(path, run=False, confirmed=False))["local_results"]
        self.assertEqual(report["scored_samples"], 3)
        self.assertEqual(report["normalized"]["cer"]["reference_units"], 33)
        self.assertEqual(report["normalized"]["cer"]["errors"], 10)
        self.assertEqual(report["normalized"]["wer"]["reference_units"], 6)
        self.assertEqual(report["normalized"]["wer"]["errors"], 4)
        self.assertEqual(report["pure_word_boundary_errors"]["deletions"], 1)

    def test_bad_manifest_rows(self):
        for rows in (
            [], [self._score_row(reference="")], [self._score_row(hypothesis=None)],
            [self._score_row(), self._score_row()], [self._score_row(extra="not allowed")],
        ):
            with self.subTest(rows=rows):
                self._write(rows)
                with self.assertRaises(EvaluationError):
                    load_dataset(self.input, run=False, confirmed=False)

    def test_reject_invalid_json_duplicate_fields_and_symlink(self):
        self.input.write_text('{"samples":[],"samples":[]}')
        with self.assertRaises(EvaluationError):
            load_dataset(self.input, run=False, confirmed=False)
        link = self.root / "link.json"
        try:
            link.symlink_to(self.input)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        with self.assertRaises(EvaluationError):
            load_dataset(link, run=False, confirmed=False)

    def test_speech_score_requires_attestation_and_does_not_claim_asr_run(self):
        self._write([self._score_row()], speech=True, split="upstream-reproduction")
        with self.assertRaises(EvaluationError):
            load_dataset(self.input, run=False, confirmed=False)
        report = score_dataset(load_dataset(self.input, run=False, confirmed=True))
        self.assertEqual(report["evidence_kind"], "supplied-text-pairs")
        self.assertFalse(report["independence_verified"])
        self.assertIsNone(report["verified_local_model"])

    def test_run_manifest_rejects_traversal_duplicates_and_wrong_purpose(self):
        row = self._speech_row(1)
        for rows in ([dict(row, audio="../else.wav")], [dict(row, audio="/else.wav")],
                     [row, dict(row, id="opaque-02")], [dict(row, sha256="wrong")]):
            self._write(rows, speech=True)
            with self.assertRaises(EvaluationError):
                load_dataset(self.input, run=True, confirmed=True)
        self._write([self._score_row()])
        with self.assertRaises(EvaluationError):
            load_dataset(self.input, run=True, confirmed=True)

    def test_run_reports_measured_scope_empty_failure_and_hashes(self):
        rows = [self._speech_row(i) for i in (1, 2, 3)]
        self._write(rows, speech=True)
        backend = MagicMock()
        backend.transcribe.side_effect = [
            Transcript(language="ug", segments=(Segment(0, 1, "بۇ كىتاب"),)),
            EmptyTranscriptionError("no text"),
            BackendExecutionError("message with a hypothetical private path"),
        ]
        dataset = load_dataset(self.input, run=True, confirmed=True)
        with patch("idirak_safe.evaluation.create_backend", return_value=backend), \
             patch("idirak_safe.evaluation.perf_counter", side_effect=[0, 2, 3, 4, 5, 7, 8, 11]), \
             patch("idirak_safe.evaluation._peak_rss_bytes", return_value=1024):
            result = run_dataset(dataset, model_dir=self.root, commit="a" * 40, network_denial="not-tested")
        local = result["local_results"]
        self.assertEqual(local["status"], "partial")
        self.assertEqual(local["requested_samples"], 3)
        self.assertEqual(local["failed_samples"], 1)
        self.assertEqual(local["scored_samples"], 2)
        self.assertAlmostEqual(local["scoring_coverage_percent"], 200 / 3)
        self.assertEqual(local["empty_output_samples"], 1)
        self.assertEqual(local["normalized"]["wer"]["error_rate_percent"], 50)
        perf = result["performance"]
        self.assertEqual(perf["verification_seconds"], 2)
        self.assertEqual(perf["audio_seconds"], 3)
        self.assertEqual(perf["processing_seconds_all_attempts"], 6)
        self.assertEqual(perf["rtf_all_attempts"], 2)
        self.assertEqual(perf["rtf_scored_samples"], 1.5)
        self.assertEqual(perf["peak_process_rss_bytes"], 1024)
        self.assertEqual(result["verified_local_model"]["revision"], load_manifest().revision)
        self.assertEqual(len(result["verified_local_model"]["files"]), 7)
        self.assertNotIn("hypothetical private path", json.dumps(result))
        self.assertEqual(backend.transcribe.call_count, 3)

    def test_preflight_error_aborts_without_decoding(self):
        row = self._speech_row(1)
        self._write([dict(row, sha256="f" * 64)], speech=True)
        dataset = load_dataset(self.input, run=True, confirmed=True)
        backend = MagicMock()
        with patch("idirak_safe.evaluation.create_backend", return_value=backend):
            with self.assertRaisesRegex(EvaluationError, "SHA-256 mismatch"):
                run_dataset(dataset, model_dir=self.root, commit="a" * 40, network_denial="not-tested")
        backend.transcribe.assert_not_called()

    def test_model_verification_before_opening_audio(self):
        self._write([self._speech_row(1)], speech=True)
        dataset = load_dataset(self.input, run=True, confirmed=True)
        with patch("idirak_safe.evaluation.create_backend", side_effect=BackendUnavailableError("unavailable")), \
             patch("idirak_safe.evaluation._check_audio") as read_audio:
            with self.assertRaises(BackendUnavailableError):
                run_dataset(dataset, model_dir=self.root, commit="a" * 40, network_denial="not-tested")
        read_audio.assert_not_called()

    def test_partial_cli_is_nonzero_but_saves_report(self):
        self._write([self._speech_row(1)], speech=True)
        backend = MagicMock()
        backend.transcribe.side_effect = BackendExecutionError("failure")
        with patch("idirak_safe.evaluation.create_backend", return_value=backend):
            code = self._cli("evaluate", "run", str(self.input), "--model-dir", str(self.root),
                             "--output", str(self.output), "--app-commit", "a" * 40,
                             "--confirm-reviewed-non-sensitive")
        self.assertEqual(code, 1)
        result = json.loads(self.output.read_text())
        self.assertIsNone(result["local_results"]["normalized"]["wer"]["error_rate_percent"])
        self.assertIsNone(result["performance"]["rtf_scored_samples"])
        self.assertEqual(result["local_results"]["scoring_coverage_percent"], 0)


if __name__ == "__main__":
    unittest.main()
