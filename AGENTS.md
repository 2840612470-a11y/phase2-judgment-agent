# 建发 Python 后端研发规则

二期独立工程，流程迁自 agent-jianfa 7035971b。业务位于 backend/app/judgment_agent，Agno 仅通过依赖引入。Python 负责执行与校验，Java 负责数据权限、事务、发布。测试位于 backend/tests。遵循 .claude/rules 下编码、评审和安全规范，历史工程路径仅作背景。分支与审批按下文执行，归档目录使用日期加原变更号。

助手从仓库根执行 `python3 -B backend/opsx/commit_gate.py auto` 检查分支和进度。从 feature-jianfa-judgment 派生 feat/jf-需求名（也可 fix、refactor）。一个需求一个变更号，跨模块共享记录。在仓库根执行 openspec list/new change/validate/archive。按 explore → proposal → specs → design → tasks → write-plan → executing-plans → verify → archive 逐阶段留痕；其中 design、verify 由本人弹窗确认，其余阶段由自动检查留痕，不经弹窗。一个需求只做三次提交：第一次在改代码前，把 explore、proposal、specs、design、tasks、write-plan 六阶段文档及六阶段留痕一次提交；第二次在实施完成时，提交代码、测试与 tasks 勾选，随后自动留痕 executing-plans；第三次在验收归档时，提交 verify.md、归档产物以及 verify、archive 留痕。第一次提交前不得改代码、测试、依赖和运行配置。门禁实现与规则文档仅在维护分支 feature-jianfa-judgment 修改，业务分支禁止改动。

证据在 openspec/changes/<编号>/ 下，依次为 explore.md、proposal.md、specs/<能力>/spec.md、design.md、tasks.md；计划在 docs/superpowers/plans/YYYY-MM-DD-<编号>.md。实现用 implementation.md、tasks.md 或 backend/app、packages、tests 内文件，验收用 verify.md，归档用 openspec/changes/archive/YYYY-MM-DD-<编号>/tasks.md。先红后绿，沿用原评审清单。归档前严格校验 OpenSpec，保留实际测试命令、结果和回归样例，涉及工作流需按适用范围覆盖恢复、幂等、租户隔离和 Java 接口。

本人确认阶段（design、verify）：按授权暂存或提交产物，展示编号、阶段、当前完整提交哈希、证据、结果和未决项后等待。只转交本人针对展示版本的明确单行原话（决定和理由用逗号隔开），不补理由、不代签、禁止引用、模拟、批量或模糊同意。验证通过和自评通过可同一句分两条留痕。助手在根目录执行 `python3 -B backend/opsx/approval.py 变更名 阶段 仓库相对证据路径 客户端 请求ID 展示时完整哈希`，客户端为 CodeBuddy、ClaudeCode、Codex 或 WorkBuddy，消息 ID 不可用则用 UUID，重试复用。原话通过标准输入安全传入，不拼进 shell。只允许本人操作弹窗，无窗口、版本变化或取消则停止。不要求本人执行命令，不直接编辑记录。

自动检查阶段（explore、proposal、specs、tasks、write-plan、executing-plans、archive）：证据已暂存（git add）或已提交、且与工作树一致后，助手在根目录执行 `python3 -B backend/opsx/auto_check.py 变更名 阶段 仓库相对证据路径 客户端 请求ID`，客户端同上，请求 ID 用 UUID。脚本校验只允许已暂存改动（不得有未暂存修改或未跟踪文件）、证据与暂存区和工作树内容一致后自动写入 pass 与 approve 两条记录，不经本人弹窗。证据未暂存未提交、版本变化、阶段不符或已有待自评记录时拒绝。

成功后回读 status 和 backend/opsx/records/<编号>.jsonl 新增行，记录并入下一次提交，不再为单个阶段单独提交记录。本人确认阶段仅验证通过时等待自评，自评通过且记录提交后才准备下一阶段。失败或驳回后重新验证，已批范围改变先经本人确认 reopen。完成归档后的第三次提交后执行 `python3 -B backend/opsx/gate.py 编号 check` 与 `python3 -B backend/opsx/check_mr.py 基线哈希`。不得自动推送。
