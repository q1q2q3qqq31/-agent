# 地球防务安全局（PDC）AI 智能战略中枢

基于《三体》内部资料的本地 RAG 智能助手 Demo：Ollama + ChromaDB + LangChain 双路路由（本地知识库 / 外网搜索），内置 DLP 敏感词拦截，并带 Tkinter 桌面聊天界面。

> 企业场景类比：把《三体》当作“公司内部文件”，本项目演示了 **内网知识库 + 外网情报检索 + 数据防泄露（DLP）** 的完整闭环。

## 功能特性

- **本地私有化部署**：不依赖商业闭源 API，Ollama 加载 Qwen2.5-7B 离线推理。
- **本地 RAG**：LangChain 文本切片 → Ollama `nomic-embed-text` 向量化 → ChromaDB 本地持久化。
- **可扩充本地知识库**：支持 `.txt` / `.md`，可增量添加背景资料（`python -m app.ingest --add`），离线即可检索。
- **UI 知识库管理**：一键导入 `.txt/.md` 资料、查看/删除/清空重建知识库；提问时状态栏实时显示决策路径。
- **双路智能路由**：先检索本地内部库，未命中再按需回退外网搜索（Tavily / DuckDuckGo；国内网络建议配置 Tavily Key）。
- **DLP 数据安全**：敏感索取请求直接拦截；公网搜索前过滤内部敏感代号。
- **“仅使用本地”开关**：强制隔离外网，模拟纯内网环境。
- **Tkinter 桌面聊天界面**：聊天历史、来源徽标、清空记录、复制回复。
- **关键词重叠门控 + 纯文本回退检索**：Ollama 向量服务不可用时应用仍可用。
- **离线模型知识兜底**：本地库与外网都不可用时，由本地大模型自身知识直接回答（来源：本地模型知识），断网也能答常识类问题。
- **多轮对话记忆**：携带最近几轮问答上下文，支持“这个”“那它”“到底是为什么”等指代追问。

## 系统架构

```mermaid
flowchart LR
    A[用户问题] --> B{DLP 敏感拦截}
    B -- 敏感索取 --> X[拒绝回答<br/>来源: blocked]
    B -- 正常 --> C[本地检索<br/>Chroma + nomic-embed-text]
    C -- 命中 --> D[Qwen2.5-7B 生成<br/>来源: local]
    C -- 未命中 --> E{仅使用本地?}
    E -- 是 --> M[本地模型知识兜底<br/>离线可用]
    E -- 否 --> G[外网搜索<br/>Tavily / DuckDuckGo]
    G -- 成功 --> I[Qwen2.5-7B 生成<br/>来源: web]
    G -- 失败 --> M
    M -- 有把握 --> K[Qwen2.5-7B 直接回答<br/>来源: model]
    M -- 无把握 --> F[提示未命中/外网不可用<br/>来源: local_miss / web_fallback]
```

## 环境要求

- Windows / macOS / Linux
- Python 3.10+（本项目在 3.11 上验证）
- [Ollama](https://ollama.com/)（需单独安装并启动）

## 快速开始

### 1. 安装并启动 Ollama

```bash
# 安装后拉取模型（首次约需数 GB 下载）
ollama pull qwen2.5:7b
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

**增量添加背景知识**（作者简介、出版信息、常见问答等，支持 `.txt` / `.md`）：

```bash
python -m app.ingest --add data/knowledge.example.md data/其他资料.md
```

> 示例模板见 `data/knowledge.example.md`：照格式新增条目后增量入库，即可离线检索。

查看知识库资料清单：`python -m app.ingest --list`；删除某份资料：`python -m app.ingest --delete 文件名.md`（文件移入 `data/_trash/`，可恢复）。

### 4. 启动

命令行问答：

```bash
python -m app.agent
```

桌面界面：

```bash
python -m app.ui
```

界面支持「导入资料」「知识库管理」（查看/删除/清空重建）、「仅使用本地」开关，提问时状态栏会逐步显示决策路径。

## 配置（.env）

复制 `.env.example` 为 `.env` 后按需修改：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `OLLAMA_MODEL` | `qwen2.5:7b` | 对话模型，可换成任意已 pull 的 Ollama 模型 |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama 服务地址 |
| `EMBEDDING_MODEL` | `nomic-embed-text` | 嵌入模型 |
| `BOOK_PATH` | `./data` | 正文目录或单个 txt 文件 |
| `COLLECTION_NAME` | `three_body` | Chroma 集合名 |
| `TAVILY_API_KEY` | 空 | 配置后优先使用 Tavily；否则用 DuckDuckGo（国内网络通常不可达，建议配置 Key） |
| `CHUNK_SIZE` | `500` | 切片长度 |
| `CHUNK_OVERLAP` | `80` | 切片重叠 |

## 安全与路由说明

- 请求先经过 DLP 拦截：涉及“内部/机密/源码”等索取意图且命中敏感代号的请求直接拒绝。
- 外网搜索前过滤内部敏感词（如“面壁计划”“水滴”“智子”等内部代号），一律不进入外网；涉及《三体》语境却返回无关结果时判为不可用，转本地模型兜底。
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

## 打包为桌面 exe（PyInstaller onedir）

```bash
pip install pyinstaller
python -m PyInstaller --noconfirm --clean --name PDC_Agent --windowed --onedir ^
  --collect-all chromadb --collect-all langchain_chroma --collect-all langchain_ollama ^
  --collect-submodules langchain --collect-submodules langchain_core --collect-submodules langchain_text_splitters ^
  --exclude-module torch --exclude-module sentence_transformers --exclude-module IPython --exclude-module jupyter ^
  --add-data "vector_store;vector_store" --add-data "data;data" --add-data ".env.example;." ^
  pdc_main.py
```

产物：`dist/PDC_Agent/PDC_Agent.exe`（双击启动，入口为根目录 `pdc_main.py`）。

- 首次启动会把内置的向量库与《三体》正文（个人学习使用）复制到 `%LOCALAPPDATA%\PDC_Agent`，之后会话记录、导入资料等都读写该目录。
- 依赖本机已安装并启动的 Ollama（模型 `qwen2.5:7b` + `nomic-embed-text`）；未启动时界面会弹出引导。
- 重新打包前可先删除 `build/`、`dist/` 目录。

## 版权声明

- 项目代码仅供学习与面试展示，不构成商业授权。
- 《三体》正文版权归原作者及出版方所有；`data/` 正文与 `vector_store/` 向量库不会进入公开仓库，请勿上传受版权保护的文本。
