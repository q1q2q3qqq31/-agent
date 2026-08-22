# PDC 智能战略中枢 v2.0.0

企业级 Web RAG 服务发布：在原有本地桌面助手之上，新增 FastAPI 多用户 Web 门户，把《三体》当作"公司内部知识库"，演示从内网检索到外网情报、DLP 防泄露与审计的完整闭环。

## ✨ 亮点

- **企业 Web 门户**：多用户 + JWT 鉴权（admin/user）+ 审计日志 + 速率限制 + SSE 流式问答 + Docker 部署。
- **混合检索**：向量 + BM25（中文 bigram）融合，检索质量数据驱动。
- **来源卡片**：每条回答附结构化来源（正文 / 读后感 / 入门知识 + 命中片段，点击展开）。
- **会话串联**：多轮对话（含"那它"指代）稳定落在同一会话。
- **员工经验沉淀**：内置 10 篇真实《三体》读后感（全文仅本地，公开仓库只放索引）。
- **离线可用**：断网时本地知识库 + 本地模型兜底照常问答。
- **工程化**：115 项离线测试、ruff / mypy 零告警、RAG 评估基线 recall@5 28/28、忠实度 29/30。

## 🚀 快速开始

```bash
# 需要本机 Ollama（qwen2.5:7b + nomic-embed-text）
ollama serve
pip install -r requirements.txt
uvicorn app.web.main:app --reload
```

打开 http://127.0.0.1:8000 → 默认管理员 `admin / admin123`（首次启动自动创建，请尽快通过环境变量覆盖并修改）。

## ⚠️ 说明

- 《三体》正文与读后感全文仅本地使用，未随公开仓库分发；公开仓库仅含代码与索引（`docs/reading_reviews_index.md`）。
- 完整使用说明见 [README](https://github.com/q1q2q3qqq31/Agent)。