# CivicPulse AI | Dataset Pack v1
## Scope and honest provenance
This package prepares data for CivicPulse's hierarchical skill-based multi-agent architecture. It is not the application, a trained model, or a government integration. No API key is included or needed to inspect the files. Payment test cases simulate transactions, not actual charges.

The pack contains **1,150 original labelled synthetic fixtures**, generated from 230 underlying scenario families, plus separate source-backed reference data: 20 Swachhata sanitation category mappings, 12 road/waste class mappings, and 3 normalized NYC 311 records cited from a published secondary API-probe sample. The three sample records were not independently authenticated against NYC's API. No external photographs or full public datasets are included. Attempts to fetch Figshare, raw GitHub, Hugging Face and NYC API records returned HTTP 403; web sources exposed taxonomy, documentation and the small published record sample. Do not call this a 1,150-record real-world dataset.

## Data files
Each primary task has a JSONL file in datasets/. The three all_*.jsonl files are alternative consolidated views of the SAME rows, not extra examples.
| Task | Rows | Primary purpose |
|---|---:|---|
| intent | 300 | LLM intent, domain, agent selection, emergency and ambiguity |
| scope | 150 | Distinguish free public reporting from authorized private/event services |
| duplicates | 200 | Proposed merge/new/recurrence/review, unique count, changed severity |
| criticality | 150 | Domain and geospatial risk, roadway context, risk escalation |
| accountability | 100 | Historical delay, response obligations, deterioration and fair review |
| evaluation | 100 | PASS/RETRY/CLARIFY/HUMAN_REVIEW, failed skill identification |
| service_payment | 100 | Tariff math, simulated one-time payment, scheduling and priority conflict |
| officer_resolution | 50 | Completion evidence, role authorization, disputes and closure |

Each row contains id, group_id, split, provenance, input, expected. Consolidated views include task. Inputs/expected are intentionally separate; do not include expected labels as model input. The source reference data is separate from the synthetic sets. Source links and license considerations are in reference/source_manifest.csv. Reference taxonomies support classification but are not actual report texts or training samples.

## How to adapt the proposed models
- Initial multimodal LLM (e.g. Gemini with system prompt): use intent/scope TRAIN examples as few-shot prompt or adapter candidates; use validation to refine schema and prompts. Use test only for evaluation. Do not present this as model fine-tuning unless actual training is performed. Test real images later.
- mDeBERTa (optional): map synthetic domain/intent labels to candidate natural language labels; evaluate against a held-out independently labelled set. Hindi transliteration and Kannada examples are exploratory, not a validated Indic benchmark.
- BGE-M3 / MiniLM: use complaint text pairs to prototype retrieval. The similarity scores in duplicates are synthetic test inputs, **not** measured embedding results. Compute embeddings on actual source/local complaint pairs before fitting thresholds. Labels are deliberately fictional physical-identity cases.
- CLIP: no true paired photographs in this pack. Use reference/local_image_collection_template.csv to collect licensed or consented multiple-view/time-series images and hard negatives. Compute image embeddings from those images; do not train CLIP on description strings pretending they are photographs.
- RDD2022 / visual detector: import original India annotations VOC + licensed JPEGs; retain source class codes; D40 mapping must be verified against the exact release; no depth, roadway ownership or severity is inferred from annotations.
- TACO / waste detector: import original COCO annotations and per-image license information; group similar scenes, augment with local bulk/event waste photos; no fee, ownership, public/private intent or precise quantity labels are inferred from object classes.
- NYC 311 or EDK sewer dataset: use normalized historical categories and timestamps as general reference; no Indian authority routing, negligence or exact physical duplicate inference. MASSIVE provides general NLU examples, not civic-specific intent gold labels.
- Criticality, accountability, service_payment and officer_resolution are **policy and integration tests**, not labelled facts suitable for training safety-critical models. Weights/thresholds/tariffs/SLA are model-development assumptions; assess and calibrate with officials/data before production. Important hazards must not wait on evaluation.
- Independent evaluator: use evaluation TRAIN cases for prompt examples, held-out cases to test output schema and correction. It should independently interpret original input before comparing with proposed action. The backend gate is authoritative; PASS is not permission to commit.

## Splits and leakage
Per task, group IDs assign all five variants of one scenario to exactly one split (60% train / 20% validation / 20% test). Each set is 690/230/230 rows across tasks. Test examples are generated with the same generator and therefore are **not an independent external benchmark**; report synthetic performance explicitly and add an independently labelled, real field sample before claiming generalization. Do not tune on the test split. Actual image and text datasets should also be grouped by physical incident, capture route/scene, and translated utterance identity before splitting. Remove exact/near duplicate images across partitions. Validate languages, labels and ambiguous cases with human reviewers. Source data stays outside the synthetic split.

## Acquire and import real files
1. Download from original source websites using a permitted connection; review source terms and licenses. Do not redistribute image data indiscriminately. Keep raw photos outside Git, strip or protect identifiers and sensitive location metadata, and record dataset version, checksums and rights.
2. Use tools/import_public.py (no keys or network required) on downloaded data. It keeps original labels and marks unavailable confidence, severity and incident identity as null. It excludes exact addresses and does not treat foreign agencies as Indian authorities.
   - RDD: `python tools/import_public.py rdd /path/India --output imported/rdd.jsonl`
   - TACO: `python tools/import_public.py taco /path/annotations.json --images /path/data --license-reviewed --output imported/taco.jsonl`
   - NYC: `python tools/import_public.py nyc /path/311.csv --output imported/nyc.jsonl`
   - MASSIVE: `python tools/import_public.py massive /path/en-US.jsonl --output imported/massive.jsonl`
   - EDK: `python tools/import_public.py edk /path/sewer.json --output imported/edk.jsonl`
   - OSM: `python tools/import_public.py osm /path/region.geojson --output imported/osm.jsonl`
3. Validate actual source provenance, labels, licenses and group-split boundaries. Import does not establish verified physical identity, legal obligations or accurate severity. For OSM, provide attribution and follow ODbL; use local regional extracts or an explicitly authorized geospatial provider.
4. Collect consented real-world image sets for 30+ separate incidents, at least two safe viewpoints each, nearby but distinct negatives, resolved and recurrent issues, and optional observations across time. Never enter moving traffic or dangerous areas to capture evidence. Use the blank local image manifest. Keep exact residential coordinates private, not in public demo.
5. Obtain actual ward, road asset ownership, office contacts, approved SLA and tariff policies from selected government jurisdiction. Until then use DEMO policies and IDs only. Do not label citizens or officials as negligent or guilty from a model score.

## Reproduce & validate
Run `python tools/build_synthetic.py` to rebuild deterministic synthetic files. Run `python tools/validate.py` to inspect counts and splits. Public import utility supports CSV, JSON/JSONL, XML/COCO and optional Parquet (requires pandas and pyarrow). It is designed for local exports; actual full imports are pending source downloads. No model weights, embeddings or predictions are delivered. 
