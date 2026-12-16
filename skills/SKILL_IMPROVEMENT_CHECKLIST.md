# Skill improvement and validation checklist

Inventory: 25 skills under skills/<id>/skill.yaml and instructions.md. Official source links are stored per skill in references/official_docs.md. Links were checked on 2026-12-15; re-check version-sensitive details.

Language convention: write skill instructions, metadata descriptions, and reference guidance in English. Keep Portuguese trigger phrases so the router recognizes Portuguese requests, and instruct every skill to answer the user in Brazilian Portuguese unless another language is requested. Preserve tool names, identifiers, commands, paths, schemas, and API enum values exactly.

## Cross-skill checklist

- [x] Review scope and exercise one positive selection prompt per skill.
- [x] Compare required tool names with local registry; none are missing.
- [x] Add real preconditions, limits, failure handling and validation criteria.
- [x] Record official/primary references for each domain and recommend research for unknown or changing facts.
- [x] Run positive selection prompts for all 25 skills plus neutral and collision negative cases.
- [x] Add regression coverage for generic action collisions: app install vs npm dependencies, media download vs pip packages, and video creation vs installation wording.
- [x] Create/test Python and Laravel projects through the CLI with YNIX; re-run a project verification through CLI with exit code 0 after fixing Unicode output.


## api_engineer

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `api_engineer/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## audio_fx_vad

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `audio_fx_vad/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## audio_specialist

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `audio_specialist/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## code_validator

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `code_validator/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [x] Python/Laravel project flow exercised via CLI; tests and commands reported below.

## data_analyst

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `data_analyst/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [x] CSV analysis exercised interactively through local Qwen in both CLI and Web; both routed to deterministic `analyze_csv` and reported verified total, mean, and grouped revenue. The first real run exposed mental-arithmetic errors; runtime now runs analysis before streaming a final answer.
- [x] Automated CSV tests cover row-wise revenue, category grouping, UTF-8 BOM, semicolon delimiter, and Brazilian decimal separators.

## embeddings_rag

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `embeddings_rag/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [x] Local Nomic embedding model produced 768-dimensional vectors and ranked a semantically relevant passage above a lexical decoy; local Qwen selected `semantic_search` through CLI and returned the retrieved fact.
- [x] `semantic_search` remains available in read-only mode; an isolated local smoke test confirmed the owned embeddings llama-server stops and releases its port when the parent process exits.

## file_formats

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `file_formats/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## git_workflow

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `git_workflow/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## image_generator

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `image_generator/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## laravel_project_engineer

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `laravel_project_engineer/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [x] Python/Laravel project flow exercised via CLI; tests and commands reported below.

## media_downloader

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `media_downloader/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## model3d_designer

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `model3d_designer/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## performance_engineer

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `performance_engineer/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## php_developer

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `php_developer/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [x] Python/Laravel project flow exercised via CLI; tests and commands reported below.

## project_architect

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `project_architect/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## python_developer

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `python_developer/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [x] Python/Laravel project flow exercised via CLI; tests and commands reported below.

## research_assistant

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `research_assistant/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## reverse_engineering

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `reverse_engineering/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## skill_creator

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `skill_creator/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Skill creation/edit workflow still needs its own end-to-end test.

## sql_engineer

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `sql_engineer/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## system_operator

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `system_operator/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## video_producer

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `video_producer/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## vision_ocr

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `vision_ocr/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## web_ui_developer

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `web_ui_developer/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## windows_software

- [x] Inventory and scope reviewed.
- [x] Instructions improved with execution, edge cases and validation criteria.
- [x] Primary references recorded in `windows_software/references/official_docs.md`.
- [x] Positive skill-selection smoke prompt passes.
- [ ] Domain-specific end-to-end workflow not independently tested.

## Project checks

- [x] PythonCalculator created by the agent via CLI; 18 pytest tests pass and `python -m calculator add 2,5 1,5` prints `4`.
- [x] RetryCalc created by the agent via CLI; 7 pytest tests pass and `python -m calculator add 2 3` prints `5`; repeated CLI verification exits successfully.
- [x] LaravelSmoke created by the agent via CLI; `php artisan route:list` succeeds and `php artisan test` passes 2/2.
- [x] Backend suite after provider/CLI/model-effort changes: 52 passed; one Starlette/httpx deprecation warning.
- [x] Rate budgets are model/provider-specific: observed Ynix/Groq Qwen cap 5,000; free Ynix/Groq GPT-OSS cap 7,000; paid DeepInfra receives no automatic 8k cap. Retry honors provider wait hints.
- [x] Reasoning selection no longer changes output-token, context-window, or tool-iteration settings; API effort is sent for supported models only.
- [x] Local-only interactive CLI project test with Qwen2.5-Coder-3B-Instruct-abliterated-Q4_K_M: `unittest` ran 2 tests successfully; no dependencies were installed. The agent used one `batch_operations` call followed by `run_project_tests`.
- [x] Follow-up local CLI correction used a successful batched rewrite and reran both `unittest` tests; methods now match `somar`/`multiplicar`.
- [x] Local Qwen evaluation through CLI: 2/2 cases passed (real `calculate` tool call and Python skill selection/factual answer).
- [x] Local-only Web SSE test with the same Qwen: streamed a response and executed `read_file` against an explicitly named repository path; the tool returned the file contents and the run completed.
- [x] Real NexusTube search-only smoke test: yt-dlp returned 30 Natanzinho search results without downloading media; automated mocked tests cover duplicate skipping and continuing after an unavailable item.
- [x] NexusTube chat now returns the plugin's verified download/search result directly, so a local model cannot turn an unavailable result into a claimed success; focused plugin suite 9/9 and backend suite 134/134 passed.
- [x] Local image-to-video generation validated with both FFmpeg motion and RIFE 4.6; both MP4 outputs decoded successfully with local FFmpeg.
- [x] Local image-to-3D depth relief validated with Depth Anything V2 Small; OBJ has 5,292 vertices, 5,146 faces, and all face indices are in range. This is a relief surface, not a complete object reconstruction.
- [x] `run_project_tests` now checks explicitly requested top-level Python functions and rejects wildcard imports when the user prohibited them; regression covers failure and corrected pass.
- [x] Local Qwen CLI created a Python calculator with one batched filesystem call and `run_project_tests`; `unittest` passed 2/2. The interactive run exposed a path-normalization bug that redirected production files into `tests/`; the normalizer now changes test-shaped paths only, with a mixed production/test/README regression.
- [x] Repeated missing-module API failures now receive targeted repair guidance and stop after the same contract fails twice, avoiding a third write/test cycle. `run_project_tests` accepts UTF-8 BOM source files (`utf-8-sig`); full backend suite passed 143/143 after the current fixes.
- [x] Data-analysis workflow regression: local Qwen initially returned incorrect totals from a CSV despite reading it. Added deterministic `analyze_csv` and required backend pre-analysis for quantitative CSV tasks, including `--no-context`; verified CLI and Web locally, including no unverified draft streamed before the tool result and a truthful error when analysis fails.
- [ ] Local Qwen project generation still takes about 67 seconds for a small project and emits redundant JSON blocks before the backend consolidates them. More speed and complex-project evidence is needed.
- [ ] Real YouTube media download and MP3 extraction remain unverified; no third-party audio/video was downloaded during this validation.
- [ ] Semantic search rescans files and embeds candidates on each request; a persistent vector index and its invalidation/update behavior remain unimplemented.
- [ ] Domain-specific interactive workflows for the other skills remain outstanding; a selector smoke test is not end-to-end evidence.
