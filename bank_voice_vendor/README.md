# Voice for Question Bank

Synthetic voice 1 (am6, calm masculine MSA), selected from the user's four voice examples.
The ONNX models are loaded locally; questions and player names are not sent to external services.

- [Tiny Voca Arabic v2.1](https://huggingface.co/oddadmix/tiny-voca-arabic-v2.1) (Apache-2.0): upstream Arabic pronunciation frontend from revision `4f367b2`, copied unmodified. The license is in `LICENSE-VOICE`. The checkpoint is acquired at runtime, pinned by digest.
- [Ichkil 0.3.0](https://huggingface.co/ichkil/ichkil/tree/v0.3.0) (MIT): Arabic vowel-marking model by Maaouia BenHamed, loaded locally. Its checkpoint and vocabulary are acquired at runtime, both pinned by digest.
- Integration uses pre-existing local NumPy and ONNX Runtime. Million and other games use their existing voice.
