# Local evaluation quickstart

Idirak Safe is pre-alpha. This guide tests basic behavior on non-sensitive examples; it does not establish accuracy for real-world recordings or suitability for sensitive use. Do not use testimony, private calls, or identifiable recordings of at-risk people.

## 1. Try the built-in example without a model

After the [base installation](../README.md#install), run this from the repository root. These commands use a new sibling directory. Check that this location is not cloud-synced; use another local path if it is.

```text
mkdir ../idirak-safe-eval
idirak-safe doctor
idirak-safe export examples/sample_transcript.json --format txt --output ../idirak-safe-eval/example.txt
idirak-safe export examples/sample_transcript.json --format srt --output ../idirak-safe-eval/example.srt
idirak-safe export examples/sample_transcript.json --format vtt --output ../idirak-safe-eval/example.vtt
idirak-safe export examples/sample_transcript.json --format json --output ../idirak-safe-eval/example.json
```

Use a different directory for another run rather than overwriting the first. Each output should contain the two example segments in order. SRT and VTT should end the second cue at 3.250 seconds. Open the subtitles in a local player or text editor to check that the Uyghur remains legible. This tests export of existing text, not speech recognition.

## 2. Run one offline speech smoke test

Use one short, explicitly consented non-sensitive clip created for evaluation, or a public recording whose terms allow this test and whose reuse is appropriate. Keep the audio and reference transcript local. Write down what was actually said before running the model. See the [data card](DATA_CARD.md#permitted-non-sensitive-evaluation-sources) before using human speech.

1. Use the README's [explicit model setup](../README.md#explicit-model-setup) and run `verify-model`. The download is a separate, networked step. Do not add the weights to the repository.
2. For the actual test, restrict network access at the operating-system level if available. Run the [documented transcription command](../README.md#transcribe-a-non-sensitive-test-file) on a compliant WAV, using a new local output path. Record how networking was blocked, or mark network denial as **not tested**. Disconnecting Wi-Fi alone is not proof of network denial.
3. Compare the output with the reference and original audio. Record omissions, wrong script, changed numbers or names, and changed negation separately. Do not accept fluent-looking output as correct.

| Record | What to enter |
| --- | --- |
| Setup | App commit/version, model revision, Python version, device and OS |
| Sample | Non-identifying sample ID, permission or licence, audio duration |
| Run | Success/error, time, peak memory if measured, network-denial method or not tested |
| Review | Empty output, missed words, and errors in names, numbers or negation |

Publish only aggregate observations and non-sensitive synthetic examples. Do not attach the audio, a personal file path, or a real transcript to a public issue. A one-clip result is a smoke test, not a measured error rate. An accuracy benchmark needs a documented set and scoring rules; see the [planned independent evaluation](DATA_CARD.md#planned-independent-evaluation).

## 3. Run the model-free scoring regression

The toolkit has no additional dependencies. Following the base installation, run this from the repository root (use a new, non-synced sibling directory for each run):

```bash
mkdir ../idirak-safe-eval-regression
idirak-safe evaluate score examples/synthetic_evaluation.json \
  --output ../idirak-safe-eval-regression/synthetic-report.json
python -m unittest discover -s tests -v
```

The three supplied pairs are invented text, not human speech and not output of the model. The first pair differs only in punctuation, the second has a missing word boundary, and the third has an empty hypothesis. Expect three scored rows, one normalized exact match, one empty output, and one pure boundary deletion. The normalized WER should be 4 edits / 6 reference words (66.6667%); the literal score retains punctuation. This deliberately non-perfect result tests the arithmetic, not model capability.

The aggregate JSON distinguishes `local_results` and `upstream_reported_accuracy`. Synthetic results have `evidence_kind: synthetic-text-regression`; no model or runtime performance is attributed to them. The upstream publisher's WER 25.845% and CER 4.795% are historical self-reports on Common Voice 7, not Idirak Safe accuracy, a baseline for this synthetic input, or independently reproduced results.

### Scoring contract (ug-arabic-v1)

- Decode UTF-8; NFC canonical composition after compatibility-decomposing only Arabic presentation forms. Remove tatweel, the listed bidi/joining/zero-width formatting codes, routine Arabic vocalization marks U+064B–0652 and U+0670 (including their presentation-form carriers). Preserve hamza, maddah, alphabetic distinctions (including Uyghur vowels), case, digits, and other marks/symbols; no stemming, transliteration, spell correction or digit conversion. Replace Unicode punctuation with a space and collapse whitespace. See the versioned implementation in `src/idirak_safe/eval_metrics.py`.
- Additionally report **literal** scores: NFC and whitespace collapse, without the other normalization. Normalization can conceal punctuation/formatting errors. In particular, review decimal separators, numbers, names and negation against the audio; neither score measures meaning.
- WER uses whitespace-delimited words. CER uses Unicode code points after removing spaces (not grapheme clusters). The standard unit-cost Levenshtein distance is S + D + I (substitutions, deletions/omissions, insertions). Ties favor a match, then substitution, deletion, insertion. The report sums edits and reference units over utterances before dividing; it does not average utterance percentages or allow edits across utterance boundaries. Rates are percentages, may exceed 100%, and are null if the denominator is zero.
- An utterance with an empty normalized reference is rejected; non-speech/silence-only clips are outside this metric's scope. A completed decode with no output is scored as all deletions. An execution failure is **not** an empty output; it is counted separately. Normalization-only empty hypotheses have their own count.
- **Pure word-boundary errors**: for pairs with identical normalized characters after removing spaces, compare the positions of spaces. Report missing/extra boundaries and divide by their reference boundary count. The reported eligible/excluded counts matter: this is not a full word-boundary error measure for pairs with spelling errors. If there are no eligible reference boundaries the rate is null, even if extra boundaries exist.
- Limits: 1–1000 utterances per manifest, at most 2 MiB of manifest JSON and 2048 raw/normalized code points per reference or hypothesis. Duplicate IDs, invalid types, malformed files and unsafe paths are rejected. Use smaller, predeclared batches for large evaluations and sum their edit counts and denominators; do not average percentages.

## 4. Prepare a reviewed speech evaluation (local only)

**Do not download or record anything until the [data card's permitted-source rules](DATA_CARD.md#permitted-non-sensitive-evaluation-sources) have been reviewed.** You may use speech created for this evaluation under documented voluntary informed consent and a suitable licence, or appropriately licensed public speech with ethically appropriate reuse. Do not use sensitive testimony, private recordings, or speech associated with people at risk. Public availability and a licence alone do not establish safety.

For upstream reproduction, obtain the exact archived Common Voice 7 Uyghur release through an authorized source, confirm the applicable licence/terms, archive hashes, split and annotation files, and document the reused validation/test split. Later Common Voice releases are not automatically independent; check for speaker and recording overlap and near duplicates. If you cannot confirm the exact release, do not claim reproduction. An independent candidate set needs speaker-disjoint, recording-disjoint, contamination-checked evaluation material never used for model development or tuning. Keep it held out. The toolkit does not perform those checks.

Before preparing data, make a private local review record outside the git checkout (not cloud-synced):

| Review item | Record privately |
| --- | --- |
| Source and rights | Creator/steward, licence/version, allowed evaluation uses, stable source, archive and file hashes, consent wording, restrictions |
| Governance | Non-sensitive purpose, consent/reuse review, access, retention, withdrawal/deletion, compensation/community engagement where applicable |
| Split and sampling | Speaker/recording disjointness, overlap/near-duplicate checks, exclusions and their reasons, sample and speaker counts, total duration, speech variety and recording conditions |
| Protocol | Frozen references and segmentation, split definition, normalization revision, no tuning on the final set, manual reviewer protocol and uncertainty plan |
| Runtime | App checkout commit (clean tree), exact model revision and seven file hashes, Python/dependency versions, CPU/device, RAM, OS, thread settings, OS network-denial method or not tested |

Do not record identities or raw speech in a public report. Keep permissions and consent records separately and under appropriate access/retention controls. Use randomly assigned opaque IDs, not real names. References must be independently transcribed and checked against the original before looking at model output. Include non-sensitive examples of names, dates, numbers and negation only where appropriate; keep their actual text out of public artifacts.

Use the README's [model setup](../README.md#explicit-model-setup) in a **separate networked setup step**, then verify the model. Prefer a CPU environment matching the runtime you intend to reproduce. Pin the exact installation privately with `python -m pip freeze` (review local paths/URLs before sharing), and note CPU model, RAM, runtime/thread settings and OS. Keep the model and data in trusted stable directories; do not modify them during a run.

Each evaluation clip must independently meet the [current WAV constraints](../README.md#transcribe-a-non-sensitive-test-file). Use only appropriately licensed, safely prepared mono 16 kHz signed 16-bit PCM WAV, 0–30 seconds (non-empty), ≤2 MiB. Record the conversion/segmentation tool, exact versions/options and hashes of both original and prepared data in the private review record. Never silently drop difficult clips.

Create a UTF-8 JSON manifest in the private evaluation directory, next to its `audio/` directory. The following is a **schema example only**, with an invented reference and placeholder hash; it is not an actual speech sample.

```json
{
  "schema_version": 1,
  "purpose": "licensed-non-sensitive",
  "split": "independent-candidate",
  "samples": [
    {
      "id": "sample-001",
      "audio": "audio/sample-001.wav",
      "sha256": "REPLACE_WITH_ACTUAL_64_LOWERCASE_HEX_SHA256",
      "reference": "بۇ كىتاب"
    }
  ]
}
```

Use `upstream-reproduction` instead of `independent-candidate` only for the reviewed upstream split. Both are operator labels; neither verifies independence. Relative WAV paths are confined to the manifest directory; symlinked audio paths and repeated exact WAV hashes are rejected. To calculate an individual prepared WAV's hash locally (from the private directory):

```bash
python -c 'import hashlib,pathlib; print(hashlib.sha256(pathlib.Path("audio/sample-001.wav").read_bytes()).hexdigest())'
```

After manually checking all manifest entries and making the private review record, run from the repository root:

```bash
idirak-safe verify-model --model-dir models/lucio-xls-r-uyghur-cv7
idirak-safe evaluate run ../idirak-safe-eval-speech/manifest.json \
  --model-dir models/lucio-xls-r-uyghur-cv7 \
  --app-commit "$(git rev-parse HEAD)" \
  --confirm-reviewed-non-sensitive \
  --network-denial not-tested \
  --output ../idirak-safe-eval-speech/report.json
```

The confirmation is an operator attestation, not automatic consent/licence or safety verification. For a genuinely OS-denied run, apply network denial **before** running the command and use `--network-denial operator-reported-os-denial`; keep the method, platform, policy and outcome in the private review record. This field is self-reported, not measured by the toolkit. No network access is required by scoring or inference; the optional dependency stack is not independently audited. Do not pretend Wi-Fi disconnection proves denial.

`evaluate run` verifies the pinned model before opening any WAV, checks each input hash and WAV format before decoding, then times the existing CPU greedy CTC backend. It writes only an aggregate JSON report, not individual hypotheses or file paths. If model verification, the manifest or audio preflight fails, no report is produced (exit 2). Expected decode failures are counted and excluded from the edit denominator; a report with failures is explicitly partial and exits 1. Empty model output counts as a scored deletion rather than a failure. A complete run exits 0. A partial run's scores cover only scorable utterances and must not be compared with full-corpus scores as though nothing failed.

The report includes the verified model revision and seven expected hashes, app version, operator-supplied commit, runtime package versions, Python/Unicode versions, OS/architecture, logical CPU count, input manifest hash, sample coverage, duration, CER/WER and edit counts. It contains no raw reference, hypothesis, sample ID, source path or audio. The manifest hash and machine metadata can still be identifying or linkable; keep reports private unless independently reviewed and approved.

### Interpreting performance

- Verification time is measured separately (includes file hashing). Per-clip backend wall time includes audio reading, model loading, greedy CTC inference and decoding; the first clip also includes optional dependency imports. Model weights are loaded per clip, not cached between clips. Manifest validation, audio preflight/rechecks, scoring and JSON output are not included. These are not pure inference timings, warm-model throughput, or user-visible live-caption latency.
- Real-time factor (RTF) = measured backend processing seconds / audio seconds. The all-attempts RTF includes decode failures (which can distort it); scored-sample RTF is also reported. Smaller than one is faster than the clip duration in this specific timing scope, not a claim of streaming readiness. Report counts and both durations with performance.
- Peak RSS is process lifetime resident memory from OS resource accounting on Linux and macOS (bytes); on unsupported platforms it is null. It includes Python, dependencies, transient allocations and scoring, not only the model. Record device RAM and CPU details privately; compare only identical settings/scopes.

### Score already-generated text without inference

For reviewed speech whose hypotheses have been produced separately, use the same top-level purpose and split but replace each row's `audio` and `sha256` with `hypothesis` containing the original unedited ASR text. Empty decoded hypotheses are allowed; do not use an empty string to conceal a transcription failure. Document failed attempts and exclusions outside the scored manifest. Keep reference and hypothesis text local.

```bash
idirak-safe evaluate score ../idirak-safe-eval-speech/pairs.json \
  --confirm-reviewed-non-sensitive --app-commit "$(git rev-parse HEAD)" \
  --output ../idirak-safe-eval-speech/score-report.json
```

This is labeled `supplied-text-pairs`, not a verified local model run: no model identity, runtime performance, or network-denial claim is fabricated. Keep provenance and actual timing separately. Do not mix synthetic scores with speech accuracy.

### Review and report responsibly

Keep each report in its new local path; output is never overwritten. Use a filesystem supporting hard links as required by the existing safe writer. The toolkit does not anonymize audio, verify consent, identify speaker overlap, prove lack of contamination, block OS networking, estimate statistical uncertainty, or assess semantic accuracy. Use the existing local `transcribe` command in a separate reviewed manual check for errors in names, numbers, dates, negation and meaning-changing substitutions; delete or retain any local text according to your private data policy. Do not commit those outputs or the manifest. Aggregate coverage and rates are conditional on the corpus and normalization rules; report uncertainty (for instance a speaker-cluster bootstrap when appropriate) and predefined strata only if consent and sample sizes justify it. Retain exclusions and failures, and never cherry-pick examples or tune on the final split.

No human speech accuracy measurements are added by this implementation. No release, public evaluation result, or use with sensitive material is approved by running these commands.
