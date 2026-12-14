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
