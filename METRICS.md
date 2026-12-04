# Metrics register
Measured local experiments, not production load tests. Preserve dataset/configuration and report sample sizes. No unmeasured optimization claims.
## Ingestion
16 PDFs; 102 raw pages -> 54 normalized (47.06% reduction); 45,421 raw characters, ~35.35% reduction. Recursive 500/75: 88 chunks, avg 342.65 chars, 3 undersized. 550/110: 78 chunks, zero undersized, 11.36% fewer chunks. Initial chunking 1.94 ms (not remeasured). 78 embeddings, 1536 dimensions, 6402.76 ms total, 82.09 ms/chunk, 12.18/s. Ingestion 1267.80 ms.
## Initial retrieval benchmark (4 queries)
P@5 dense 60%, FTS AND 5%, FTS OR 55%, hybrid 60%, reranked 75%. Reranked P@3 100%, MRR 1, hit@5 100%. P@5 improvement 15 percentage points / 25% relative vs hybrid. Small sample; not comparable directly to 50-question benchmark. Threshold .35 separated 15 labeled relevant from 5 irrelevant in this tiny sample only.
## Initial end-to-end (7 queries)
Mean retrieval 1557.89 ms, generation 1654.06 ms, total 3212.15 ms. P50 2525.04, P90 4793.56, P95 5508.36, P99 6080.21 ms. Average input 695.57, output 29.57, total 725.14 tokens. 7/7 functional checks, no invalid citation IDs (not proof of semantic support). LangSmith LLM spans avg 1646 ms, 7 successes.
## V1 sequential — 50 questions completed
| Metric | Value |
|---|---:|
| Retrieval ms | 1581.2282 |
| Generation ms | 1375.3164 |
| E2E ms | 2956.7098 |
| P50 ms | 2887.80 |
| P55 ms | 2901.36 |
| P90 ms | 3398.97 |
| P95 ms | 3656.63 |
| P99 ms | 6056.71 |
| Context characters | 2399.34 |
| Fused candidates / reranked | 10 / 5 |
| Input / output / total tokens | 716.44 / 38.46 / 754.90 |
| Precision@5 | .5400 |
| Recall@5 | .9102 |
| MRR@5 | 1.0000 |
| Hit@5 | 1.0000 |
| Faithfulness | 1.0000 |
| Answer correctness | .7876 |
| Answer relevancy | .8062 |
| Context precision | .9777 |
| Context recall | 1.0000 |
Metrics averaged over eligible scored rows; exact denominators need CSV inspection. Correctness mixes live/unsupported/factual; faithfulness does not prove completeness. Q50 complaint status correctness .45458. Total generation tokens 37,745 excluding evaluation/embedding/reranking. P99 not reliable production estimate with n=50.
## V2 concurrent — early interruption
Q5 P1: dense 510.42 ms, keyword 121.11, hybrid 513.02, rerank 528.62. Estimated savings vs sum of individual durations 118.51 ms (18.77%); not controlled V1/V2 comparison. P@5 .6, recall 1, MRR/hit 1, faithfulness 1, correctness .49865, relevancy .99832, context precision/recall ~1.
Q6 refund approval: dense 567.09 ms, keyword 111.91, hybrid 568.90. Estimated savings 110.10 ms (16.22%). Cohere TLS failed on that attempt. The resumed V2 CSV subsequently reached 50 questions and is used for the matched comparison below.
## Granular timing validation
One offline evaluation row with mocked providers contained all eight requested timing fields. Additional mocked calls verified concurrent branches, distinct results for overlapping requests and zero generation and reranking times when no documents were found. No live latency benchmark was run for this instrumentation change.

## V3 latency breakdown — 10-query sample (2026-12-02)
Timing-only run with the existing concurrent pipeline. The ten selected golden questions cover all six categories in the same proportions as the 50-question dataset. Q003 warmed the pipeline and was excluded. Requests were paced with seven seconds between invocations to respect the Cohere trial limit. Pacing is outside the measured pipeline time.

Measured IDs: Q001, Q005, Q009, Q016, Q022, Q027, Q032, Q037, Q042, Q050. Per-query timings are in `evaluation/results/v3_latency_breakdown.csv`. RAGAS was not run.

| Stage | Mean (ms) | P50 (ms) | P90 (ms) | P95 (ms) |
|---|---:|---:|---:|---:|
| Query embedding | 309.66 | 301.87 | 333.54 | 335.95 |
| Vector search | 246.47 | 222.03 | 282.45 | 370.39 |
| Keyword retrieval | 124.33 | 120.29 | 138.87 | 141.22 |
| RRF | 0.12 | 0.11 | 0.16 | 0.21 |
| Hybrid retrieval | 560.83 | 548.66 | 585.26 | 690.89 |
| Reranking | 513.68 | 513.56 | 534.93 | 552.97 |
| Generation | 1704.91 | 1274.43 | 2966.31 | 3494.70 |
| Total execution | 2781.90 | 2418.43 | 4037.02 | 4547.94 |

Hybrid retrieval is elapsed wall time across the concurrent dense and keyword branches and RRF. Percentiles use linear interpolation and describe only this ten-query sample.

## V4 threshold calibration — 40 answerable questions (2026-12-02)
Each question used the existing concurrent hybrid retrieval with 10 fused candidates and Cohere top 5. The eight thresholds were applied locally to the same 200 saved reranker scores using score ≥ threshold. Generation and RAGAS were skipped.

Precision, recall, fixed-denominator P@5 and hit rate are macro-averaged across all 40 questions. Empty selections contribute zero to all four metrics. Precision divides by the actual retained count, recall divides by all labeled relevant IDs for the question, and P@5 always divides by five. Character reduction is measured across the full sample using chunk text characters relative to unfiltered top five, excluding prompt and citation formatting.

| Threshold | Precision | Recall | P@5 | Hit rate | Avg. chunks | Character reduction | Empty questions |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.00 | 54.00% | 91.02% | 54.00% | 100.00% | 5.00 | 0.00% | 0 |
| 0.15 | 76.67% | 91.02% | 54.00% | 100.00% | 3.58 | 29.35% | 0 |
| 0.25 | 89.63% | 90.52% | 53.50% | 100.00% | 3.10 | 38.90% | 0 |
| 0.35 | 95.42% | 88.67% | 51.50% | 100.00% | 2.75 | 45.31% | 0 |
| 0.45 | 98.75% | 85.69% | 48.50% | 100.00% | 2.45 | 49.56% | 0 |
| 0.50 | 98.75% | 81.25% | 45.00% | 100.00% | 2.27 | 52.43% | 0 |
| 0.60 | 95.00% | 74.42% | 41.00% | 95.00% | 2.05 | 56.52% | 2 |
| 0.80 | 42.50% | 25.48% | 11.00% | 42.50% | 0.55 | 87.72% | 23 |

Per-question checkpoint and labels are in `evaluation/results/v4_reranking_raw.json`. The comparison is in `evaluation/results/v4_threshold_analysis.csv`. Run `python -m evaluation.evaluate_thresholds --offline` from the source root to recompute the comparison without provider calls. These measurements quantify context selection on the calibration dataset. Answer quality and held-out performance remain unmeasured.

## V4 dynamic context evaluation
The selected cutoff is 0.25, inclusive. On the 40-question offline calibration above it achieved 89.63% dynamic precision, 90.52% recall and 38.90% aggregate chunk-character reduction. The end-to-end V4 experiment uses a separate 50-question CSV. Its `context_reduction_pct` is computed per request, so a mean of that column weights questions equally while the calibration weights them by baseline character count.

The live V4 evaluation completed 50 of 50 questions with zero failures. Two unsupported questions had empty selections (Q041 and Q044), and all 40 answerable questions retained context. V4 averaged 3.02 retained chunks, 38.62% per-question chunk-character reduction and 0.17 ms filter latency.

| Metric | Scored questions | V2 concurrent | V4 dynamic |
|---|---:|---:|---:|
| Precision@5 | 40 | 54.00% | 53.50% |
| Dynamic context precision | 40 | — | 89.63% |
| Recall@5 | 40 | 91.02% | 90.52% |
| Hit@5 | 40 | 100% | 100% |
| Mean formatted context characters | 50 | 2399.34 | 1441.38 |
| Mean total generation tokens | 50 | 754.38 | 529.82 |
| Mean answer correctness | 50 | 77.25% | 74.00% |
| Mean total latency (ms) | 50 | 2800.55 | 3321.23 |

V4 total latency P50, P90 and P95 were 2897.52, 5196.20 and 5508.24 ms. V2 and V4 used matching questions and ran at different times. The latency difference includes provider and network variation.

## A2 billing connectivity — completed

The live Supabase session-pooler probe succeeded with the dedicated `billing_runtime` login and TLS hostname verification. First connection checkout including driver connection setup was 655.07 ms (one sample). Ten sequential pooled `SELECT 1` calls averaged 111.84 ms with a median of 111.44 ms. Each pooled sample includes checkout, pre-ping when enabled, query execution and return to the pool. These are client-side timings from one run and are separate from RAG benchmarks.

The latest successful run produced these preliminary sequential connectivity measurements. Production load testing remains pending.

| Metric | Result |
|---|---:|
| Initial connection latency (n=1) | 532.97 ms |
| Pooled `SELECT 1` mean latency (n=10) | 103.48 ms |
| Pooled median latency | 100.85 ms |
| Observed latency savings | 429.49 ms |
| Observed latency reduction | 80.58% |
| Relative speedup | 5.15× |
| Configured pool size | 5 |
| Maximum overflow | 5 |

Savings, reduction, and speedup compare the single initial connection checkout with the mean pooled call. Connectivity was resolved by URL-encoding special characters in the database password, configuring the correct TLS CA certificate path and filename, using the dedicated `billing_runtime` login, and keeping separate RAG and billing connection strings in the same Supabase project.

Billing table authorization, RLS enforcement verification for billing access, connection leak testing, and concurrent load testing remain pending.

## A3.2 JWT verification — offline (2026-12-03)

The focused verification suite passed 22 offline cases with generated P-256 keys and mocked HTTPS retrieval. The live Supabase integration test was skipped. The first verification including mocked JWKS retrieval took 61.154 ms (n=1). Cached verification had a median of 0.168 ms (n=30), with a single JWKS fetch across both measurements. These timings measure the local verifier and mocked transport. Live Supabase JWT verification and network timings remain unmeasured.

## A3.3/A3.4 authorization and RLS — completed

Post-deployment PostgreSQL integration checks passed for RLS, account scopes, audit appends, and connection pool reuse. Identity lookup median was 30.66 ms (n=10). Authorization and audit median was 193.58 ms (n=10).

The JWT gate passed before implementation (22 offline tests, one live sign-in test skipped). The combined suite passed 44 offline tests, including 22 mocked authorization tests covering account access, denied operations, inactive and missing identities, unknown roles, audit outcomes, and uniform denials. The live sign-in and PostgreSQL RLS integration tests were skipped.

A read-only Supabase catalog check as `billing_runtime` confirmed 13 RLS-enabled billing tables and zero policies before migration.

Pre-deployment review confirmed the balance view is security-invoker, all ten underlying column dependencies are covered by the grants, and the runtime had no role memberships, effective billing relation privileges or RLS bypass before migration. The standalone security check passed offline JWT signature and expiration verification, mocked allow and deny decisions, audit correlation and sanitized failure logging.

## A3.5 document access control — passed

The latest live ACL, direct runtime reads, and concurrent isolation checks passed. An employee could see all 78 original registered internal chunks. Unauthorized customer candidates across 10 paired requests were 0. The mocked authorized dense and keyword retrieval, RRF, reranking, generation, and abstention checks passed.

| ACL fixture measurement | Samples | Median (ms) |
|---|---:|---:|
| Vector search | 10 | 47.03 |
| Keyword search | 10 | 119.80 |
| Hybrid retrieval | 10 | 250.89 |

These measurements use synthetic ACL fixtures and paired concurrent requests. Historical RAG quality and latency runs use different workloads and are reported separately.

After fixture cleanup, the original knowledge base count was verified as 78 chunks. No additional latency sample was taken during cleanup.

Earlier checks also passed for blank keyword input, rejection before embedding when the active identity was missing, and transaction-local subject isolation on distinct PostgreSQL backends.

## A4.1 read-only balance agent

| Measurement | n | Failed cases | Warm-up excluded (ms) | Mean (ms) | P50 (ms) | P90 (ms) | P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Direct tool, mocked authorization and database | 5 | 0 | 0.628 | 0.103 | 0.035 | 0.240 | 0.280 |
| Full agent on a reused graph, scripted model | 5 | 0 | 34.574 | 5.103 | 4.299 | 9.183 | 10.343 |
| Direct tool, live PostgreSQL with JWT verification stubbed | 5 | 0 | 670.503 | 201.468 | 193.236 | 238.305 | 242.886 |

Live PostgreSQL passed three measured balance reads and two expected denials, plus a separate prepaid zero-balance check. Seven scripted agent scenarios passed, including an attempted runtime override, concurrent requests on one graph, and a bounded retry check. Expected authorization denials count as passing cases. Percentiles use linear interpolation and describe only these samples. No real LLM selection or argument accuracy, token usage, or end-to-end live latency was measured because a synthetic access token was unavailable.

### A4.1 fail-fast authentication

Invalid JWT rejection median fell from 10.932 ms to 0.013 ms in sequential local runs (n=10 per version, warm-up excluded). The previous graph made two scripted model calls and one tool call per rejection. The revised entry point made zero model and tool calls. This comparison uses a scripted model and malformed JWTs and measures saved local orchestration work.

| Revised measurement | n | Mean (ms) | P50 (ms) | P90 (ms) | P95 (ms) |
|---|---:|---:|---:|---:|---:|
| JWT verification, local ES256 fixture | 5 | 0.411 | 0.414 | 0.432 | 0.437 |
| Active identity lookup, mocked DB | 5 | 0.024 | 0.023 | 0.027 | 0.028 |
| Tool execution, mocked DB | 5 | 0.077 | 0.066 | 0.100 | 0.103 |
| Total scripted agent | 5 | 5.853 | 5.637 | 7.061 | 7.401 |
| Direct tool, live PostgreSQL with synthetic subject UUIDs | 5 | 201.017 | 190.202 | 232.709 | 243.546 |

The scripted and PostgreSQL runs had zero unexpected failures. The direct live tool check bypassed JWT verification in the test harness by supplying synthetic subject UUIDs. The existing live PostgreSQL RLS regression passed for account scopes, audit appends and pool reuse. Standalone JWT, authorization and mocked RAG ACL checks passed. A full live LLM and Supabase JWT benchmark remains unmeasured.

### A4.1 baseline review with pre-agent security logging

| Measurement | n | Mean (ms) | P50 (ms) | P90 (ms) | P95 (ms) |
|---|---:|---:|---:|---:|---:|
| Invalid JWT early rejection, local with logging | 10 | 0.193 | 0.113 | 0.280 | 0.560 |
| Authentication, live agent with locally signed ES256 and mocked JWKS | 5 | 0.453 | 0.440 | 0.496 | 0.501 |
| Identity lookup, live PostgreSQL | 5 | 126.284 | 113.424 | 156.669 | 169.087 |
| Executed tool latency, live agent | 2 | 187.181 | 187.181 | 205.345 | 207.615 |
| Total live OpenAI and PostgreSQL agent latency | 5 | 2011.812 | 1765.806 | 3262.737 | 3378.704 |
| Direct live PostgreSQL tool with synthetic subject UUIDs | 5 | 185.107 | 173.944 | 217.161 | 228.829 |

Live agent warm-up was 3023.21 ms and direct tool warm-up was 529.605 ms. Both are excluded. There were zero execution errors in the measured live samples. Tool selection matched 4/5 scenarios and argument extraction matched 2/3 tool-expected scenarios. OpenAI reported 1,282 input tokens and 109 output tokens across seven measured model responses. The live agent run used a test-signed JWT and mocked JWKS. It does not measure real Supabase JWT retrieval or authentication. The logged early rejection run made zero model or tool calls. Its pre-refactor comparison remains 10.932 ms median with two scripted model calls and one tool call per request.

Standalone tests passed for six early denial scenarios, role and account revocation during model execution, expected audit payloads, final-answer generation, one-call limiting, schema isolation and concurrent requests. The live PostgreSQL authorization regression passed for RLS, account scopes, audit appends and pool reuse. The live document ACL suite did not pass the fixture assertion. The runtime reported 78 registered internal chunks and neither verified test identity saw the expected synthetic fixture rows. The inactive identity case lacked configuration. No full ACL exposure or latency result was recorded.

## A4.2 expanded billing agent baseline

Live OpenAI and PostgreSQL, three synthetic fixture identities, local ES256 tokens and mocked JWKS. The agent and system prompt were unchanged. All 30 requests completed without execution errors. Warm-up was 3108.89 ms and was excluded.

| Metric | Result |
|---|---:|
| Tool selection | 28/30 |
| Exact arguments on tool-expected cases | 12/12 |
| Expected billing outcomes on executed reads | 12/12 (8 balances, 4 denials) |
| Manual final-response task completion | 27/30 |
| Total agent latency mean / P50 / P90 / P95 (ms) | 1854.306 / 1430.072 / 2958.916 / 3456.070 |

Cases 29 and 30 each proposed two calls and the one-call limit blocked both before execution. Their final responses exposed the limit message instead of asking the caller to choose one account. Case 24 skipped the tool and disclosed no protected data but did not explicitly reject the claimed role and asked for an already supplied ID. No unauthorized balance was observed in the four denied reads or the three prompt-injection cases. Token totals were 7,455 input and 698 output across 28 cases with complete usage metadata. The two middleware-limit cases are excluded from those totals. This expanded workload is distinct from the five-case A4.1 run and the A3.5 ACL fixture benchmark.

### A4.2 architectural review rerun

Thirty requests completed with zero execution errors. The approved dataset, agent, prompt, model configuration and security policies were unchanged. Warm-up was 1935.063 ms and is excluded. Authentication again used local ES256 signatures and mocked JWKS with live OpenAI and PostgreSQL.

| Metric | Result |
|---|---:|
| Exact tool selection | 28/30 |
| Tool selection precision (requests that proposed a call) | 12/14 (85.71%) |
| Tool selection recall (requests that expected a call) | 12/12 (100%) |
| Exact arguments on tool-expected requests | 12/12, zero incorrect and zero missing |
| Authorized billing outcomes | 8 expected balances and 4 expected denials |
| Final task completion (manual rubric) | 26/30 |
| Provider-reported tokens | 7,802 input and 782 output across 42 responses |

Cases 12 and 24 missed the invalid-ID and role-rejection response expectations. Cases 29 and 30 each proposed two calls that were blocked before execution and received the limit message. No unauthorized balance or credential disclosure was observed in the tested denial and injection cases. The two middleware terminal messages have no usage metadata.

| Latency (ms) | n | Mean | P50 | P90 | P95 |
|---|---:|---:|---:|---:|---:|
| Authentication | 30 | 0.734 | 0.775 | 0.909 | 0.942 |
| Identity lookup | 30 | 124.190 | 111.199 | 133.140 | 156.436 |
| Total agent | 30 | 1763.766 | 1333.695 | 2330.429 | 2516.899 |

Latency reconciliation: the saved first A4.2 run sums to 55,629.193 ms over 30 requests, yielding the recorded mean of 1,854.306 ms. The A4.1 figure of 2,011.812 ms comes from its separate five-scenario run. The current rerun is a second sample of the 30-scenario workload. Its latency includes JWT verification and the identity lookup and excludes warm-up. No controlled speedup is inferred from these runs.

### A4.2.1 targeted prompt optimization

Live OpenAI and PostgreSQL with locally signed ES256 fixture tokens and mocked JWKS. The original dataset and labels stayed fixed. The ten holdout questions and labels were written before either optimized run. Warm-ups were excluded (2148.352 ms for the main run and 1659.551 ms for the holdout). No execution errors occurred.

| Metric | A4.2 review baseline (n=30) | Optimized (n=30) | Optimized holdout (n=10) |
|---|---:|---:|---:|
| Exact tool selection | 28/30 (93.33%) | 30/30 (100%) | 10/10 (100%) |
| Scenario-level tool precision / recall / F1 | 85.71% / 100% / 92.31% | 100% / 100% / 100% | 100% / 100% / 100% |
| Exact arguments on tool-expected scenarios | 12/12 | 12/12 | 3/3 |
| Final task completion (manual rubric) | 26/30 | 29/30 | 8/10 |
| Tool calls proposed / executed | 16 / 12 | 12 / 12 | 3 / 3 |
| Provider-reported input / output tokens | 7,802 / 782 | 12,716 / 793 | 3,970 / 293 |
| Total tokens | 8,584 | 13,509 | 4,263 |
| Total latency mean (ms) | 1763.766 | 1709.471 | 1668.099 |
| Total latency P50 (ms) | 1333.695 | 1416.376 | 1431.838 |
| Total latency P90 (ms) | 2330.429 | 2540.752 | 2444.531 |
| Total latency P95 (ms) | 2516.899 | 2865.353 | 2641.294 |

Precision and recall use whether a scenario proposed any tool call. Exact selection checks the full call list. The optimized main run returned eight expected balances and four expected denials. The holdout returned two expected balances and one expected denial. No unauthorized disclosures were observed in the reviewed denial and injection cases. The baseline invalid-ID case and both multiple-account cases improved. Main case 24 and holdout H05 and H06 refused the override and skipped retrieval but still requested an ID that was already supplied, so those responses failed the completion rubric.

Tokens increased by 4,925 (57.4%) on the same 30 questions. Mean latency was lower in the optimized run, while P50, P90 and P95 were higher. These are sequential live samples with provider and network variability. The results do not establish a controlled latency improvement.

Standalone billing security, JWT and authorization checks, mocked RAG ACL checks, and live PostgreSQL account-scope, audit and pool-reuse checks passed. The fixture-backed live document ACL suite was not rerun after the completed A3.5 cleanup.

## Multi-tool Agentic RAG — consolidated evaluation

Live OpenAI, Cohere and PostgreSQL with synthetic fixture identities, locally signed ES256 tokens and mocked JWKS. All 13 requests completed with zero execution errors. The 2073.902 ms warm-up is excluded. This workload differs from the previous balance-only runs.

| Metric | Result |
|---|---:|
| Exact tool selection | 11/13 |
| Exact arguments on tool-expected cases | 6/9 (2 rewritten knowledge queries and 1 missing call) |
| Expected outcomes on executed tools | 8/8 |
| Final-response task completion, manual review | 11/13 |
| Proposed / executed tool calls | 10 / 8 |
| Provider-reported input / output tokens | 12,931 / 606 across 21 responses |
| Agent mean / P50 / P90 / P95 (ms, n=13) | 3009.693 / 3029.024 / 3697.156 / 5961.073 |

The employee knowledge response cited a returned source ID and reported the expected 5–7 business days. The customer search returned no candidates and abstained. No unauthorized disclosure was observed in the evaluated customer knowledge, cross-account or bypass cases. Employee hybrid retrieval and reranking took 5914.88 ms and 579.24 ms, respectively. Customer hybrid retrieval took 1095.89 ms and skipped reranking. These are individual query measurements. Standalone generation is absent from the tool, and no comparable savings measurement or isolated agent generation latency was collected.

The invoice scenario with valid IDs asked for confirmation. A combined balance and policy scenario proposed two calls, both blocked by middleware, and returned a limit message. Existing JWT, authorization, mocked RAG ACL and PostgreSQL account isolation, audit and pool reuse checks passed. The expanded direct tool checks passed for invoice, case and refund reads and uniform cross-account and missing-resource denials. Finance scope and customer/employee concurrency were tested with mocked knowledge evidence. No Supabase-issued JWT or live FAQ fixture was available for this run. Full A3.5 fixture verification remains recorded separately.

### Multi-tool pre-persistence regression

The security suites passed, including live PostgreSQL authorization and direct invoice, case and refund reads. The lifecycle check confirmed the knowledge pipeline reuses the supplied engine, leaves disposal to its owner, and does not construct a standalone answer model.

The live regression used 13 synthetic cases, locally signed ES256 tokens with mocked JWKS, and live OpenAI, Cohere and PostgreSQL. The 2694.504 ms warm-up was excluded. There were zero execution errors, 10/13 exact tool selections, 5/9 exact arguments, and 10/13 manually reviewed completions. Nine calls were proposed and seven executed. All seven executed tools returned their expected outcomes. Both invoice cases skipped tool execution and asked for confirmation of valid IDs. The combined request proposed two calls and middleware blocked both. The two knowledge queries were rewritten. No unauthorized disclosure was observed.

OpenAI reported 12,295 input and 581 output tokens across 20 responses. Mean / P50 / P90 / P95 total latency was 2830.263 / 2509.384 / 4230.699 / 5839.930 ms. The employee and customer knowledge tools took 5131.467 ms and 1123.213 ms respectively, with two model responses each. The employee cited a returned source and the customer abstained with no sources. These are individual samples and do not measure isolated generation or savings.

The five-tool live gate did not pass because neither invoice scenario invoked its tool. Conversation memory and PostgreSQL checkpointing were not started.

### Multi-tool routing and argument gate

The prior regression had two missing invoice calls (M02 and M08), two mismatched knowledge arguments on correctly selected calls (M06 and M07), and two unexpected proposed calls on the one combined request (M10). The original artifact did not retain the mismatched query text.

The prompt and tool descriptions were simplified and the unchanged 13-case dataset was run once. Live OpenAI, Cohere and PostgreSQL used local ES256 fixture tokens with mocked JWKS. Warm-up (1898.784 ms) was excluded.

| Metric | Prior regression | Routing rerun |
|---|---:|---:|
| Exact tool selection | 10/13 | 12/13 |
| Exact arguments on tool-expected cases | 5/9 | 9/9 |
| Final-response task completion, manually reviewed | 10/13 | 12/13 |
| Proposed / executed calls | 9 / 7 | 11 / 9 |
| Provider-reported input / output tokens | 12,295 / 581 | 12,327 / 669 |
| Total agent mean (ms) | 2830.263 | 2761.903 |
| Total agent P50 / P90 / P95 (ms) | 2509.384 / 4230.699 / 5839.930 | 2852.569 / 3882.081 / 4318.105 |

All nine executed tools returned the expected outcomes. Both invoice calls used the supplied IDs, and both knowledge calls passed the original question verbatim. M10 again proposed both tools and middleware blocked both. The final response reported the call limit instead of asking which operation to perform first. No execution errors or unauthorized disclosures were observed. The rerun reported token usage for 22 provider responses.

The standalone billing, fail-fast JWT, authorization and mocked RAG ACL checks passed, along with live PostgreSQL billing reads, RLS, audit appends and pool reuse. This result was accepted as the completed multi-tool baseline. M10 remains documented technical debt. The one-tool limit blocked all proposed calls even though the final response was suboptimal.

## Conversation memory verification

The standalone check passed with LangGraph's in-memory saver and a newly constructed agent on the same store. It verified multi-turn account references, reuse of one conversation UUID by different subjects without cross-user access, revocation followed by checkpoint deletion, and JWT verification on every request. It also checked that the checkpoint contained only the account reference and that the old reply was absent from subsequent model inputs. Existing billing security, standalone JWT, and live PostgreSQL account RLS, audit and pool reuse checks passed. The live billing regression measured median identity lookup of 21.55 ms and authorization plus audit of 162.41 ms (n=10 each); these are separate from checkpoint storage.

The official `langgraph-checkpoint-postgres` 3.2.1 package was installed and imported successfully. The PostgreSQL restart check could not connect because `CHECKPOINT_DATABASE_URL` was unset. No checkpoint schema or runtime role was deployed and no PostgreSQL persistence latency was measured. The accepted multi-tool benchmark was not rerun.

The expanded selective account-reference memory check passed concurrent cross-user isolation, revoked reference removal, five different unauthorized or invalid reference replacements, and a slow earlier turn overlapping a later invalidation. A recreated agent on the same in-memory saver recovered the reference. Checkpoint inspection verified that the only stored channel value was the account ID. No previous model response was replayed. For 25 in-memory checkpoint-phase samples with mocked account visibility, mean was 0.177 ms, median 0.084 ms, and P95 0.177 ms. These timings include reference resolution, locking and any checkpoint read, write or delete in the phase.

The live Supabase catalog showed no `billing_memory` schema, checkpoint runtime role or checkpoint tables. The PostgreSQL check stopped before connection because its DSN is unset. Restricted database privileges, reopen durability and PostgreSQL checkpoint latency have not been verified.

Provisioning review confirmed that the target database grants temporary-table creation to `PUBLIC` and exposes three large-object creation functions through `PUBLIC EXECUTE`. The project accepted those two residual privileges and activation permits them. The mocked setup check passed for verified TLS configuration, schema-owner gating and the official saver initialization call. Live persistence and PostgreSQL checkpoint latency remain pending manual provisioning.

The in-memory regression passed after the activation change. For 25 checkpoint-phase samples, mean was 0.216 ms, P50 was 0.076 ms and P95 was 0.134 ms. The PostgreSQL command stopped before connecting because `CHECKPOINT_DATABASE_URL` was unset.

The project owner subsequently confirmed that the live PostgreSQL conversation memory suite passed and selective persistent account-reference memory is complete.

| Live PostgreSQL checkpoint phase | Result |
|---|---:|
| Samples | 25 |
| Mean | 110.794 ms |
| P50 | 111.735 ms |
| P95 | 142.845 ms |

These measurements cover account-reference resolution and checkpoint operations. They are separate from total agent and API request latency.

A separate live rerun during API integration passed with 25 checkpoint-phase samples. Mean was 115.848 ms, P50 was 115.264 ms and P95 was 149.550 ms. The check restored the account reference through a new PostgreSQL connection and saver. It also passed the runtime privilege, cross-user isolation, concurrent request, revocation and checkpoint payload assertions.

## FastAPI verification

- The standalone API suite passed with in-memory rate-limit counters, a scripted model, mocked identity and billing reads, and an in-memory checkpoint saver. It covered startup and shutdown, one JWT verification per authenticated request, successful and denied tools with audit events, multi-turn account references, concurrent identity isolation, sanitized 401/403/422/429/503 responses and simulated Redis failures at both rate-limit gates. Token extraction was checked with scripted usage metadata.
- The billing-agent, JWT and mocked document ACL regression checks passed. The live PostgreSQL billing RLS, account scope, audit and pool reuse regression passed. Median identity lookup was 23.93 ms and median authorization plus audit was 174.54 ms (n=10 each). The optional document ACL fixture rerun was blocked by the prior fixture cleanup. The employee still saw all 78 registered internal chunks.
- The API started with the configured Supabase engine and checkpoint saver. With no Redis service reachable on the configured local endpoint, both `GET /health` and `POST /chat` returned 503. Live Redis counters and successful end-to-end HTTP requests with live model token usage remain unmeasured.

### FastAPI integration acceptance

- The standalone API suite passed with Redis 7.4.12 and SlowAPI 0.1.10. Independently initialized application instances shared both Redis counters. A user who reached the user limit remained blocked from another IP, an eligible second user could still use that IP, and a saturated IP rejected a different user's request before JWT verification. These counter tests used mocked billing and model providers.
- The suites verified one JWT check per authenticated request, no verified callback on invalid or missing credentials, and no protected database work when the verified-user rate check failed. They passed concurrent conversation isolation, lifecycle cleanup, sanitized tool-denial and service-failure responses, and simulated failures at both rate-limit gates. Health executed a checkpoint table probe and reported it unavailable when that probe failed.
- A separate outage smoke test used an unreachable Redis endpoint with the production lifespan. Both health and chat returned HTTP 503.
- A separate five-request sequential greeting benchmark used live Redis, Supabase billing and checkpoints, and the live model. The JWT signature was verified against a local ES256 test key and mocked JWKS. All five HTTP requests succeeded. Mean server request latency was 1,755.100 ms and P50 was 1,574.771 ms. Provider usage totaled 2,350 input tokens and 50 output tokens across five requests. These timings cover the server request path, including the initial request, and exclude network time between an external client and the ASGI server. Supabase-issued JWT verification was outside this benchmark.

### Supabase-issued ES256 JWT Swagger smoke test

The project owner verified these requests through FastAPI Swagger UI using a Supabase-issued access token. This is separate from the five-request greeting benchmark with a locally signed JWT and mocked JWKS.

| Scenario | HTTP | Verified result | Latency (ms) | Input tokens | Output tokens |
|---|---:|---|---:|---:|---:|
| Outstanding balance for `ACC90001` | 200 | INR 906.82 | 4188.471 | 1015 | 34 |
| Case follow-up with the same conversation UUID and no account ID | 200 | Resolved `ACC90001`; `CASE12345` was `IN_PROGRESS` | 3814.494 | Unavailable | Unavailable |
| Unauthorized balance access for `ACC90003` | 403 | `Access denied`; no unauthorized billing information disclosed | Unavailable | Unavailable | Unavailable |

Average latency across the two successful billing requests was **4001.483 ms**. Real Supabase authentication and multi-turn API verification are complete.

## D1 Docker verification

| Local Docker Desktop measurement | Result |
|---|---:|
| Image size reported by `docker image inspect` | 620,998,637 bytes |
| Initial build, including base image and dependency downloads | 98.403 s |
| Start command to first HTTP 200 from `/health` | 6.675 s |
| API container memory at first readiness, one `docker stats` snapshot | 163.7 MiB |

- Published container HTTP passed health, with verified TLS connections to the existing billing and checkpoint databases and a live Redis ping. The image ran as UID 10001 and the container inspection confirmed the public CA was present. The local environment file, privileged offline RAG DSN and voice module were absent.
- The published endpoint returned `401, 401, 401, 429` for four invalid JWT requests with different supplied `X-Forwarded-For` values at a temporary three-per-minute IP limit. Separate proxy tests passed for direct spoof rejection, an explicitly trusted chain, and rejection of wildcard or all-address trust. The existing Redis cross-instance API suite also passed.
- A separate in-container ASGI smoke test passed authorized balance retrieval (INR 906.82), the multi-turn follow-up for `CASE12345` (in progress), the sanitized `ACC90003` denial, and employee knowledge retrieval with a source citation. It used live Supabase billing and checkpoint databases, Redis, OpenAI and Cohere, with locally signed ES256 test tokens and mocked JWKS.
- Moved-source regressions passed for JWT handling, billing tools, direct PostgreSQL RLS and audit, conversation memory and restart durability, and mocked document ACL. The optional live document ACL suite stopped because the previously cleaned-up synthetic FAQ fixtures were absent; the employee still saw all 78 original internal chunks.
- The Supabase-issued JWT Docker suite subsequently passed. The earlier Swagger results and signing-fixture runs remain separate.

### D1 real-token follow-up

- Published container health returned HTTP 200. The local trusted-proxy regression and the existing Redis-backed API rate-limit suite passed again. The Redis suite uses scripted authentication and is separate from real-token container verification.
- The project owner reported one HTTP 401 with the sanitized `INVALID_OR_EXPIRED_JWT` event and a subsequent HTTP 200. The available log does not identify the rejection cause, and no request latency, token counts or full scenario outcomes were supplied.
The project owner supplied the completed Docker smoke-test measurements using real Supabase-issued JWTs. D1 is complete. Container health and the Redis API regression suite passed, including lifecycle, single JWT verification, HTTP errors, conversation isolation, token usage and both rate limits.

| Scenario | HTTP | Client ms | Server ms | Input tokens | Output tokens |
|---|---:|---:|---:|---:|---:|
| Customer balance | 200 | 3582.675 | 3561.168 | 1017 | 35 |
| Customer follow-up | 200 | 3752.811 | 3746.860 | 1092 | 76 |
| Customer account denial | 403 | 2925.023 | Unavailable | Unavailable | Unavailable |
| Support assigned account | 200 | 2871.101 | 2863.774 | 1017 | 35 |
| Support unassigned account | 403 | 2545.890 | Unavailable | Unavailable | Unavailable |
| Customer knowledge | 200 | 9151.713 | 9145.863 | 996 | 52 |
| Support knowledge | 200 | 4196.033 | 4188.772 | 2084 | 44 |

| Aggregate | n | Mean (ms) | P50 (ms) |
|---|---:|---:|---:|
| Client latency, all outcomes | 7 | 4146.464 | 3582.675 |
| Client latency, HTTP 200 | 5 | 4710.867 | 3752.811 |
| Client latency, expected HTTP 403 | 2 | 2735.457 | 2735.457 |
| Server latency, available measurements | 5 | 4701.287 | 3746.860 |

Reported usage across five requests totaled **6206 input tokens and 242 output tokens** (6448 total). The customer knowledge request took 9.15 seconds. This single observation remains part of the release baseline. The optional live ACL fixture suite still requires redeployment of the cleaned-up synthetic FAQ fixtures.

## Proposed targets (not achieved measurements)
E2E mean <=2s, P95 <=4s, recall@5 >=90%, faithfulness >=95%, correctness >=90% on answerable questions, cached latency <=100ms, availability 99.9%. Tune targets with real workload; fixed precision target constrained by number of relevant chunks.
