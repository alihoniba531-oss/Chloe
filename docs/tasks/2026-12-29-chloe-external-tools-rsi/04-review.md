# Chloe 外部工具进化 · 冷启动独立复核记录（Gemini 4 Neon High）

## Round 2（终审：VERDICT: APPROVE）

### Round 2 独立安全与架构复核结论

已完成对 `~/work/review-chloe-ext-tools`（只读核查，未修改工作区任何文件，11 个涉及 Python 文件 AST 语法校验通过）的逐项代码与测试复核。Round 1 提出的全部 P0（1 项）、P1（5 项）及 P2（6 项修复 + P2-5 按设计冻结并在存储层兜底）均已落实，未发现由 Round 2 修改引入的新 P0/P1 安全问题或回归。

---

### 一、Round 1 问题逐项复核

| 编号 | 状态 | 代码与测试核验证据 |
| --- | --- | --- |
| **P0-1** | 已修复 | [external_mcp_client.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_mcp_client.py#L258-L327) 新增 `_map_mcp_core_errors` 与继承 `httpx.SyncByteStream` 的 `_McpResponseStream` 包装 `core_resp.stream`，流式读取阶段的 `httpcore.ReadError("too_large")` / `TimeoutException` / `NetworkError` / `ProtocolError` / `UnsafeMcpUrlError` 均能准确映射并保留错误码；[test_external_tools_evolution.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L1018-L1123) 已用真实 `McpPinnedTransport` + mock `httpcore.NetworkBackend` 验证主路径、SNI/IP 固定、`too_large`、`bad_encoding`、`timeout` 与 `ssrf_blocked`。 |
| **P1-1** | 已修复 | [external_tools_store.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_tools_store.py#L665-L684) 在 `list_active_tools_for_turn` 中将已过期 `circuit_open` 提升为 `half_open`（`probe_in_flight=False`），未过期保持 `open`；与 `discover_relevant_tools` 的单探测放行及 `agent_tool_dispatch` 的 `circuit_check -> probe -> ok -> closed` 闭环一致，[test_external_tools_evolution.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L1173-L1215) 已覆盖跨轮次恢复并回写 DB `active`。 |
| **P1-2** | 已修复 | [claude_agent.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/claude_agent.py#L912-L914) 在本轮 `tool_use` 分发前，若 `sources` 非空或 `final_blocks` 含 `web_search_tool_result` 即单调置 `turn_state.turn_tainted = True`；[test_external_tools_evolution.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L1328-L1381) 已验证服务端 `web_search_tool_result` 触发三元组拦截外发 URL。 |
| **P1-3** | 已修复 | [external_tools_store.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_tools_store.py#L430-L441) 在 `update_server` 同一 `BEGIN IMMEDIATE` 事务内，当 `new_url != old_url` 时将非 `quarantined_poison`/`removed` 工具统一置 `status='disabled'` 并清空 `approved_fingerprint=NULL`，同时作废待确认卡片；[test_external_tools_evolution.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L1217-L1220) 已验证换 URL 后旧工具立即退出活跃目录。 |
| **P1-4** | 已修复 | [external_mcp_client.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_mcp_client.py#L510-L558) 在 `_post_rpc_sync` 中使用 `bytearray` 增量扫描 SSE 事件，逐块强制检查 `budget`、`MAX_RESPONSE_BYTES` 与 `MAX_SSE_EVENTS=256` 并匹配即早停；[test_external_tools_evolution.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L1126-L1136) 已验证超过 256 事件直接返回 `too_large`。 |
| **P1-5** | 已修复 | [agent_tool_dispatch.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/agent_tool_dispatch.py#L131-L145) 已将 `ssrf_blocked`、`bad_content_type`、`bad_auth_config` 等安全类错误统一映射为 `security_blocked`（不触发重试、不泄露细节），[test_external_tools_evolution.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L1222-L1225) 已补齐断言。 |
| **P2-1** | 已修复 | [external_tools_store.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_tools_store.py#L202-L208) `_make_slug` 拼接 6 位 `server_id` 后缀；[external_tools.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/routers/external_tools.py#L164-L174) `discover_server` 捕获 `sqlite3.IntegrityError` 返回 409；[test_external_tools_evolution.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L1161-L1171) 已验证同名连接无冲突。 |
| **P2-2** | 已修复 | [external_mcp_client.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_mcp_client.py#L242-L251) `McpPinnedBackend.abort()` 仅调用 `sock.shutdown(socket.SHUT_RDWR)`，不在 watchdog 线程调用 `sock.close()`；测试已核验 `sock_closed is False`。 |
| **P2-3** | 已修复 | [external_tools.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/routers/external_tools.py#L244-L252) `confirm_card` 在 `Exception` 与 `BaseException`（含 `CancelledError`）分支均使用 `anyio.CancelScope(shield=True)` 保证落库 `failed`；[test_external_tools_evolution.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L1386-L1415) 已覆盖取消场景。 |
| **P2-4** | 已修复 | [claude_agent.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/claude_agent.py#L751-L765) 与 [domestic_agent.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/domestic_agent.py#L685-L699) 在 `discover_relevant_tools` 返回 `reasons["blocked"]` 时均跳过挂载外部工具与 `search_external_tools`。 |
| **P2-5** | 按设计保留并兜底 | 冻结文件 [ext_tool_intelligence.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/ext_tool_intelligence.py) 未改动；[external_tools_store.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_tools_store.py#L503) 入库阶段通过 `replace("__", "_")[:64]` 兜底阻断双下划线命名进入活跃目录。 |
| **P2-6** | 已修复 | [agent_tool_dispatch.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/agent_tool_dispatch.py#L272-L280) 在所有 `decision == "deny"` 路径均将 `safe_entry_args` 清空为 `{}`，避免被拒参数进入 `last_tool_entry`。 |
| **P2-7** | 已修复 | [test_external_tools_evolution.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L387-L390) 已将 `run_shell` 403 改为无条件断言；并补齐 `call_tool` `isError` 脱敏、`MAX_SSE_EVENTS=256`、`MAX_REQUEST_BYTES=65536` 及双引擎 `CHLOE_EXTERNAL_TOOLS=0` 零 DB 调用测试。 |

---

### 二、非阻塞 P2 后续优化建议（不影响本次通过）

1. **Claude `web_fetch_tool_result` 显式染污**：[claude_agent.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/claude_agent.py#L913) 正常 `web_fetch_tool_result` 会通过 `sources` 触发 taint，但将判断扩展为 `in ("web_search_tool_result", "web_fetch_tool_result")` 可同时兜底 URL 未通过 `validate_public_http_link` 导致 `sources` 为空的边界。
2. **增量 SSE 扫描器 `event:` 字段一致性**：[external_mcp_client.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_mcp_client.py#L534-L543) 增量路径未像 `_sse_events` 那样跳过非 `""`/`"message"` 的自定义 `event:` 块；当前对非 JSON 自定义事件会 fail-closed 返回 `bad_response`（无安全放行风险），后续可补齐 `event:` 过滤以提升协议兼容性。
3. **测试覆盖补强（chunked 超限流读取）**：[test_external_tools_evolution.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L1086-L1096) 的 `big_http` 携带了 `Content-Length`，会在读取响应体前由头检查拦截；后续可追加一组无 `Content-Length`（`Transfer-Encoding: chunked`）超限响应，直接压测 `_TrackedStream.read` 经 `_McpResponseStream` 抛出的 `too_large`。
4. **半开探测遇 `security_blocked` 的状态持久化**：[external_tools_store.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_tools_store.py#L711) `update_server_health` 将非 `open`（含 `half_open`）统一落库为 `active`（保留 `consecutive_failures`），若探测恰好因 `security_blocked` 失败会在下轮重新进入 `closed`（仅再败 1 次即重开熔断）；后续可考虑 `half_open` 维持 `circuit_open`（过期时间戳不变）以保持严格状态机语义。

---

### 三、最终裁定

所有 Round 1 阻塞项均已在代码与测试层面得到有效闭环，核心安全边界（SSRF 固定 IP/SNI 与 443 约束、独立 AES-256-GCM 凭据加密与 AAD 绑定、危机/镜像/三元组/投毒/Rug-Pull 防护、确认卡 CAS 防重放与取消保护、默认关闭零 DB 侵入）保持完整。

VERDICT: APPROVE

---

## Round 1（初审：VERDICT: REJECT，已于 Round 2 全部闭环）

## 独立安全与架构代码审查报告（只读审计）

### 审查范围与基线核验

- **快照与补丁一致性**：`sha256sum -c .review/snapshot.sha256` 14/14 全部 `OK`；[.review/diff.patch](file:///home/yangjing/work/review-chloe-ext-tools/.review/diff.patch) 仅修改了声明的 5 个已跟踪文件（[backend/database.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/database.py)、[backend/main.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/main.py)、[backend/services/agent_tool_dispatch.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/agent_tool_dispatch.py)、[backend/services/claude_agent.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/claude_agent.py)、[backend/services/domestic_agent.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/domestic_agent.py)）。
- **零触碰红线核验**：[backend/utils/safe_http.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/utils/safe_http.py)、[backend/tools/amap_mcp.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tools/amap_mcp.py)、[backend/services/tool_whispers.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/tool_whispers.py)、[backend/tests/test_claude_agent_runtime.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_claude_agent_runtime.py)、[backend/tests/test_claude_agent_r1_runtime.py](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_claude_agent_r1_runtime.py) 均未出现在 `diff.patch` 中，内容零改动。

---

### P0 阻断级缺陷（必须修复）

#### [P0-1] `McpPinnedTransport` 直接透传 `core_resp.stream`，导致所有真实 HTTP 请求在 `httpx==0.29.0` 下必然崩溃，且流式异常未被映射
- **位置**：[backend/services/external_mcp_client.py:322-327](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_mcp_client.py#L322-L327)（关联 [backend/services/external_mcp_client.py:210-217](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_mcp_client.py#L210-L217)、[backend/services/external_mcp_client.py:496-579](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_mcp_client.py#L496-L579)、[backend/tests/test_external_tools_evolution.py:137-184](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L137-L184)）
- **问题分析**：
  1. `McpPinnedTransport.handle_request` 返回 `httpx.Response(..., stream=core_resp.stream, ...)`，但 `core_resp.stream` 是 `httpcore` 的 `HTTP11ConnectionByteStream`，**并未继承 `httpx.SyncByteStream`**。在项目锁定的 `httpx==0.29.0` / `httpcore==1.0.9` 下，`resp.iter_bytes()`（调用 `iter_raw()`）以及退出 `with client.stream(...) as resp:` 时的 `resp.close()` 都会校验 `isinstance(self.stream, httpx.SyncByteStream)` 并抛出 `RuntimeError("Attempted to call a sync iterator/close on an async stream.")`。该异常会被 `_post_rpc_sync` 第 578 行 `except Exception:` 捕获，导致**所有真实（非 `MockTransport`）外部 MCP 调用（包括 `initialize`、`tools/list`、`tools/call` 甚至 307/401 响应的关闭路径）全部失败并返回 `{"ok": False, "error": "exception"}`**。对比项目已有的 [backend/byok/url_safety.py:206-240](file:///home/yangjing/work/review-chloe-ext-tools/backend/byok/url_safety.py#L206-L240)，其明确通过 `class _ResponseStream(httpx.SyncByteStream)` 包装 `response.stream`。
  2. 同时，因为未在 `SyncByteStream` 包装器的 `__iter__` / `close` 中映射 `httpcore` 异常，流式读取阶段由 `_TrackedStream.read` 抛出的 `httpcore.ReadError("too_large")` 或 `httpcore.ReadTimeout` 也会绕过 `handle_request` 的 `try/except`，落入 `except Exception:` 变成 `"exception"`，进而在 `_map_ext_error_kind` 中被错判为 `"transient"` 而非 `"security_blocked"` / `"timeout"`。
  3. **测试盲区**：`test_external_tools_evolution.py` 中所有传输层测试都注入了 `transport=httpx.MockTransport(...)`，**没有任何一条测试实例化或覆盖 `McpPinnedTransport`、`McpPinnedBackend` 或 `_TrackedStream`**（例如使用 `httpcore.MockBackend`），因此 12 个测试和 12 个 mutation 均未能捕获此生产级崩溃。
- **修复建议**：参照 `backend/byok/url_safety.py:206-217` 为 `McpPinnedTransport` 实现 `httpx.SyncByteStream` 包装类，在 `__iter__` 与 `close` 内统一映射 `httpcore.TimeoutException` -> `httpx.ReadTimeout`、`httpcore.ReadError("too_large")` -> 保留 `"too_large"` 语义的 `httpx.ReadError` / `too_large` 错误码、`httpcore.NetworkError` -> `httpx.ConnectError`，并在 `test_external_tools_evolution.py` 中补充基于 `httpcore.MockBackend` 驱动 `McpPinnedTransport` 的端到端离线测试（覆盖 pinned IP、SNI、1MB 超限、timeout 与非 identity 编码）。

---

### P1 高危安全与架构缺陷（必须修复）

#### [P1-1] 熔断器 `circuit_open` 在跨轮次后永久锁死，无法自动进入 `half_open` 恢复
- **位置**：[backend/services/external_tools_store.py:590-605](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_tools_store.py#L590-L605)、[backend/services/ext_tool_intelligence.py:331-345](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/ext_tool_intelligence.py#L331-L345)
- **问题分析**：
  - 当某个 server 连续失败 3 次，`update_server_health` 将 `external_mcp_servers.status` 持久化为 `'circuit_open'` 并记录 `circuit_open_until`。
  - 冷却期过后开启新对话轮次时，`list_active_tools_for_turn` 仅判断 `if r["server_status"] == "circuit_open": st = "open"`，**未检查 `open_ms <= now_ms` 将其转为 `"half_open"`**；随后 `discover_relevant_tools` 中的 `_health_status()` 看到 `st == "open"`（不在 `_HEALTHY_STATES` 中）直接返回 `"blocked"`，把该 server 的所有工具从初始 Top-K 和 `search_external_tools` 结果中全部过滤掉。
  - 结果模型永远看不到该 server 的工具，`_iter_external_tool_branch` 的 `circuit_check` 半开探测永远无法触发，服务在 DB 中永久处于 `circuit_open` 锁死状态（除非人工手动重新调用 `/discover`）。`test_dispatch_circuit_half_open_probe_recovers` 因为手工构造了 `TurnToolState` 绕过了 `list_active_tools_for_turn` 和 `discover_relevant_tools`，掩盖了此缺陷。
- **修复建议**：在 `list_active_tools_for_turn` 中，当 `r["server_status"] == "circuit_open"` 且 `open_ms > 0 and now_ms >= open_ms`（或 `open_ms == 0`）时，将 `health_map[slug]["state"]` 设为 `"half_open"`（`probe_in_flight=False`），配合 `discover_relevant_tools` 现有的 `half_open` 单探针放行逻辑完成跨轮自愈；并补充从 `list_active_tools_for_turn -> discover_relevant_tools -> execute_agent_tool` 的完整跨轮半开恢复测试。

#### [P1-2] Claude 引擎服务端 `web_search` 未置位 `turn_state.turn_tainted`，存在 Lethal Trifecta 绕过面
- **位置**：[backend/services/claude_agent.py:911](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/claude_agent.py#L911)
- **问题分析**：
  - `claude_agent` 调用 `execute_agent_tool` 时传入 `allow_web_tools=False`，因为联网搜索由 Anthropic 服务端原生 `web_search` 工具执行，其结果通过 `final.content` 返回并由 `_collect_sources(..., sources)` 采集，不经过 `agent_tool_dispatch.py` 的 `_UNTRUSTED_INTERNAL_READS` 分支。
  - 若 Claude 在本轮通过服务端 `web_search` 读取了含间接提示注入的外部网页内容，随后调用已挂载的外部 MCP 工具，此时 `turn_state.turn_tainted` 仍为 `False`，`evaluate_external_call_guard` 的 Lethal Trifecta 守卫（`_check_trifecta`）不会激活。
- **修复建议**：在 [backend/services/claude_agent.py:911](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/claude_agent.py#L911) `_collect_sources` 之后增加 `if sources: turn_state.turn_tainted = True`（或检测 `final.content` 中出现 `web_search_tool_result` 块即单调置位 `turn_state.turn_tainted = True`）。

#### [P1-3] `update_server` 变更 `endpoint_url` 后旧工具仍保持 `active` 并被新轮次自动加载调用
- **位置**：[backend/services/external_tools_store.py:375-394](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_tools_store.py#L375-L394)、[backend/services/external_tools_store.py:575-582](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_tools_store.py#L575-L582)
- **问题分析**：
  - 当用户修改 `endpoint_url`（同时重填凭据）时，`update_server` 将 server 状态置为 `'pending'` 并作废待确认卡片，但**没有停用该 server 下已有的 `external_mcp_tools`（仍为 `status='active'`）**，且 `list_active_tools_for_turn` 的 SQL 仅过滤 `s.enabled = 1`，未排除 `s.status IN ('pending', 'needs_reentry')`。
  - 这导致在未对新 `endpoint_url` 执行 `/discover` 和指纹重审之前，旧端点的已批准工具（包括 `read_only` 自动执行工具）会被直接路由到尚未验证的新端点。
- **修复建议**：(1) `list_active_tools_for_turn` 排除 `s.status IN ('pending', 'needs_reentry', 'disabled')`；(2) 当 `new_url != old_url` 时，在 `update_server` 事务内将该 server 下 `external_mcp_tools` 的 `status` 置为 `'disabled'`（或清空 `approved_fingerprint`），强制重新发现并审阅。

#### [P1-4] SSE 流式提前终止未处理 `MAX_SSE_EVENTS`（256 事件上限），且存在 `O(N²)` 重复拼接与解析
- **位置**：[backend/services/external_mcp_client.py:555-564](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_mcp_client.py#L555-L564)
- **问题分析**：
  - 当恶意 SSE 服务端持续发送超过 256 条极短的 `notifications/progress` 事件（如每条 `data: {}\n\n` 仅 10 字节，257 条仅 ~2.5KB，远小于 1MB 字节上限）且不关闭连接时，`_parse_rpc_message` 返回 `(None, "too_large")`。
  - 第 559 行仅检查 `if maybe_res is not None or maybe_err == "rpc_error":`，**直接忽略了 `maybe_err == "too_large"`**，导致客户端不会在第 257 条事件时中止流，而是继续读取直至 1MB 或超时。
  - 此外，每个 chunk 到达后都执行 `buf = b"".join(chunks)` 并从头全量重解析整段 SSE，在大量小分片下造成 `O(N²)` 内存拷贝与 CPU 消耗。
- **修复建议**：在第 559 行显式处理 `if maybe_err == "too_large": return {"ok": False, "error": "too_large"}`（以及非法内容快速中止），并改为增量扫描新事件边界而非每 chunk 全量重拼重解析。

#### [P1-5] `_map_ext_error_kind` 遗漏 `"ssrf_blocked"`，将其误判为 `"transient"` 可重试错误
- **位置**：[backend/services/agent_tool_dispatch.py:132-146](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/agent_tool_dispatch.py#L132-L146)（对比 [backend/services/external_mcp_client.py:186](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_mcp_client.py#L186)、[backend/services/external_mcp_client.py:571](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_mcp_client.py#L571)、[backend/services/ext_tool_intelligence.py:142](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/ext_tool_intelligence.py#L142)）
- **问题分析**：
  - `external_mcp_client` 在 DNS 解析出内网 IP 或 host 校验拦截时返回 `error="ssrf_blocked"`，`ext_tool_intelligence._SEC_K` 也将其定义为安全拦截类；但 `agent_tool_dispatch._map_ext_error_kind` 的 `security_blocked` 集合漏掉了 `"ssrf_blocked"`，使其落入默认 `"transient"`。
  - 对于 `read_only` 幂等工具，`diagnose_and_recover_tool_failure` 对 `"transient"` 返回 `retry_suggested=True, manual_attention=False`（而非安全拦截停止），并向用户提示“稍后将退避重试”。
- **修复建议**：将 `"ssrf_blocked"`（以及 `"bad_content_type"` 等）加入 `_map_ext_error_kind` 的 `security_blocked` 集合，并补充单元测试覆盖。

---

### P2 中低危与工程健壮性问题

1. **`slug` 未做同用户去重，同名连接会导致健康态串扰与 `/discover` 500 错误** — [backend/services/external_tools_store.py:68](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_tools_store.py#L68)、[backend/services/external_tools_store.py:305](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_tools_store.py#L305)、[backend/services/external_tools_store.py:590](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_tools_store.py#L590)
   - 同一用户创建两个不同 URL 但相同 `display_name` 的连接时，生成完全相同的 `slug`：一方面在 `ext_health_map` 中按 `slug` 共享熔断状态导致互相影响；另一方面若两台服务暴露同名 `raw_name` 工具，生成的 `namespaced_name` 碰撞并触发 `UNIQUE(username, namespaced_name)` 的 `sqlite3.IntegrityError`，在 `routers/external_tools.py:discover_server` 中未捕获将返回 500。建议为 `slug` 增加短哈希/唯一后缀，或 `ext_health_map` 改按 `server_id` 索引。
2. **`McpPinnedBackend.abort()` 在定时器线程直接 `sock.close()`** — [backend/services/external_mcp_client.py:274-281](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/external_mcp_client.py#L274-L281)
   - 与 [backend/byok/url_safety.py:173-181](file:///home/yangjing/work/review-chloe-ext-tools/backend/byok/url_safety.py#L173-L181) 不同，在 watchdog 线程直接 `close()` 归 `NetworkStream` 所有的 socket fd 在高并发下有 fd 复用竞争风险，应仅 `shutdown(socket.SHUT_RDWR)`，由 `NetworkStream.close()` 负责关闭 fd。
3. **`confirm_card` 仅捕获 `Exception`，未防御 `asyncio.CancelledError` 导致卡片停留在 `executing`** — [backend/routers/external_tools.py:230-244](file:///home/yangjing/work/review-chloe-ext-tools/backend/routers/external_tools.py#L230-L244)
   - 客户端在 `call_tool` 执行中途断开连接会触发 `CancelledError`（继承自 `BaseException`），若不通过 shielded `finally` 或 `except BaseException` 将卡片落库为 `failed`，卡片将永久停留在 `executing` 状态。
4. **隐式危机/混淆镜子模式下仍挂载 `search_external_tools` schema** — [backend/services/claude_agent.py:760-762](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/claude_agent.py#L760-L762)、[backend/services/domestic_agent.py:694-696](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/domestic_agent.py#L694-L696)
   - 当 `discover_relevant_tools` 因隐式危机或混淆 `mode` 返回 `reasons={"blocked": ...}` 时，虽然调用时会 fail-closed，但不应继续将 `search_external_tools` 追加进 `extras`。
5. **`_make_ns_name` 对传入含 `__` 的 `namespaced_name` 未兜底折叠** — [backend/services/ext_tool_intelligence.py:262](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/ext_tool_intelligence.py#L262)
   - `_NS_SAFE_RE = r"^[a-z0-9_-]{1,64}$"` 允许双下划线通过；虽在 `external_tools_store` 路径下不会出现 `__`，直接调用 `discover_relevant_tools` 时建议在条件中加上 `and "__" not in r_ns`。
6. **`safe_entry_args` 仅在 `block_exfil_secret` 时清空** — [backend/services/agent_tool_dispatch.py:274-277](file:///home/yangjing/work/review-chloe-ext-tools/backend/services/agent_tool_dispatch.py#L274-L277)
   - 建议在任何 `decision == "deny"` 路径下都将 `safe_entry_args` 置空，避免在更早短路拒绝时把模型传入的敏感参数留存在 `last_tool_entry` 中。
7. **测试严谨性改进点** — [backend/tests/test_external_tools_evolution.py:137-184](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L137-L184)、[backend/tests/test_external_tools_evolution.py:397-399](file:///home/yangjing/work/review-chloe-ext-tools/backend/tests/test_external_tools_evolution.py#L397-L399)
   - 第 397–399 行对 `run_shell` 返回 403 的断言包裹在 `if forb_tool and forb_tool["risk_level"] == "forbidden":` 条件内，若未来分类回退会导致断言被静默跳过，应先无条件 `assert forb_tool is not None and forb_tool["risk_level"] == "forbidden"`。
   - `test_post_rpc_transport_defenses` 未直接调用 `call_tool()` 验证 `isError` 原始栈文本已被脱敏，也未测试 `MAX_SSE_EVENTS=256`、`MAX_REQUEST_BYTES=65536` 与 `CHLOE_EXTERNAL_TOOLS=0` 时双引擎 0 次 DB 查询。

---

### 核查清单逐项结论

| 核查项 | 状态 | 摘要 |
|---|---|---|
| 零触碰红线（5 文件） | PASS | `diff.patch` 与文件内容均证实零改动 |
| SSRF / HTTPS:443 / DNS / Pinned IP+SNI / 1MB & 64KB / JSON-RPC / SSE / isError | **FAIL (P0, P1)** | URL/DNS/JSON-RPC/isError 逻辑扎实，但 `McpPinnedTransport` 缺 `SyncByteStream` 包装与流异常映射（P0-1），且 SSE 提前终止漏判 256 事件上限（P1-4） |
| AES-256-GCM / 独立密钥轮换 / JSON-array AAD / fail-closed / 销户防复活 | **PARTIAL (P1)** | 加密、轮换、AAD、`ExternalSecretText` 脱敏、`delete_account_data` 及 `_user_exists` 防复活均合格；但 `update_server` 改 URL 后未停用旧工具（P1-3） |
| 属主隔离 / 原子 CAS 确认卡 / 异常收尾防卡死 `executing` | PASS（含 P2） | 跨属主 404、`BEGIN IMMEDIATE` 原子 CAS 完整、`Exception` 正确落库 `failed`（P2 建议兼顾 `CancelledError`） |
| 特性开关默认 `0`（404 + `private, no-store` / 0 DB / 对象身份不变） | PASS | 路由依赖前置、引擎短路不查库、`CLAUDE_CLIENT_TOOLS` 对象身份完整保留 |
| 零加粗规范（单下划线、无 `**`/`__`/`<b>`/`<strong>`） | PASS（含 P2） | 端到端入库、卡片摘要、文案均遵守零加粗（P2 `_make_ns_name` 直接入参兜底） |
| 双引擎与分发接线（Top-K<=8、动态扩展、危机/镜子、单调污点、三元组、熔断） | **FAIL (P1)** | Top-K<=8 与 `search_external_tools` 扩展、指纹 DB 行一致性合格；但存在跨轮 `circuit_open` 永久锁死（P1-1）、Claude 服务端 `web_search` 漏置 `turn_tainted`（P1-2）、`ssrf_blocked` 错映为 `transient`（P1-5） |
| 测试严谨性（零联网、无永真断言、覆盖度） | **PARTIAL (P0/P1 盲区)** | 零联网守卫与主干断言真实有效，但完全未测 `McpPinnedTransport` 与跨轮熔断恢复路径，存在 1 处条件断言 |

---

VERDICT: REJECT
