# Changelog

本仓库所有值得记录的变更。格式参照 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [SemVer](https://semver.org/lang/zh-CN/)。

## [v2.0.0] - 2026-08-22

### 新增

- 企业级 Web 门户：FastAPI 多用户服务（JWT 鉴权、admin/user 角色、审计日志、速率限制、SSE 流式问答、SQLite 会话持久化、Docker 部署）。
- 混合检索：向量（Chroma + nomic-embed-text）+ BM25（中文 bigram）加权融合，检索参数可配置。
- RAG 离线评估：36 条 golden set（人物/设定/剧情/作者/读后感/外网/拦截/元问题），输出 recall@5 与忠实度报告（基线 recall@5 28/28、忠实度 29/30）。
- 内置入门知识包 `data/knowledge.md`（作者/术语/入门路线/FAQ），清空重建自动带上。
- 10 篇《三体》读后感（网上真实文章，作者/平台/出处齐全）作为"员工经验沉淀"入库；全文仅本地，公开仓库仅索引。
- Web 深色前端：Markdown 渲染、复制、会话管理、知识库管理（admin）、仅本地开关、停止生成、空状态引导、追问建议。
- 中文检索修复：桌面端支持连写词与短语匹配（词元包含 + 字符二元组兜底）。

### 修复

- Web 会话串联：此前每次提问都会新建会话，现通过 SSE `conv` 事件回传会话 ID，多轮对话（含指代追问）落在同一会话。
- 来源展示：由"重复文件名"升级为结构化来源卡片（类型标签 + 命中片段 + 点击展开）。

### 文档

- README 打磨（徽章、Web 截图、API 表、贡献指南、免责声明、路线图）。
- 新增 `docs/reading_reviews_index.md`、`docs/eval_report.md`。

## [v1.x] - 桌面版迭代（2026-08 早期）

- 本地 RAG 桌面助手：Ollama 离线推理 + ChromaDB 向量检索 + 双路路由 + DLP 数据防泄露。
- 知识库导入 / 清单 / 删除 / 清空重建；多轮对话记忆；会话持久化。
- Codex 风格深色界面；PyInstaller 打包为独立 exe。
- 外网搜索：Tavily / DuckDuckGo / 百度免 Key 兜底。