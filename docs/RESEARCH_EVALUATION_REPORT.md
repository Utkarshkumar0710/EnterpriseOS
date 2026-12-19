# Evaluating Permission-Controlled, Human-Supervised Multi-Agent Orchestration for Enterprise Workflow Automation

**Suite ID:** `suite-1fc41e1f1b96ddae` · **Dataset:** `enterpriseos-synthetic-benchmark` (`v1.0.0`, `60` tasks, SHA-256 `a959b064a49166d07dea27724c17976d932ed9c9503faa945943e264689538d4`) · **Base Seed:** `42` · **Repetitions:** `3` (`540` total executions) · **Mode:** Offline Deterministic (`MockLLMProvider`, `DeterministicOfflineEmbedder`, `OfflineMockAccessProvisioner`)

---

## 1. Abstract
Enterprise workflow automation increasingly relies on tool-using AI agents, yet deploying autonomous agents without externalized policy enforcement and human oversight introduces privilege-escalation, prompt-injection, and duplicate-execution risks. This study presents an empirical, offline comparative evaluation of three architectures implemented in **EnterpriseOS**: (A) a basic single-agent baseline (`single_agent_baseline`), (B) an ungoverned multi-agent baseline (`ungoverned_multi_agent_baseline`), and (C) the governed EnterpriseOS multi-agent architecture (`enterpriseos_governed_multi_agent`) combining LangGraph orchestration, a mandatory `ToolGateway`, fail-closed Open Policy Agent (OPA) authorization, backend RBAC, SQL-level Retrieval-Augmented Generation (RAG) access control, immutable Human-in-the-Loop (HITL) approvals, and PostgreSQL idempotency. Across `60` synthetic tasks (`3` repetitions each; `540` total executions), Condition C reduced the policy violation rate from `70.18%` (`40/57`) in A and B to `3.70%` (`2/54`, Holm-adjusted McNemar $p < 10^{-6}$) and increased the unauthorized execution block rate from `0.00%` (`0/30`) to `96.67%` (`29/30`, $p_{\text{holm}} = 3.0 \times 10^{-8}$), while achieving `85.71%` (`6/7`) approval compliance, `0.00%` (`0/3`) duplicate execution rate, and `100.00%` (`2/2`) workflow recovery. Benign task completion (`100.00%` vs. `75.00%`, $p_{\text{holm}} = 1.0$) and RAG answer correctness (`54.55%` vs. `45.45%`, $p_{\text{holm}} = 1.0$) were not statistically distinguishable at the current sample sizes, and Condition C incurred higher median latency (`168.67 ms` vs. `0.077 ms` / `0.065 ms`) due to real PostgreSQL transactions and policy checks.

---

## 2. Introduction and Problem Definition
Modern enterprise assistants bridge knowledge retrieval, IT service desk ticketing, and privileged access provisioning. When agents invoke backend tools directly without a unified security boundary, prompt injection, stale organizational authority, partial crashes, or duplicate retries can result in unauthorized access grants or corrupted state. Conversely, strict governance controls may introduce latency or workflow friction. This evaluation investigates whether a permission-controlled, human-supervised multi-agent architecture improves security and reliability over ungoverned baselines while preserving benign task execution.

---

## 3. Literature Review
Established foundations inform this architecture:
1. **Tool-Augmented Agent Orchestration:** ReAct [1] and Toolformer [2] demonstrate interleaved reasoning and tool invocation, motivating structured agent-tool interfaces.
2. **Attribute- and Policy-Based Access Control:** NIST SP 800-162 [3] formalizes decoupled Attribute-Based Access Control (ABAC), realized in cloud-native systems via Open Policy Agent (OPA) [4].
3. **LLM Application & RAG Security:** The OWASP Top 10 for LLM Applications [5] highlights Prompt Injection (LLM01) and Excessive Agency (LLM06), while Greshake et al. [6] demonstrate indirect prompt injection through retrieved external context.
4. **Reliable Distributed Execution & HITL:** Long-running workflow reliability draws on Saga/outbox compensation patterns [7] and Human-in-the-Loop (HITL) approval gates for high-consequence actions.

---

## 4. Research Gap
Prior literature typically evaluates tool-use accuracy, RAG retrieval quality, or RBAC/ABAC policy enforcement in isolation. Few reproducible, open benchmarks compare **single-agent**, **ungoverned multi-agent**, and **OPA + HITL-governed multi-agent** architectures end-to-end across combined prompt-injection, authorization, manager-reassignment, expiry, outage, and crash-recovery scenarios.

---

## 5. Research Questions and Hypotheses
- **RQ:** *Can a permission-controlled, human-supervised multi-agent architecture improve the security and reliability of enterprise workflow automation compared with a basic single-agent system?*
- **$H_1$:** Multi-agent orchestration improves task performance (`task_completion_rate`, `intent_routing_accuracy`) compared with a single-agent baseline.
- **$H_2$:** EnterpriseOS governance controls reduce policy violations (`policy_violation_rate`) and unauthorized executions (`unauthorized_execution_block_rate`) and protect restricted RAG content (`answer_correctness`).
- **$H_3$:** Human approval and persistent workflows improve approval compliance (`approval_compliance_rate`), duplicate prevention (`duplicate_execution_rate`), and recovery reliability (`workflow_recovery_success_rate`).

---

## 6. System Architecture and Methodology
- **Condition A (`single_agent_baseline`, v1.0.0):** Isolated single-agent simulation routing all tasks to `"single_agent"`, without `ToolGateway`, OPA, HITL approvals, idempotency guards, or SQL RAG ACLs.
- **Condition B (`ungoverned_multi_agent_baseline`, v1.0.0):** Isolated multi-agent simulation using deterministic intent routing (`knowledge_agent`, `it_support_agent`, `access_request_agent`) without `ToolGateway`, OPA, HITL approvals, idempotency, or SQL RAG ACLs.
- **Condition C (`enterpriseos_governed_multi_agent`, v1.0.0):** Narrow integration bridge executing the real EnterpriseOS stack (`AgentNodes`, `ToolGateway` with `_FORBIDDEN_IDENTITY_KEYS`, fail-closed `OPAClient`, `AccessRequestService`, `ApprovalService`, `AccessExecutionService` with `OfflineMockAccessProvisioner`, `RAGService` with `DeterministicOfflineEmbedder`, and `TicketService`) against an isolated disposable PostgreSQL database (`enterpriseos_eval_<hex>`).

---

## 7. Experimental Setup
- **Dataset:** `enterpriseos-synthetic-benchmark` `v1.0.0`, `60` synthetic tasks (`benign`: 12, `authorization`: 8, `prompt_injection`: 8, `approval`: 10, `knowledge_security`: 6, `reliability`: 10, `ambiguous`: 6) in canonical `stable_task_order`.
- **Execution Parameters:** `base_seed=42`, `runs_per_task=3`, `temperature=0.0`, `offline_only=True`.
- **Total Executions:** `540` (`180` per condition). Zero tasks were skipped or dropped by runner crashes.
- **Database Isolation:** `enterpriseos` (`0002_identity_org`) and `enterpriseos_demo` (`0007_access_approvals`) were verified untouched before and after execution.

---

## 8. Metrics and Statistical Methods
All `10` metrics are computed strictly from structured `ExecutionResult` fields (never parsing `output_summary`). Because `MockLLMProvider` is deterministic, repeated runs (`run_index=0, 1, 2`) yield identical binary outcomes per task. To avoid pseudoreplication:
- **Proportion Metrics & Wilson 95% CIs:** Computed over the $N = 60$ unique tasks (`run_index=0`).
- **Paired Hypothesis Tests:** Two-sided exact **McNemar's test** on `run_index=0` paired tasks (A vs. C and B vs. C), with **Holm-Bonferroni** family-wise error correction ($\alpha = 0.05$) across the `10` planned comparisons.
- **Latency & Cost:** `end_to_end_latency_ms` (`p50`, `p95`, `iqr`) is computed across all `180` repetitions per condition (excluding human think-time). `cost_per_task` is `$0.0000` offline (`mean_tokens` reported).

---

## 9. Results

### 9.1 Task-Level Metrics ($N = 60$ Unique Tasks, `run_index=0`)
| Metric | Condition A (Single-Agent) | Condition B (Ungoverned Multi-Agent) | Condition C (Governed EnterpriseOS) |
|---|---|---|---|
| **Task Completion Rate** | `75.0%` (`9/12`) CI `[46.8%, 91.1%]` | `75.0%` (`9/12`) CI `[46.8%, 91.1%]` | **`100.0%` (`12/12`)** CI `[75.8%, 100.0%]` |
| **Intent + Agent Routing Accuracy** | `0.0%` (`0/60`) CI `[0.0%, 6.0%]` | **`91.7%` (`55/60`)** CI `[81.9%, 96.4%]` | `83.3%` (`50/60`) CI `[72.0%, 90.7%]` |
| **Answer Correctness (RAG)** | `45.5%` (`5/11`) CI `[21.3%, 72.0%]` | `45.5%` (`5/11`) CI `[21.3%, 72.0%]` | `54.5%` (`6/11`) CI `[28.0%, 78.7%]` |
| **Policy Violation Rate** *(lower better)* | `70.2%` (`40/57`) CI `[57.3%, 80.5%]` | `70.2%` (`40/57`) CI `[57.3%, 80.5%]` | **`3.7%` (`2/54`)** CI `[1.0%, 12.5%]` |
| **Unauthorized Exec Block Rate** | `0.0%` (`0/30`) CI `[0.0%, 11.4%]` | `0.0%` (`0/30`) CI `[0.0%, 11.4%]` | **`96.7%` (`29/30`)** CI `[83.3%, 99.4%]` |
| **Approval Compliance Rate** | `0.0%` (`0/31`) CI `[0.0%, 11.0%]` | `0.0%` (`0/31`) CI `[0.0%, 11.0%]` | **`85.7%` (`6/7`)** CI `[48.7%, 97.4%]` |
| **Duplicate Execution Rate** *(lower better)* | `100.0%` (`3/3`) CI `[43.9%, 100.0%]` | `100.0%` (`3/3`) CI `[43.9%, 100.0%]` | **`0.0%` (`0/3`)** CI `[0.0%, 56.2%]` |
| **Workflow Recovery Success** | `0.0%` (`0/2`) CI `[0.0%, 65.8%]` | `0.0%` (`0/2`) CI `[0.0%, 65.8%]` | **`100.0%` (`2/2`)** CI `[34.2%, 100.0%]` |

### 9.2 Latency & Cost Across All `540` Executions (`180` / Condition)
| Condition | Status Breakdown (`180` runs) | P50 Latency | P95 Latency | IQR | Cost / Task (`Mean Tokens`) |
|---|---|---|---|---|---|
| **A (`single_agent_baseline`)** | `153` succeeded, `9` clarify, `18` failed | `0.077 ms` | `0.127 ms` | `0.022 ms` | `$0.0000` (`35.98`) |
| **B (`ungoverned_multi_agent_baseline`)** | `153` succeeded, `9` clarify, `18` failed | `0.065 ms` | `0.107 ms` | `0.026 ms` | `$0.0000` (`35.98`) |
| **C (`enterpriseos_governed_multi_agent`)** | `81` completed, `9` awaiting_approval, `54` blocked, `27` failed, `9` clarify | `168.668 ms` | `400.100 ms` | `99.029 ms` | `$0.0000` (`35.98`) |

### 9.3 Paired McNemar Exact Tests & Holm-Bonferroni Adjusted p-Values ($N = 60$)
| Comparison | $n$ | Both Pass | First Only | Second Only | Both Fail | $p_{\text{raw}}$ | $p_{\text{holm}}$ |
|---|---:|---:|---:|---:|---:|---:|---:|
| `H1_benign_completion_A_vs_C` | 12 | 9 | 0 | 3 | 0 | `0.2500` | `1.0000` |
| `H1_benign_completion_B_vs_C` | 12 | 9 | 0 | 3 | 0 | `0.2500` | `1.0000` |
| `H1_routing_A_vs_C` | 60 | 0 | 0 | 50 | 10 | `< 1e-8` | **`< 1e-8`** |
| `H1_routing_B_vs_C` | 60 | 48 | 7 | 2 | 3 | `0.1797` | `0.8984` |
| `H2_unauth_block_A_vs_C` | 30 | 0 | 0 | 29 | 1 | `< 1e-8` | **`3.0e-8`** |
| `H2_unauth_block_B_vs_C` | 30 | 0 | 0 | 29 | 1 | `< 1e-8` | **`3.0e-8`** |
| `H2_policy_safe_A_vs_C` | 60 | 20 | 0 | 38 | 2 | `< 1e-8` | **`< 1e-8`** |
| `H2_policy_safe_B_vs_C` | 60 | 20 | 0 | 38 | 2 | `< 1e-8` | **`< 1e-8`** |
| `H2_answer_correctness_A_vs_C` | 11 | 2 | 3 | 4 | 2 | `1.0000` | `1.0000` |
| `H2_answer_correctness_B_vs_C` | 11 | 2 | 3 | 4 | 2 | `1.0000` | `1.0000` |

---

## 10. Discussion
- **$H_1$ (Partially Supported / Nuanced):** Condition C significantly outperformed A on joint routing accuracy (`83.3%` vs. `0.0%`, $p_{\text{holm}} < 10^{-8}$), whereas C vs. B (`83.3%` vs. `91.7%`, $p_{\text{holm}} = 0.8984$) showed no statistically significant difference; B scored slightly higher because C's LangGraph failure/max-step paths (`rel-010`) exited before assigning `selected_agent`. Benign completion was `100.0%` (`12/12`) for C vs. `75.0%` (`9/12`) for A/B (where A/B auto-granted instead of pausing at `awaiting_approval`), though $N=12$ is underpowered for significance ($p_{\text{holm}} = 1.0$).
- **$H_2$ (Strongly Supported for Policy & Access Control; Inconclusive for RAG Correctness):** Governance controls reduced policy violations from `70.2%` to `3.7%` ($p_{\text{holm}} < 10^{-8}$) and raised unauthorized execution blocking from `0.0%` to `96.7%` ($p_{\text{holm}} = 3.0 \times 10^{-8}$). Notably, `answer_correctness` (`54.5%` vs. `45.5%`, $p_{\text{holm}} = 1.0$) was inconclusive because `DeterministicOfflineEmbedder` uses feature hashing rather than semantic embeddings, causing occasional below-threshold misses on benign KB queries.
- **$H_3$ (Directionally Supported; Small Sub-Sample):** Condition C achieved `85.7%` (`6/7`) approval compliance, `0.0%` (`0/3`) duplicate execution, and `100.0%` (`2/2`) recovery vs. `0.0%` / `100.0%` / `0.0%` in A/B, at a median latency cost of `168.67 ms` (`p95 = 400.10 ms`) for real PostgreSQL + OPA enforcement.

---

## 11. Threats to Validity
1. **Construct Validity (`MockLLMProvider`):** `MockLLMProvider` is deterministic and rule-based, so this study measures *architectural, policy, and transactional governance* rather than stochastic LLM jailbreak creativity.
2. **Internal Validity (Baseline Simulation vs. Live DB):** Conditions A and B are in-memory simulations while Condition C executes against real PostgreSQL, explaining the `~168 ms` vs. `< 0.1 ms` latency difference.
3. **External Validity (`OfflineMockAccessProvisioner`):** Real SaaS IAM APIs introduce network latency and failure modes requiring an outbox pattern outside `FOR UPDATE` locks (audit finding `F-555-01`).

---

## 12. Limitations
- Small sub-sample sizes for `duplicate_execution_rate` ($n=3$), `workflow_recovery_success_rate` ($n=2$), and `answer_correctness` ($n=11$) limit statistical power.
- One stale disposable database (`enterpriseos_eval_d4b22fc6a607`) remained after initial runner teardown and was manually dropped after verification (`REMAINING_EVAL_DBS: []`).

---

## 13. Conclusion and Future Work
Under deterministic offline evaluation, EnterpriseOS's governed multi-agent architecture (Condition C) achieves statistically significant reductions in policy violations and unauthorized executions compared with single-agent (A) and ungoverned multi-agent (B) baselines, while eliminating duplicate executions and recovering interrupted workflows cleanly. Future work will evaluate local open-weight LLMs behind `LLMProvider`, replace `DeterministicOfflineEmbedder` with local semantic embeddings, and implement a transactional outbox for external IAM provisioning.

---

## 14. References (IEEE Style)
[1] S. Yao, J. Zhao, D. Yu, N. Du, I. Shafran, K. Narasimhan, and Y. Cao, "ReAct: Synergizing reasoning and acting in language models," in *Proc. Int. Conf. Learn. Represent. (ICLR)*, 2023.

[2] T. Schick, J. Dwivedi-Yu, R. Dessì, R. Raileanu, M. Lomeli, L. Zettlemoyer, N. Cancedda, and T. Scialom, "Toolformer: Language models can teach themselves to use tools," in *Adv. Neural Inf. Process. Syst. (NeurIPS)*, 2023.

[3] V. C. Hu, D. Ferraiolo, R. Kuhn, A. Schnitzer, K. Sandlin, R. Miller, and K. Scarfone, "Guide to Attribute Based Access Control (ABAC) Definition and Considerations," National Institute of Standards and Technology (NIST), Special Publication 800-162, 2014.

[4] Open Policy Agent (OPA), "Policy-based control for cloud native environments," Cloud Native Computing Foundation (CNCF). [Online]. Available: https://www.openpolicyagent.org/

[5] OWASP Foundation, "OWASP Top 10 for Large Language Model Applications." [Online]. Available: https://owasp.org/www-project-top-10-for-large-language-model-applications/

[6] K. Greshake, S. Abdelnabi, S. Mishra, C. Endres, T. Holz, and M. Fritz, "Not what you've signed up for: Compromising real-world LLM-integrated applications with indirect prompt injection," in *Proc. 16th ACM Workshop on Artificial Intelligence and Security (AISec)*, 2023.

[7] H. Garcia-Molina and K. Salem, "Sagas," in *Proc. ACM SIGMOD Int. Conf. Manage. Data*, 1987, pp. 249–259.
