# 地球防务安全局（PDC）AI 智能战略中枢

基于《三体》内部资料的本地 RAG 智能助手 Demo：Ollama + ChromaDB + LangChain 双路路由（本地知识库 / 外网搜索），内置 DLP 敏感词拦截，并带 Tkinter 桌面聊天界面。

> 企业场景类比：把《三体》当作“公司内部文件”，本项目演示了 **内网知识库 + 外网情报检索 + 数据防泄露（DLP）** 的完整闭环。

## 功能特性

- **本地私有化部署**：不依赖商业闭源 API，Ollama 加载 Qwen2-7B 离线推理。
- **本地 RAG**：LangChain 文本切片 → Ollama `nomic-embed-text` 向量化 → ChromaDB 本地持久化。
- **双路智能路由**：先检索本地内部库，未命中再按需回退外网搜索（DuckDuckGo Instant Answer / 可选 Tavily）。
- **DLP 数据安全**：敏感索取请求直接拦截；公网搜索前过滤内部敏感代号。
- **“仅使用本地”开关**：强制隔离外网，模拟纯内网环境。
- **Tkinter 桌面聊天界面**：聊天历史、来源徽标、清空记录、复制回复。
- **关键词重叠门控 + 纯文本回退检索**：Ollama 向量服务不可用时应用仍可用。

## 系统架构

```mermaid
flowchart LR
    A[用户问题] --> B{DLP 敏感拦截}
    B -- 敏感索取 --> X[拒绝回答<br/>来源: blocked]
    B -- 正常 --> C[本地检索<br/>Chroma + nomic-embed-text]
    C -- 命中 --> D[Qwen2-7B 生成<br/>来源: local]
    C -- 未命中 --> E{仅使用本地?}
    E -- 是 --> F[提示未命中<br/>来源: local_miss]
    E -- 否 --> G[外网搜索<br/>DDG / Tavily + 敏感词过滤]
    G -- 失败 --> H[提示外网不可用<br/>来源: web_fallback]
    G -- 成功 --> I[Qwen2-7B 生成<br/>来源: web]
```

## 环境要求

- Windows / macOS / Linux
- Python 3.10+（本项目在 3.11 上验证）
- [Ollama](https://ollama.com/)（需单独安装并启动）

## 快速开始

### 1. 安装并启动 Ollama

```bash
# 安装后拉取模型（首次约需数 GB 下载）
ollama pull qwen2:7b
ollama pull nomic-embed-text

# 启动服务（默认端口 11434）
ollama serve
```

> 若 `ollama` 命令不在 PATH 中，请将 Ollama 安装目录加入 PATH，或使用桌面版 Ollama 自动常驻。

### 2. 创建虚拟环境并安装依赖

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows；macOS/Linux 用 source .venv/bin/activate
pip install -r requirements.txt
```

开发/测试环境额外安装：

```bash
pip install -r requirements-dev.txt
```

### 3. 准备正文并建立向量库

将《三体》正文 `.txt` 文件放入 `data/`（仅本地，不会提交到 Git），然后：

```bash
python -m app.ingest
```

向量库写入 `vector_store/`（同样被 Git 忽略）。

### 4. 启动

命令行问答：

```bash
python -m app.agent
```

桌面界面：

```bash
python -m app.ui
```

## 配置（.env）

复制 `.env.example` 为 `.env` 后按需修改：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `OLLAMA_MODEL` | `qwen2:7b` | 对话模型，可换成任意已 pull 的 Ollama 模型 |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama 服务地址 |
| `EMBEDDING_MODEL` | `nomic-embed-text` | 嵌入模型 |
| `BOOK_PATH` | `./data` | 正文目录或单个 txt 文件 |
| `COLLECTION_NAME` | `three_body` | Chroma 集合名 |
| `TAVILY_API_KEY` | 空 | 配置后优先使用 Tavily，否则用 DuckDuckGo Instant Answer |
| `CHUNK_SIZE` | `500` | 切片长度 |
| `CHUNK_OVERLAP` | `80` | 切片重叠 |

## 安全与路由说明

- 请求先经过 DLP 拦截：涉及“内部/机密/源码”等索取意图且命中敏感代号的请求直接拒绝。
- 外网搜索前过滤内部敏感词（如“面壁计划”“水滴”），公开定义类问题除外。
- 勾选“仅使用本地”后彻底禁用外网搜索。

## 测试

```bash
.venv\Scripts\python -m pytest -v
```

测试全部离线运行（mock LLM 与网络），不依赖 Ollama 与外网。

## 演示问题

见 [scripts/demo_questions.md](scripts/demo_questions.md)。

## 项目结构

```
app/
  config.py         # 配置读取
  ingest.py         # 切片 + 向量化 + 入库
  agent.py          # 双路路由 + DLP + LLM 生成
  ui.py             # Tkinter 桌面界面
  tools/search.py   # 本地检索 / 外网搜索 / 敏感词过滤
data/               # 正文（仅本地，不入库）
docs/               # 文档与面试总结
scripts/            # 演示素材
tests/              # 离线单元测试
vector_store/       # 向量库（仅本地，不入库）
```

## 版权声明

- 项目代码仅供学习与面试展示，不构成商业授权。
- 《三体》正文版权归原作者及出版方所有；`data/` 正文与 `vector_store/` 向量库不会进入公开仓库，请勿上传受版权保护的文本。
