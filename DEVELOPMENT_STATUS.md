# Seven Hills Clinical AI · Synthetic development handoff

This extends draft PR #1 without changing the baseline AWS endpoint, authentication settings, IAM, or deployment. Do not use real patient information.

| Original vision | In this candidate | Still needed |
| --- | --- | --- |
| Permanent chart | Per-account directory, dated chart/baseline/benefit history, draft resume, immutable final and addenda; finalization is atomic with the chart revision | Large-chart paging, agency account sharing, data lifecycle, live integration verification |
| Voice documentation | Local microphone recording and playback, opt-in browser on-device live transcription when browser and installed speech pack support it, editable mock transcript; opt-in file transcription to a configured provider (disabled by default) | Hardware and speech-pack workflow validation on supported browsers; live provider verification and mobile audio-format testing; structured extraction and clinical vocabulary validation |
| Nursing workflows | Admission, routine/PRN, discharge, recertification; diagnosis and comorbidity prompts, required prototype fields, editable approved notes | Clinical review of every template and exception; expand deeper condition-specific intake; compare with existing EMR workflow |
| IDG, recert, F2F, CTI | Dedicated navigation/views and workflow-specific note guidance; dated references; manual target planning/completion and versioned manually entered benefit period dates; CTI is an evidence summary only | Secure role-specific assignment; scheduling integrations; benefit period and encounter windows independently verified |
| Command center | Census, measured trajectories, recent encounters, recorded target dates, clinician/location/status/period filters and manually defined coverage targets | Assignment, EMR reconciliation, discipline-specific visit frequency/care-plan gap checking, alerts and program-specific filters |
| Prognosis indicator | Audited clinician concern review queue, dated comparison of recorded measurements, confirm/dismiss with rationale; new observations open a new review | No mortality score, prediction horizon, or clinical recommendation; independent development and validation required for any predictive system |
| Regulatory knowledge | Direct references to primary federal sources; authored targets and template requirements labeled as nonregulatory | Versioned jurisdiction/effective-date registry and independent validation; SIA/HVLDL disabled, no inferred billing decisions |
| Agency product and launch | Synthetic signed-in development app; no real data or cloud changes; browser/mock tests and reproducible packages | Agency auth/shared chart model, least-privilege authorization, enrollment, audit export, retention, recovery tests, applicable BAAs and independent privacy/security review |

## Prognosis prototype and validation gates

The queue displays a clinician-recorded concern until a newer encounter explicitly documents no new concern. “Not assessed” does not clear an earlier observation. The queue displays the latest clinical measurement and prior corresponding measurement with dates. It does not infer a medical conclusion from those measurements. A clinician must supply the reason for a concern and a separate rationale for confirmation or dismissal. The acknowledgment is tied to that exact observation. It does not alter the original note, change a plan of care, trigger visits, assign hospice eligibility, suggest billing, or estimate time of death.

Before considering prediction: define the exact intended use and outcome/time horizon; use authorized longitudinal data and adjudicated outcomes; prevent information leakage between training and evaluation; handle censoring, transfers and missingness; compare calibration and false-positive/negative performance across agencies and patient groups; test workflow impact prospectively in silent mode. Get independent clinical, privacy, security and applicable regulatory review before showing prediction results in a care workflow. No thresholds or performance claims are included.

## Verification and rollout

Run `python3 -m unittest discover -s tests -v`, `node --check app.js`, then `npm ci && npx playwright install chromium && npx playwright test`. The browser tests use actual front-end JavaScript and the local Lambda handler with fake login, DynamoDB and AI. All external browser requests are intercepted. Browser automation covers desktop and mobile viewport, not an actual iPhone, microphone, or speech pack.

Build ZIPs with `python3 build_release.py`. Both outputs are reproducible. The web ZIP contains `index.html`, `app.js` and `workspace.css` at the root; the Lambda ZIP contains all three Python modules. Check the latest checks on the exact PR commit and independently verify current AWS configuration before any authorized synthetic deployment. Existing DynamoDB IAM must allow `TransactWriteItems` against the development table; the repository architecture says it was previously configured, but no live permissions were checked. Follow the staged rollback in [the original release notes](RELEASE_v0.8.0.md). Do not persist patient records from real care.


### Optional audio provider, synthetic development only
The default sends no audio to a provider. An owner-approved future synthetic deployment can set SYNTHETIC_TRANSCRIPTION_PROVIDER=openai and use the existing secret and the documented gpt-transcribe model (or OPENAI_TRANSCRIPTION_MODEL to override). The app requires consent per clip and authentication. No audio is saved by this app; the API call is subject to provider terms and costs. Confirm API Gateway and Lambda timeouts before enabling, and never enable for real patient information on this build. See [OpenAI file transcription documentation](https://developers.openai.com/api/docs/guides/speech-to-text). The provider is mocked in tests and has not been contacted.
