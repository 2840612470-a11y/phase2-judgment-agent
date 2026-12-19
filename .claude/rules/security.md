# 项目安全红线

本文件定义在本项目中编码、评审、部署时**不得越过的安全边界**。分三类：密钥/凭据、敏感数据访问、危险操作。集团研发红线发布前，本文件为项目内实施标准。

配套 skill（推荐使用）：
- [`senior-security`](../skills/senior-security/) —— 威胁建模、STRIDE、OWASP 指导
- [`senior-secops`](../skills/senior-secops/) —— 漏洞扫描、合规审查
- [`spark-frontend-sec`](../skills/spark-frontend-sec/) —— 前端 XSS / 注入检查
- [`security-review`](../commands/) —— 上线前一键安全审查

---

## 1. 密钥 / 凭据管理

**红线**：任何 API Key、Token、口令、SSH 私钥、数据库连接串**不得**明文出现在源码、日志、注释、commit message、issue、文档中。

- 密钥必须通过环境变量或密钥管理服务读取。`config.yaml` 中所有含密钥字段值应以 `$` 开头（如 `$OPENAI_API_KEY`），按环境变量解析。
- 默认值 fail-safe：任何连接 URL / 密钥字段默认空串，不硬编码内网 IP 或真实凭据；缺失即客户端禁用（no-op）。参见 `backend/packages/harness/deerflow/config/uap_config.py` docstring（2026-07-23 生产事故契约）。
- 提交前必查：`git diff --cached` 目视扫一眼是否夹带 `.env`、`credentials.json`、`*.pem`、`token=xxx`；`git commit -a`、`git add -A`、`git add .` 高风险，禁止无差别 stage。
- 检测出泄漏 → 立即 `git rm --cached` 并**轮换密钥**（历史里的密钥即使 rebase 也视为已泄漏）。

## 2. 敏感数据访问

**红线**：涉及用户 PII、聊天上下文、上传文件、模型对话记录的接口/工具**必须**通过网关鉴权与访问控制。

- 后端所有 API 路由必须挂到 Gateway，走统一鉴权中间件；`deerflow.*` 不得绕过 `app.*` 直连业务数据。
- 沙箱（`sandbox` 工具）执行的用户代码只能读写沙箱工作目录，**不得**访问用户 home、系统目录、其它 thread 的数据。参见 `backend/tests/test_sandbox_tools_security.py`。
- 上传文件与生成产物落盘时，路径必须以 `thread_id` 或 `user_id` 隔离；跨用户目录读写视为高危缺陷。
- 日志中禁止打印完整用户消息、prompt、密钥、cookie、Authorization 头；如需诊断，截断脱敏（如仅打印前 32 字节 + 长度）。

## 3. 危险操作清单（Never List）

在生产 / 共享环境中**永不执行**以下操作，除非用户或运维明确书面授权：

| 类别 | 禁止操作 |
|---|---|
| 数据 | `DROP TABLE`、`TRUNCATE`、`DELETE FROM ... 无 WHERE`、`rm -rf /`、清空生产 Redis/S3 桶 |
| Git | 向 `master` / `main` 分支强推 (`git push -f`)、`git reset --hard origin/*`、`--no-verify` 跳过 hooks、`git filter-branch` 改历史 |
| 部署 | 无灰度全量替换生产镜像、跳过健康检查滚动、手动 kill 生产进程 |
| 依赖 | 引入未审计新依赖到 lockfile、升级含 CVE 的依赖到未修复版本、跳过 `pnpm audit` / `pip-audit` 结果 |
| 沙箱 | 关闭 sandbox seccomp / cgroup 限制、放开网络出站白名单、允许沙箱内 root |
| MCP | 让 MCP server 以特权账户运行、暴露内网 MCP 到公网、跳过 MCP 输出校验 |

## 4. 前端渲染安全（框架无关）

**红线**：任何"渲染不可信内容"的 sink 都必须走 sanitizer，禁止裸出 HTML。

- 禁止：`dangerouslySetInnerHTML` / `v-html` / `{@html}` / `element.innerHTML =` 直接接用户/LLM 内容；
- 必须：Markdown 渲染统一走项目内白名单 sanitizer（如 DOMPurify + rehype-sanitize），代码块走 shiki/prism 而非 eval；
- 图表/引用/自定义组件里如需插入外部链接：`target="_blank"` 必须 `rel="noopener noreferrer"`；
- 上线前用 `/security-review` 或 `spark-frontend-sec` 跑一次。

## 5. 违反处理

- 代码审查发现违反红线 → **一票否决**，PR 不得合入；
- 生产已发现违反红线 → 立即回滚或临时下线，同时开 P0/P1 事故复盘，记入 `docs/问题记录/`；
- 集团红线正式发布后，本文件与之对齐更新，若冲突以集团为准。

---

**修订记录**：
| 日期 | 版本 | 说明 |
|---|---|---|
| 2026-08-27 | v0.1 | 初版：整合 AI-Ready 自检 L2-D3-001 需求，覆盖密钥/敏感数据/危险操作/前端渲染四大类 |
