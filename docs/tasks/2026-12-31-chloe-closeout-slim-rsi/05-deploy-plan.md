# Chloe 云端常驻部署蓝图

本文基于仓库现行单机架构（Next.js 前端 + FastAPI 单进程后端 + SQLite WAL）与现有部署资产（`docs/DEPLOYMENT.md`、`deploy/chloe-backup.*`、`scripts/start-solo.sh`），给出可落地的云端常驻部署方案，覆盖反代 TLS、SQLite 定期备份、环境变量与密钥隔离、`CHLOE_EXTERNAL_TOOLS` 灰度切换及东京区机型月成本对比估算。

## 一、目标拓扑与运行边界

生产常驻采用单机、单域名、Nginx 反代加 systemd 托管模式：

```text
Internet :443 (TLS 1.2/1.3)
    |
    v
  Nginx (反向代理 + 证书终止 + 静态路径隔离)
    |-- /           -> Next.js (127.0.0.1:3000)
    |-- /fonts/     -> Next.js (127.0.0.1:3000, 一年 immutable 缓存)
    |-- /api/*      -> FastAPI (127.0.0.1:8000/*, 去除 /api 前缀, 关闭缓冲)
    +-- /uploads/*  -> FastAPI (127.0.0.1:8000/uploads/*, 经后端鉴权)

systemd 服务单元 (专用无登录账号 chloe:chloe):
    chloe.service        -> /opt/chloe/backend/.venv/bin/python /opt/chloe/backend/run.py
    chloe-web.service    -> /usr/bin/npm run start -- -H 127.0.0.1 -p 3000
    chloe-backup.timer   -> 每日 04:00 (Asia/Shanghai) 触发 chloe-backup.service

状态与机密目录 (与只读代码目录 /opt/chloe 严格分离):
    /etc/chloe/chloe.env     -> root:chloe 0640 (仅环境变量与密钥, 不进仓库、不进备份)
    /var/lib/chloe/chloe.db  -> chloe:chloe 0600 (SQLite WAL 主库)
    /var/lib/chloe/uploads/  -> chloe:chloe 0700 (聊天与广场上传文件)
    /var/lib/chloe/studio/   -> chloe:chloe 0700 (短片工作室素材与成片)
    /var/lib/chloe/songs/    -> chloe:chloe 0700 (写歌音频, 仅经鉴权接口按 Range 输出)
    /var/backups/chloe/      -> chloe:chloe 0700 (定时备份产物, 成品文件 0600)
```

关键运行红线：

1. 后端严格保持单 worker 进程（`backend/run.py` 单实例 uvicorn），禁止启动多 worker 或多实例共享同一 SQLite 文件，否则进程内工作室调度器、写歌轮询器、限流计数器与短时 TTS 票据会产生重复调度或锁竞争。
2. 代码目录 `/opt/chloe` 与虚拟环境由 `root` 持有只写权限；systemd 单元启用 `NoNewPrivileges=true`、`PrivateTmp=true`、`ProtectSystem=strict`、`ProtectHome=true`、`RestrictSUIDSGID=true` 与 `UMask=0077`，后端仅开放 `ReadWritePaths=/var/lib/chloe`，前端仅开放 `ReadWritePaths=/opt/chloe/frontend/.next/cache`。
3. 运行时基础依赖要求：Node.js 24 LTS、Python 3.12+（CI 对齐 3.14）、SQLite 3.35+（支持 `RETURNING`）、`sqlite3` CLI、`ffmpeg`（含 `ffprobe` 与 `libmp3lame` 编码器，用于语音转码、视频去元数据、短片合成探针与写歌 ID3 标签）。
4. 云防火墙仅对公网放通 TCP 22（建议限制来源 IP 或改走 IAP 隧道）、80 与 443；3000 与 8000 端口仅绑定 `127.0.0.1`。

## 二、反代 TLS 与安全接入方案

### 1. 证书签发与自动续期

- 使用 Nginx 作为唯一公网入口，配合 Certbot（ACME HTTP-01 或 DNS-01 校验）自动签发并续期 Let's Encrypt 证书。
- 80 端口仅保留 ACME 验证路径与 301 永久跳转至 `https://$host$request_uri`，禁止在明文 HTTP 下提供登录、聊天或任何 API 访问。
- 启用 TLS 1.2 与 TLS 1.3，开启 `ssl_session_tickets off` 与合理 HSTS 策略（确认域名与证书稳定后再启用长周期 `max-age`）。
- 证书私钥由系统目录统一管理（如 `/etc/letsencrypt/live/<域名>/privkey.pem`），仅 `root` 可读，绝不提交到代码仓库或复制进应用目录。

### 2. Nginx 路由与代理头基线

- `/api/` 转发至 `http://127.0.0.1:8000/`（注意保留末尾斜杠以剥离 `/api` 前缀），显式设置 `proxy_buffering off`、`proxy_read_timeout 300s`、`proxy_send_timeout 300s`，满足大模型 SSE 流式输出、两阶段心跳及 WebSocket 升级（`Upgrade` / `Connection "upgrade"`）要求。
- 每个 `location` 入口均须同时覆盖 `proxy_set_header X-Real-IP $remote_addr` 与 `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for`、`proxy_set_header X-Forwarded-Proto $scheme`，并在后端环境文件中配置 `CHLOE_TRUSTED_PROXIES=127.0.0.1`（或实际反代内网地址），防止客户端伪造来源 IP 绕过限流。
- `/uploads/` 转发至后端鉴权路由，严禁在 Nginx 中通过 `alias` 或 `root` 直接暴露 `/var/lib/chloe/`、`/var/lib/chloe/songs/`、`/var/backups/chloe/` 或 `/etc/chloe/`。
- `/fonts/` 转发至 Next.js 并剥离上游 `Cache-Control` 后统一返回 `public, max-age=31536000, immutable`。
- 合理控制请求体上限（默认 `client_max_body_size 25m`）与连接/请求速率限制，避免大包与突发流量压垮单机内存。
- 生产环境开启 HTTPS 后，登录 Cookie `chloe_token` 自动携带 `Secure`、`HttpOnly`、`SameSite=Lax`，且禁止在 URL 查询串中传递 Token。
- 每次修改 Nginx 配置必须先执行 `nginx -t` 校验语法，再执行 `systemctl reload nginx` 平滑重载。

### 3. 外部拨测与健康检查

- 从服务器外部定期执行 `GET https://<域名>/api/health`（超时 10 秒，校验 HTTP 200 及响应体 `{"status":"ok"}`）。
- 后端 `/health` 为只读轻量检查（最长 3 秒），校验数据库可写性、schema 迁移版本、上传目录与工作室目录可写性，不探测上游模型服务、不泄露路径或异常堆栈。
- 为 `chloe.service`、`chloe-web.service`、`chloe-backup.service` 配置 `StartLimitIntervalSec=300`、`StartLimitBurst=5` 与 `OnFailure` 通知 drop-in，确保连续启动失败或备份异常能进入 `failed` 状态并触发告警。

## 三、SQLite 定期备份方案（对接 deploy/chloe-backup.*）

仓库已提供可直接落地的在线备份套件，常驻部署直接复用，不另造重复脚本：

- `deploy/chloe-backup.sh`：核心备份脚本
- `deploy/chloe-backup.service`：systemd oneshot 执行单元
- `deploy/chloe-backup.timer`：systemd 定时触发器

### 1. 现有备份机制核对要点

1. 属主强制校验：`deploy/chloe-backup.service` 以 `User=chloe`、`Group=chloe` 运行，`chloe-backup.sh` 通过 `stat` 校验当前 UID 必须等于数据库文件属主，拒绝以 `root` 执行，避免在在线 WAL 库旁生成异属主 `-wal`、`-shm` 文件导致后端写失败。
2. 数据库在线一致快照：脚本在 30 秒锁等待超时下执行 `sqlite3` 原生 `.backup`，随后对快照执行 `PRAGMA journal_mode=DELETE` 剥离 WAL 侧文件依赖，并强制校验 `PRAGMA integrity_check` 返回 `ok`，任一步失败即清理临时文件并终止发布。
3. 全媒体配套打包：同一 UTC 时间戳与 PID（`YYYYMMDDTHHMMSSZ-PID`）同步打包：
   - `chloe-db-<stamp>.sqlite3`（核心 SQLite 快照）
   - `chloe-uploads-<stamp>.tar.gz`（固定 `uploads/` 前缀，排除隐藏文件与 `*.part`）
   - `chloe-studio-<stamp>.tar.gz`（当 `CHLOE_STUDIO_DIR` 存在时自动打包）
   - `chloe-songs-<stamp>.tar.gz`（当 `CHLOE_SONG_DIR` 存在时自动打包）
4. 权限与轮转控制：全程 `umask 077`，产物权限锁定 `0600`；默认保留 14 天（由 `CHLOE_BACKUP_RETENTION_DAYS` 控制），仅清理备份目录第一层匹配的产物文件。若 `studio` 或 `songs` 打包部分失败，脚本会保留已通过完整性校验的数据库快照和 `uploads` 包，同时暂停失败目录的旧包轮转并以退出码 1 上报告警。
5. 定时计划与沙箱：`deploy/chloe-backup.timer` 每日北京时间 `04:00:00 Asia/Shanghai` 触发，开启 `Persistent=true` 保证停机错过窗口后在开机时自动补跑；service 单元限制 `ReadWritePaths=/var/lib/chloe /var/backups/chloe`（若自定义存储路径需同步通过 systemd drop-in 扩展 `ReadWritePaths`）。

### 2. 部署落地与异地容灾建议

```bash
install -d -o chloe -g chloe -m 0700 /var/backups/chloe
chown root:root /opt/chloe/deploy/chloe-backup.sh && chmod 0755 /opt/chloe/deploy/chloe-backup.sh
install -o root -g root -m 0644 /opt/chloe/deploy/chloe-backup.service /etc/systemd/system/chloe-backup.service
install -o root -g root -m 0644 /opt/chloe/deploy/chloe-backup.timer /etc/systemd/system/chloe-backup.timer
systemctl daemon-reload
systemctl enable --now chloe-backup.timer
systemctl start chloe-backup.service
systemctl list-timers chloe-backup.timer
```

异地容灾与演练约束：

- 每日本地备份成功后，使用最小权限只读备份账号通过加密通道（如 `rsync` over SSH 或对象存储私有桶，开启服务端加密与独立生命周期策略）将同时间戳的 `.sqlite3` 与三个 `.tar.gz` 包同步至独立地域或对象存储，目的端同样维持 `0700`/`0600` 权限。
- 备份产物严禁包含 `/etc/chloe/chloe.env` 或任何服务端主密钥；主密钥须单独离线保管于加密密钥库或密码管理器。
- 每月至少一次在隔离临时目录执行副本恢复演练：校验 `PRAGMA integrity_check`、`SELECT version FROM schema_migrations` 与媒体解压完整性，绝不对唯一现存备份直接启动后端服务。

## 四、环境变量与密钥隔离

### 1. 文件与权限隔离

- 所有生产环境变量统一存放在 `/etc/chloe/chloe.env`，属主 `root:chloe`，权限严格为 `0640`（`chloe` 进程只读不可写，其他普通账号完全不可读）。
- 通过 systemd `EnvironmentFile=/etc/chloe/chloe.env` 注入后端与备份服务；前端 `chloe-web.service` 不加载后端密钥文件，仅注入 `NODE_ENV=production` 等非敏感运行参数。
- 严禁将任何 `.env*` 文件提交到 Git、打包进备份、输出到标准输出或写入应用日志。本地自用启动脚本 `scripts/start-solo.sh` 在 `--dry-run` / `--print-env` 模式下仅输出非敏感开关及脱敏状态（例如 `CHLOE_EXT_MCP_SECRET: <set>` 或 `<unset>`），绝不回显任何密钥值。

### 2. 核心密钥分域管理

不同安全域必须使用彼此独立的高熵随机密钥，禁止跨用途复用：

| 环境变量 | 安全域与用途 | 格式与生成要求 | 轮换支持 |
| --- | --- | --- | --- |
| `JWT_SECRET` | 会话签名与历史匿名标识派生 | 至少 32 字节高熵随机串；`DEV_MODE=0` 时缺失直接拒绝启动 | 更换后会使既有登录态失效，建议规划维护窗口 |
| `CHLOE_BYOK_SECRET` | 用户自带模型 API Key 加密主密钥 | 32 字节标准 URL-safe Base64（44 字符） | 支持 `CHLOE_BYOK_SECRET_PREVIOUS` 逗号分隔平滑解旧 |
| `CHLOE_EXT_MCP_SECRET` | 外部 MCP 连接凭据 AES-256-GCM 独立加密主密钥 | 32 字节标准 URL-safe Base64（44 字符），后端以严格校验解码 | 支持 `CHLOE_EXT_MCP_SECRET_PREVIOUS` 逗号分隔平滑解旧 |
| 上游模型与云服务 Key | DashScope / DeepSeek / Anthropic / 火山引擎等 | 各平台独立子账号最小权限 Key，均在平台控制台配置消费上限与告警 | 平台侧轮换后更新 `/etc/chloe/chloe.env` 并重启后端 |

生成 32 字节标准 URL-safe Base64 密钥的离线命令（仅在受控终端本机执行，输出直接写入安全保管位置，不要贴入聊天或日志）：

```bash
python3 -c "import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(ascii))"
```

### 3. 外部工具加密域安全细节与轮换流程

- `backend/services/external_tools_store.py` 使用独立密钥域 `CHLOE_EXT_MCP_SECRET` 执行 AES-256-GCM 加密，附加认证数据（AAD）以规范化 JSON 绑定 `["chloe:ext-mcp:v1", username, endpoint_url, auth_type, auth_header_name]`，防止跨用户、跨地址或跨认证头密文替换。
- 当未配置或配置非法格式的 `CHLOE_EXT_MCP_SECRET` 时，相关写/解密接口返回 503「外部工具加密密钥未配置」，不会退化为明文存储，也不会回退到 `JWT_SECRET` 或 `CHLOE_BYOK_SECRET`。
- 无停机体感轮换流程：
  1. 将原 `CHLOE_EXT_MCP_SECRET` 值移入 `CHLOE_EXT_MCP_SECRET_PREVIOUS`（多个历史密钥用英文逗号分隔）。
  2. 生成新的 32 字节 URL-safe Base64 密钥写入 `CHLOE_EXT_MCP_SECRET`。
  3. 重启 `chloe.service`：新写入凭据自动采用新密钥与新 `key_id`，存量凭据通过 `key_id` 匹配旧密钥自动解密。
  4. 待所有活跃连接重新保存或超过轮换窗口后，移除 `CHLOE_EXT_MCP_SECRET_PREVIOUS`；若历史密钥已丢失，前端按契约提示用户重新填写访问密钥。

### 4. 生产最小环境变量基线（不含任何真实值）

```ini
DEV_MODE=0
CHLOE_DB_PATH=/var/lib/chloe/chloe.db
CHLOE_UPLOADS_DIR=/var/lib/chloe/uploads
CHLOE_STUDIO_DIR=/var/lib/chloe/studio
CHLOE_SONG_DIR=/var/lib/chloe/songs
CHLOE_BACKUP_DIR=/var/backups/chloe
CHLOE_BACKUP_RETENTION_DAYS=14
CHLOE_TRUSTED_PROXIES=127.0.0.1
JWT_SECRET=<独立高熵随机密钥>
CHLOE_BYOK_SECRET=<32字节URL安全Base64密钥>
CHLOE_EXTERNAL_TOOLS=0
CHLOE_EXT_MCP_SECRET=<独立32字节URL安全Base64密钥>
```

其他业务开关（如 `CHLOE_STUDIO`、`CHLOE_DISCUSS`、`CHLOE_SONG_AGENT`、`CHLOE_NOVEL` 及其白名单与每日限额）按 `docs/DEPLOYMENT.md` 按需开启；未使用的上游供应商密钥不写入环境文件。

## 五、CHLOE_EXTERNAL_TOOLS 灰度切换与回滚方案

外部 Streamable HTTP MCP 工具连接能力默认处于严格关闭态（`CHLOE_EXTERNAL_TOOLS="0"`，仅当环境变量严格等于字面 `"1"` 时生效）。

### 1. 默认关闭态不变量

- `CHLOE_EXTERNAL_TOOLS` 未设置或为 `"0"` 时：
  - 所有 `/api/external-tools/*` 路由均由 `require_enabled` 门控拦截，统一返回 HTTP 404 与 `Cache-Control: private, no-store`。
  - 前端设置页与会话详情加载逻辑对 404 静默降级，不弹红错、不阻塞正常聊天与设置页渲染。
  - 双引擎（`claude_agent.py`、`domestic_agent.py`）与工具分发层对外部工具表零 DB 查询，且不修改 `CLAUDE_CLIENT_TOOLS` 原对象。

### 2. 分阶段灰度发布流程

Stage 0：密钥与基线预备（保持关闭）

1. 在 `/etc/chloe/chloe.env` 预先写入独立高熵 `CHLOE_EXT_MCP_SECRET`，保持 `CHLOE_EXTERNAL_TOOLS=0`。
2. 完成版本发布与后端重启，确认 `/api/health` 返回 200，且 `/api/external-tools/servers` 返回 404（验证门控未误放行）。
3. 备份当前 SQLite 快照，确保随时可无损回退。

Stage 1：单机受控验证（开启后先由运维/测试账号验收）

1. 修改 `/etc/chloe/chloe.env` 中 `CHLOE_EXTERNAL_TOOLS=1` 并重启 `chloe.service`（或在预发/本机通过 `CHLOE_EXTERNAL_TOOLS=1 CHLOE_EXT_MCP_SECRET=<测试专用32字节密钥> bash scripts/start-solo.sh` 验证）。
2. 使用受控测试账号逐项核验：
   - 新增/编辑/启停/删除外部 MCP 连接：非公网 HTTPS 443 地址与私网/回环地址必须被 SSRF 防护拦截（HTTP 400）；认证凭据保存后 GET 响应仅含脱敏末尾 4 位，绝不回显明文。
   - 能力发现（`discover`）与风险分级：确认只读工具、需确认工具与高危禁止工具按策略正确标注，工具默认须经用户逐项审批开启才进入模型候选集。
   - 写操作卡片与原子 CAS 确认：触发需确认工具时会话内渲染外部操作卡片，点击确认执行成功；重复提交、过期卡片或工具指纹漂移（rug pull）必须返回 409 并拒绝重放。
   - 熔断与隔离状态：上游连续失败或疑似工具投毒时进入 `circuit_open` / `quarantined_*` 状态并向用户清晰呈现，不向日志与前端泄露原始敏感凭据或内部栈跟踪。
   - 删号级联清理：使用一次性测试账号验证删除账号后，三张外部工具表（`external_mcp_servers`、`external_mcp_tools`、`external_action_cards`）记录同事务彻底清除。

Stage 2：常驻放量与运行观测

1. 持续观察 `journalctl -u chloe` 中外部工具请求超时、4xx/5xx、SSRF 拦截、熔断与 409 冲突计数，以及后端内存占用与 SQLite WAL 体积变化。
2. 观察单轮聊天预算（默认总时限与慢工具线程池 `CHLOE_SLOW_POOL_WORKERS=16`）是否受外部 MCP 响应延迟影响。

### 3. 一键回滚方案

如发现外部连接器兼容性异常、上游故障波及主链路或安全告警：

1. 将 `/etc/chloe/chloe.env` 中 `CHLOE_EXTERNAL_TOOLS` 改回 `0`（保留 `CHLOE_EXT_MCP_SECRET` 不删除）。
2. 执行 `systemctl restart chloe`（数秒内生效）。
3. 验证 `GET /api/external-tools/servers` 立即恢复 404 + `private, no-store`，聊天主链路恢复零外部工具查询开销；既有数据库表结构与加密凭据无损留存，待修复后可直接切回 `1`。

## 六、e2-standard-8 与轻量常驻机型月成本对比估算

当前东京云端开发机为 Google Cloud Compute Engine `asia-northeast1`（东京区）`e2-standard-8`（8 vCPU / 32 GB 内存，77 GB 磁盘）。按 GCP `asia-northeast1` 东京区公开按量计费单价与 730 小时/月（7x24 全月常驻）口径估算（美元，不含税）：

| 机型规格 | vCPU / 内存 | 按量时价（估算） | 7x24 月算力成本（按量） | 1 年 CUD 月算力（约省 37%） | 适用定位 |
| --- | --- | ---: | ---: | ---: | --- |
| `e2-standard-8` | 8 vCPU / 32 GB | ~$0.3439/时 | ~$251.02/月 | ~$158.14/月 | 开发构建、并行 pytest 与多代理 RSI 压测（按需启停） |
| `e2-standard-4` | 4 vCPU / 16 GB | ~$0.1719/时 | ~$125.51/月 | ~$79.07/月 | 较高并发内测、高频短片 ffmpeg 合成与本机前端构建 |
| `e2-standard-2` | 2 vCPU / 8 GB | ~$0.0860/时 | ~$62.75/月 | ~$39.53/月 | 小范围内测稳妥常驻（FastAPI + Next.js + 轻量 ffmpeg + 本地构建） |
| `e2-medium` | 2 共享 vCPU / 4 GB | ~$0.0430/时 | ~$31.38/月 | ~$19.77/月 | 个人自用或极低并发常驻（性价比首选，需配 2 GB swap 或异机构建前端） |
| `e2-small` | 2 共享 vCPU / 2 GB | ~$0.0215/时 | ~$15.69/月 | ~$9.88/月 | 仅适合极简常驻试验，Node + Python + ffmpeg 同时运行内存偏紧 |

### 附加月固定项估算（东京区参考）

- 持久化磁盘：50 GB `pd-balanced`（约 $0.12/GB·月）约 $6.0/月；若沿用 80 GB 约 $9.6/月。
- 公网 IPv4 地址：使用中外部静态/临时 IPv4 约 $3.6/月（~$0.005/时）。
- 公网出网流量：东京区基础出网前 1 GB 免费，常规个人文本/图片流量（5–20 GB/月）约 $1–$3/月；若频繁在线播放短片成片或写歌音频，需按实际带宽单独核算。
- 异地备份对象存储（GCS Standard / Nearline，10–30 GB）：约 $0.3–$1.0/月。

### 成本对比结论与选型建议

1. 严禁把 `e2-standard-8` 当作 7x24 常驻生产机：全月算力加磁盘和网络约 $265+/月，但 Chloe 的 LLM 推理全部调用外部 API，常驻单机仅运行单进程 FastAPI、Next.js、Nginx 与 SQLite，CPU 与内存长期闲置率超过 85%。
2. 个人自用常驻推荐 `e2-medium`（全月含 50 GB 盘与网络约 $42/月，叠加 1 年 CUD 约 $31/月，较 `e2-standard-8` 节省约 84%–88%）：
   - 正常运行时 FastAPI + Next.js + Nginx 常驻内存约 0.8–1.5 GB，4 GB 内存有充足余量。
   - 发布阶段执行 `next build`（TypeScript + Next.js 生产构建峰值约 1.5–2.5 GB）或运行短片 ffmpeg 合成时，建议配置 2 GB 本地 swap 文件作为缓冲，或在 `e2-standard-8` 开发机/CI 构建后同步产物，避免构建瞬间触发 OOM。
3. 小范围内测（5–20 位内测用户且开启短片工作室/写歌转码）推荐 `e2-standard-2`（全月含盘与网络约 $73/月，1 年 CUD 约 $50/月，较 `e2-standard-8` 节省约 72%–81%）：2 独享 vCPU 与 8 GB 内存可直接支持本机 `next build` 与间歇性 ffmpeg 转码，无共享 CPU 突发积分耗尽风险。
4. 开发与测试机策略：`e2-standard-8` 保留为开发与 RSI 隔离评测专用机，使用 `tools/gcp-dev.sh start` / `stop` 按需启停（停机后仅收磁盘费，不收算力费）；常驻生产使用独立轻量实例，做到开发实验环境与生产数据面完全物理隔离。

说明：以上云厂商单价随官方计费表与汇率调整存在浮动，正式采购或签定 CUD 前请以 Google Cloud Pricing Calculator 实时报价为准。

## 七、上线前安全与验收清单

1. 核对 `/etc/chloe/chloe.env` 权限为 `root:chloe 0640`，`DEV_MODE=0`，`JWT_SECRET`、`CHLOE_BYOK_SECRET`、`CHLOE_EXT_MCP_SECRET` 彼此独立且均为高熵随机值。
2. 核对 Nginx 已完成 80 -> 443 强制跳转与有效 TLS 证书部署，执行 `nginx -t` 通过；确认 `/api/docs`、`/api/openapi.json` 返回 404，`/api/health` 返回 200。
3. 核对 `/etc/chloe`、`/var/lib/chloe`、`/var/lib/chloe/songs`、`/var/backups/chloe` 均无法通过公网路径直接访问。
4. 核对 `ffmpeg -version`、`ffprobe -version`、`ffmpeg -hide_banner -encoders | grep libmp3lame` 与 `sqlite3 --version` 均通过。
5. 手动执行一次 `systemctl start chloe-backup.service`，确认生成 `0600` 权限的 `.sqlite3` 与配套媒体 `.tar.gz` 文件且退出码为 0，并验证异地拷贝任务成功。
6. 核对 `CHLOE_EXTERNAL_TOOLS=0` 时 `/api/external-tools/servers` 返回 404；按第五节完成 Stage 1 冒烟验收后再决定是否正式开启。
7. 确认上游模型供应商（DashScope、DeepSeek、Anthropic、火山引擎等）已分别配置月度消费上限与余额告警通知。
