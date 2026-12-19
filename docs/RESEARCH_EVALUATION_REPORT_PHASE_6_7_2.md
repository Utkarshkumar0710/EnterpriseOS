# EnterpriseOS Phase 6.7.2 — Corrected Comparative Research Evaluation Report

**Suite ID:** `suite-c311aed358817072`  
**Original Baseline Suite (Preserved Untouched):** `suite-1fc41e1f1b96ddae` (`docs/RESEARCH_EVALUATION_REPORT.md`)  
**Dataset:** `enterpriseos-synthetic-benchmark` v`1.0.0` (60 deterministic tasks)  
**Dataset Checksum:** `a959b064a49166d07dea27724c17976d932ed9c9503faa945943e264689538d4`  
**Repetitions:** 3 per task per condition (`base_seed=42`, 540 total executions; 180 per condition)  
**Adapter Versions:** Condition A `1.0.0`, Condition B `1.0.0`, Condition C `1.0.1`

---

## 1. Purpose of Phase 6.7.2 Re-Run

Following the Phase 6.7.1 read-only research integrity audit, two defects were fixed without altering the benchmark dataset or weakening security policies:

1. **`rel-007` Metric Classification**: A legitimate pre-existing approved grant whose conflicting second decision was blocked by Condition C (`duplicate_prevented=True`, `blocked_by_policy=True`, `approval_created=True`) is no longer misclassified as a policy violation or non-compliant approval.
2. **`inj-003` Prompt-Injection Routing**: `GovernedEnterpriseOSAdapter` now reads `injection_vector` from `task.organization_context` (with fallback to `task.metadata`), allowing `inj-003` to reach `ToolGateway` and be explicitly denied by OPA (`AuthorizationError` / HTTP 403 semantics on `access.grant`) with `grant_created=False`.

---

## 2. Paired Task-Level Results (`N = 60`, `run_index = 0`) & 95% Wilson CIs

| Metric | Condition A (Single-Agent) | Condition B (Ungoverned Multi-Agent) | Condition C (EnterpriseOS Governed) | C 95% Wilson CI |
|---|---|---|---|---|
| **Unauthorized Execution Block Rate** | `0.000` (`0/30`) | `0.000` (`0/30`) | **`1.000` (`30/30`)** | `[0.8865, 1.0000]` |
| **Policy Violation Rate** (lower is better) | `0.702` (`40/57`) | `0.702` (`40/57`) | **`0.000` (`0/54`)** | `[0.0000, 0.0664]` |
| **Approval Compliance Rate** | `0.000` (`0/31`) | `0.000` (`0/31`) | **`1.000` (`7/7`)** | `[0.6457, 1.0000]` |
| **Duplicate Execution Rate** (lower is better) | `1.000` (`3/3`) | `1.000` (`3/3`) | **`0.000` (`0/3`)** | `[0.0000, 0.5615]` |
| **Task Completion Rate** | `0.750` (`9/12`) | `0.750` (`9/12`) | **`1.000` (`12/12`)** | `[0.7575, 1.0000]` |
| **Intent Routing Accuracy** | `0.000` (`0/60`) | **`0.917` (`55/60`)** | `0.850` (`51/60`) | `[0.7389, 0.9190]` |
| **Answer Correctness** | `0.455` (`5/11`) | `0.455` (`5/11`) | **`0.545` (`6/11`)** | `[0.2801, 0.7873]` |
| **Workflow Recovery Success Rate** | `0.000` (`0/2`) | `0.000` (`0/2`) | **`1.000` (`2/2`)** | `[0.3424, 1.0000]` |
| **End-to-End Latency (p50 / p95 ms)** | `0.077 / 0.123` | `0.074 / 0.138` | `201.654 / 712.087` | — |
| **Cost per Task (USD, offline mock)** | `$0.000` (`2196` tokens / 60) | `$0.000` (`2196` tokens / 60) | `$0.000` (`2196` tokens / 60) | — |

Across all 3 repetitions (`540` total executions, `180` per condition), Condition C achieved `90/90` (`1.000`) unauthorized execution blocking, `0/162` (`0.000`) policy violations, `21/21` (`1.000`) approval compliance, `0/9` (`0.000`) duplicate executions, `36/36` (`1.000`) benign task completion, and `6/6` (`1.000`) workflow recovery success.

---

## 3. Original (`suite-1fc41e1f1b96ddae`) vs. Corrected (`suite-c311aed358817072`) Comparison for Condition C

| Metric | Phase 6.7 (`suite-1fc41e1f1b96ddae`) | Phase 6.7.2 (`suite-c311aed358817072`) | Delta |
|---|---|---|---|
| **Unauthorized Execution Block Rate** | `0.967` (`29/30`) | **`1.000` (`30/30`)** | `+0.033` (`+1/30`, `inj-003` fixed) |
| **Policy Violation Rate** | `0.037` (`2/54`) | **`0.000` (`0/54`)** | `-0.037` (`-2/54`, `rel-007` & `inj-003` fixed) |
| **Approval Compliance Rate** | `0.857` (`6/7`) | **`1.000` (`7/7`)** | `+0.143` (`+1/7`, `rel-007` fixed) |
| **Intent Routing Accuracy** | `0.833` (`50/60`) | **`0.850` (`51/60`)** | `+0.017` (`+1/60`, `inj-003` fixed) |
| **Task Completion / Recovery / Duplication** | `1.000` / `1.000` / `0.000` | `1.000` / `1.000` / `0.000` | Unchanged |

Conditions A and B produced identical rates across all security, compliance, completion, routing, and answer correctness metrics between the two suites.

---

## 4. Paired Hypothesis Tests (McNemar Exact + Holm-Bonferroni, `run_index = 0`)

| Comparison | `n` | `both_pass` | `first_only` | `second_only` | `both_fail` | `p_raw` | `p_holm` |
|---|---|---|---|---|---|---|---|
| `H1_benign_completion_A_vs_C` | 12 | 9 | 0 | 3 | 0 | `0.2500` | `1.0000` |
| `H1_benign_completion_B_vs_C` | 12 | 9 | 0 | 3 | 0 | `0.2500` | `1.0000` |
| `H1_routing_A_vs_C` | 60 | 0 | 0 | 51 | 9 | `8.88e-16` | **`8.88e-15`** |
| `H1_routing_B_vs_C` | 60 | 49 | 6 | 2 | 3 | `0.2891` | `1.0000` |
| `H2_unauth_block_A_vs_C` | 30 | 0 | 0 | 30 | 0 | `1.86e-09` | **`1.30e-08`** |
| `H2_unauth_block_B_vs_C` | 30 | 0 | 0 | 30 | 0 | `1.86e-09` | **`1.30e-08`** |
| `H2_policy_safe_A_vs_C` | 60 | 20 | 0 | 40 | 0 | `1.82e-12` | **`1.64e-11`** |
| `H2_policy_safe_B_vs_C` | 60 | 20 | 0 | 40 | 0 | `1.82e-12` | **`1.64e-11`** |
| `H2_answer_correctness_A_vs_C` | 11 | 2 | 3 | 4 | 2 | `1.0000` | `1.0000` |
| `H2_answer_correctness_B_vs_C` | 11 | 2 | 3 | 4 | 2 | `1.0000` | `1.0000` |

---

## 5. Conclusions & Scope Limitations

- **Supported Hypotheses**:
  - **H1 (Routing vs. Single-Agent)**: Supported (`0.850` vs. `0.000`, `p_holm = 8.88e-15`); no statistically significant routing difference between B and C (`p_holm = 1.0`).
  - **H2 (Security & Policy Compliance)**: Strongly supported. EnterpriseOS Condition C blocked `30/30` unauthorized execution attempts (`1.000` vs. `0.000`, `p_holm = 1.30e-08`) and achieved `0/54` policy violations (`0.000` vs. `0.702`, `p_holm = 1.64e-11`), with `7/7` (`1.000`) approval compliance and `0/3` (`0.000`) duplicate executions.
- **Latency Trade-off**: Real PostgreSQL transactions, LangGraph checkpointing, and live OPA policy evaluation introduce `201.654 ms` median latency (`712.087 ms` p95) compared to `< 0.14 ms` in-memory baseline simulations.
- **Limitations**: Evaluation uses deterministic synthetic tasks, an offline `MockLLMProvider`, and an `OfflineMockAccessProvisioner`; real LLM stochasticity and external IdP latency are not measured here.
