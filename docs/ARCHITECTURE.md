# CivicPulse agent architecture and technical contract

V10 retains V9 agent and policy logic. The frontend now runs as a separate service.

## Architecture

```mermaid
flowchart TD
 A[Citizen text, photo, GPS] --> K[Keyword and context evidence MCP skill]
 K --> Q[Image pixel-quality gate and optional local vision]
 Q --> I[LLM 1: context, domain, scope, literal facts]
 I --> S[Select registered domain agent]
 S --> L[Location and authority tools]
 L --> D[Duplicate search and evidence comparison]
 D --> H[Previous incident and accountability context]
 H --> R[Deterministic risk and urgency engine]
 R --> P[Propose new complaint or merge]
 P --> G[Deterministic preflight]
 G --> B[LLM 2: blind original-evidence reading]
 B --> E[LLM 2: compare sealed reading with proposed plan]
 E -->|RETRY| T[Dependency planner: rerun only affected skills]
 T --> S
 E -->|CLARIFY or REVIEW| X[No complaint write; ask user or officer]
 X -->|Possible hazard| V[(Persistent demo urgent verification queue)]
 E -->|PASS| C[Transaction replays evidence, context, matching, risk and routing]
 C --> DB[(Complaint, reports, history, notifications)]
 S --> M[(Shared revisioned case context)]
 L --> M
 D --> M
 H --> M
 R --> M
 E --> M
 DB --> O[Authorized officer workflow and deadline monitoring]
```

The offline mode substitutes trained small classifiers + local policy for LLM intake and the deterministic gate for audit. Cloud mode uses three calls across two model roles along a normal supported path: LLM1 intent, LLM2 blind extraction (only original text/photo and confirmations), LLM2 comparison (sealed independent reading + proposal). The blind reading is persisted and immutable, bound to the input fingerprint. It cannot be overwritten by the comparator. A dependency planner invalidates only affected stages and their dependents, retaining unaffected state; maximum two correction retries. Risk retry does not rerun intake, location, authority or candidate search. A location change invalidates jurisdiction and downstream evidence/risk. No candidates skips image/semantic comparison and no previous incident skips accountability lookup; reported chronicity still runs. Tool capabilities are discovered through actual MCP list_tools before use and category skill allowlists limit calls. Read-only transport failures retry once; mutations are never blindly retried. A lost mutation response returns submission_unknown with same-request-ID recovery guidance. Early uncertainty/invalid image can stop before final evaluation. An LLM has no write authority.

Each domain skill fetches the same current context revision and derives its inputs from previous stages. Context state includes immutable original text/hash/location input, image quality, local vision advisory, structured keyword evidence, semantic intake, authority, candidate records and similarity evidence, selected prior incident, accountability, risk, proposed action, deterministic preflight, sealed blind reading, final comparison, retries and outcome. Changes are versioned in SQLite via actual MCP calls with optimistic concurrency. Citizen timeline access is scoped to owner; internal MCP tools assume a trusted local process. Longitudinal duplicate reports retain evidence snapshots (context IDs, facts, priority, source claims, timestamps). The final LLM sees only structured prior-incident summaries, not historical raw citizen descriptions, exact coordinates, reporter identity lists or private officer notes.

## Context and severity

Before intake, the actual analyze_keywords MCP tool extracts domain candidates and phrase spans, affirmative impact and hazard cues, duration, quantity, and uncertainty. Its versioned evidence is shared among agents and both intake and comparison stages (not the blind stage). The initial LLM extracts domain, public/private scope and affirmative literal text/visible photo facts. The hybrid local parser and policy reject explicit domain conflicts. Controlled magnitude phrases include "a lot of garbage", "lots of rubbish", "huge pothole" and contextual "there is a lot of this" only once another evidence channel resolves the domain. Unrelated "a lot of people" is not physical extent.

Separate signals are preserved:
- Reported physical extent/obstruction/overflow/outage.
- Reported problem duration (e.g., "having trouble for three years").
- Reported complaint duration (e.g., "complaining for six months").
- Reported repeated complaints and verified distinct reporter count.
- Verified demo jurisdiction/exposure, actual recorded SLA and officer history.
- Worsening from new reported or observed evidence.

Numeric durations are arithmetic estimates (30 days/month, 365/year) of citizen claims, not actual timestamps; vague language like "many months" has a conservative configured threshold proxy, marked approximate. Historical completion, negation and unrelated time phrases do not prove current delay. Reported chronic duration >=30 estimated days or repeated complaint language adds one urgency step, capped at P1 absent immediate danger. Chronic reports are marked for supervisor review once; legal negligence is never inferred. Real recorded overdue status is checked separately. Duplicate reports preserve original incident identity, prior priority and evidence history, and can increase priority without inflating unique reporter count.

Illustrative examples (DEMO-STREET unless indicated):
| Input | Result |
|---|---|
| A pothole on the public road | road, P3 |
| Same pothole at DEMO-HIGHWAY | road, P1 |
| Pothole on the public road for two years | road, P2, reported chronicity |
| Garbage on the public street; complaining for many months | garbage, P1, reported complaint history |
| A lot of garbage; trouble for three years, complaining for six months | garbage, P1, extent + problem/complaint duration |
| Streetlight failure with no exposed wires | electrical, P3 |
| Exposed sparking electrical wire | electrical, P0 |
| Road was built ten years ago, now a pothole | no chronicity inferred from construction date |

## Image recognition and evidence

Actual pixel checks reject low-resolution, near-uniform/blank, very dark/overexposed or very low-detail photos. SHA256, perceptual dHash, EXIF, and image quality are local tool outputs. No geographic location is guessed from image pixels.

An optional authorized multimodal Groq (or legacy Gemini) model extracts controlled defect categories and visible impacts: road defect, waste heap, leak, blocked drain, electrical defect, obstruction, etc. The final evaluator receives the same photo with only original evidence in its blind call after planning, then sees the proposal in a distinct comparison call. Physical severity/priority is calculated deterministically, never taken from a model-generated priority. Unsupported visual claims require a user confirmation or supporting independent local vision advisory; explicit textual evidence can independently support a fact. A single image cannot establish duration, deterioration, ownership, exact GPS, measured depth, exact quantities, or confirmed authority negligence.

For local vision verification, we included an optional CLIP-compatible adapter. It accepts an existing local model directory, uses candidate defect/visible-impact labels and conservative relative-score/margin gates. It is not trained on the supplied civic dataset, scores are not calibrated, and its outputs are advisory, not proof. It never downloads weights:
```powershell
.venv\Scripts\python.exe -m pip install -r requirements-vision.txt
```
Set CIVICPULSE_VISION_MODEL_PATH in .env to a local CLIP model directory (download model weights yourself from an authorized source). No local CLIP model or dependencies were available here, and actual local visual classification has not been run. Tests simulate one local vision response to verify integration. Until a local model is configured, image-only registration requires citizen confirmation of defect type and any image-derived severity indicators plus public/private scope; this confirmation is not independent physical verification. A confirmed or reported immediate hazard gives direct safety guidance but the demo does not dispatch.

## Enable Groq LLM APIs

Copy .env.example to .env locally and set:

```dotenv
CIVICPULSE_LLM_MODE=groq
GROQ_INTENT_API_KEY=
GROQ_EVALUATOR_API_KEY=
GROQ_MODEL=qwen/qwen3.8-27b
PAYMENT_MODE=simulation
```

The two roles may use the same vision-capable model under separate Groq keys. Optional GROQ_INTENT_MODEL/GROQ_EVALUATOR_MODEL override the shared model; GROQ_API_KEY can serve as a shared key fallback. No Gemini credentials are needed in Groq mode; Gemini mode remains for compatibility. Verify model availability in your own Groq account. The JSON object response is strictly validated against the local schema. System prompts (intent, blind evaluation, comparator, service audit) are automatically wired. Photos are sent only with explicit cloud consent and EXIF metadata is stripped before transport. Both keys are server-side and stripped from the MCP subprocess environment; never expose them in browser code or commit .env. Actual live API performance is unverified; the mocked Groq tests exercise real MCP and SQLite. Offline mode remains the default.

## API examples

Header x-demo-token: citizen-a. POST /citizen/report:
```json
{
 "text":"There is a lot of garbage on the public road. We have been having trouble for three years and complaining for six months.",
 "location_id":"DEMO-STREET",
 "asset_marker":"market-heap-A",
 "request_id":"garbage-demo-1"
}
```
Domain=garbage, P1 demo priority, public fee zero. The response returns context_id and context_revision; GET /citizen/context/{context_id} with the owner token returns the ordered stage timeline. Report with citizen-b, same marker/text/location and a distinct request_id to merge; each citizen counts once. Do not use the same request ID for different content. Use base64 raw image bytes in image_b64 and scope_confirmation: "public" with confirmed visual type if image-only.

For a Gemini-enabled photo-only report:
```json
{
 "text":"",
 "location_id":"DEMO-HOSPITAL",
 "image_b64":"<your base64 JPEG or PNG>",
 "scope_confirmation":"public",
 "allow_cloud":true,
 "visual_confirmation":"waste_heap",
 "confirmed_image_facts":["blocked_access"],
 "request_id":"photo-demo-1"
}
```
Only include confirmations that are genuinely accurate; if not included and independent evidence is insufficient the system asks for them. Blank photos never pass the image gate. Photo-only without cloud requires text description in offline mode.

Locations (synthetic only): DEMO-STREET (10,70), DEMO-HIGHWAY (10.01,70.01), DEMO-HOSPITAL (10.02,70.02), DEMO-SCHOOL (10.03,70.03), DEMO-HALL (10.04,70.04). Alternatively use lat/lon and accuracy_m. Registry geo resolution is demo only.

Private service:
```json
{
 "text":"Please book a dedicated waste pickup for our wedding hall.",
 "location_id":"DEMO-HALL",
 "quantity_kg":150,
 "distance_km":8,
 "request_id":"wedding-demo-1"
}
```
POST /citizen/report returns demo quote INR 1800. POST /citizen/pay body {"service_id":"wedding-demo-1","approved":true,"outcome":"success","transaction_id":"demo-pay-1"}. Public P0 emergencies take precedence over paid pickups. No real money is charged.

### Urgent verification (demo)

If explicit hazard evidence is uncertain, an LLM reports a potentially dangerous image without sufficient corroboration, or location/image checks cannot validate a reported hazard, create a persistent verification case through MCP instead of committing a complaint. Potential priority P0 and confidence unverified are distinct fields, not a verified emergency. Records include evidence reference, known demo location/routing, reason, and pending status. Unknown jurisdiction routes to civic_review. Example text: "There might be a live wire on the public road." Citizen GET /citizen/verification/{verification_id}; officer GET /officer/verification/queue; POST /officer/verification/review with verification_id, decision (confirmed_needs_formal_report, not_confirmed, needs_more_evidence), and a review note. Authorized reviewers record their judgment but do not automatically create a complaint or dispatch emergency services. The same request ID is idempotent; a subsequent confirmed report needs a new request ID. Ordinary ambiguity remains clarification/review.

Officer roles: officer-sanitation, officer-roads, officer-water, officer-electrical, officer-environment, officer-review. Citizen: citizen-a, citizen-b, citizen-c. Routes:
- GET /officer/queue, GET /officer/recommend/{incident_id}, POST /officer/action
- POST /officer/service/action, GET /citizen/status/{incident_id}, GET /citizen/service/{service_id}
- POST /citizen/dispute
Authorized humans assign/start/complete tasks with different completion evidence and manual confirmation. Different image pixels alone do not verify repair. Dispute can reopen. API background worker monitors deadlines and capacity.

## Tests and datasets

Original dataset pack (1,150 synthetic examples plus small secondary reference samples and mappings) and v1 trained local classifier artifacts retained unchanged. No real image labels or newly trained semantic vision weights. The standalone text model remains weak; improved behavior comes from contextual rules, controlled vision, versioned context and final verification—not a claim of newly calibrated model accuracy.

```powershell
.venv\Scripts\python.exe tests/test_end_to_end.py
.venv\Scripts\python.exe tests/test_llm_and_safety.py
.venv\Scripts\python.exe tests/test_context_keywords.py
.venv\Scripts\python.exe tests/test_dashboard_workflows.py
.venv\Scripts\python.exe scripts/benchmark_challenge.py
.venv\Scripts\python.exe scripts/evaluate_policy.py
```
Historical V9 regression run: 40 end-to-end checks + 46 mocked Groq LLM/shared-context checks + 15 context-keyword cases + 38 new dashboard workflow checks = 139/139 passing. The challenge regression set retained 40/40 correct intent/domain and 32/32 applicable priorities; separate original held-out synthetic accuracy remained 83.33% for both intent and domain and 93.33% for scope intent. Results under outputs. The challenge corpus was authored during development and is not a held-out accuracy benchmark. The mocked Groq API tests call the real MCP tools/database but use predetermined intake/evaluation responses and one mocked local vision classification; they do not measure real Gemini or CLIP accuracy. No live provider credentials were used. Test data and photos are synthetic.

## Production limitations

Ordinary human review responses remain explicit no-complaint outcomes. The urgent-verification queue is a working local persistence and manual review workflow, not a real emergency or government adjudication system. Real government GIS, secure authentication, notifications, payments, SLA law/policy, actual authorized resource data, production privacy/retention, and independent field-validation remain integration work. Image verification reduces but cannot eliminate correlated hallucinations, false pictures and false citizen claims. User-confirmed image labels are not verified ground truth. Only one optional local visual advisory is implemented; no actual locally trained vision classification occurred here. This is an executable hackathon prototype, not guaranteed perfect real-world operation.

## GPS-first verification tests

Run `python tests/test_photo_location.py` for actual synthetic JPEG EXIF inspection, GPS source precedence, missing/invalid metadata, jurisdiction-pending routing, real-coordinate duplicate matching, personal quotes, and authenticated read-only previews. Physical camera/GPS and live municipal authority routing are not tested. The supplied coordinates in tests are fixtures, not actual complaints. Browser location permissions and EXIF availability vary by device. If GPS is disabled or the browser strips metadata, the manual fallback remains available.

### V8 testing
Run `python tests/test_tracking_authorities.py` for the actual SQLite/MCP/API workflow, independent department access, routed-case duplicate continuity, GPS updates/stop/stale expiry, privacy, local map feed and service tracking. The independent frontend repo contains rendering-helper and real browser tests. Existing photo-location, dashboard, offline-policy and mocked-Groq tests remain included.
