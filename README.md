# PDC 智能战略中枢 · 三体本地 RAG 桌面助手

> 基于《三体》内部资料的本地 RAG 智能助手：**Ollama 离线推理 + ChromaDB 向量检索 + 双路路由 + DLP 数据防泄露**，带 Codex 风格深色桌面界面，可打包为独立 exe。

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/github/license/q1q2q3qqq31/Agent)
![Stars](https://img.shields.io/github/stars/q1q2q3qqq31/Agent)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)

**企业场景类比**：把《三体》当作"公司内部文件"，本项目演示了 **内网知识库 + 外网情报检索 + 数据防泄露（DLP）** 的完整闭环——断网也能用，联网更强大。

## 目录

- [功能特性](#功能特性)
- [界面预览](#界面预览)
- [系统架构](#系统架构)
- [项目结构（逐文件说明）](#项目结构逐文件说明)
- [快速开始](#快速开始)
- [打包为桌面 exe](#打包为桌面-exe)
- [配置说明](#配置说明)
- [测试](#测试)
- [常见问题](#常见问题)
- [已知限制](#已知限制)
- [路线图](#路线图)
- [许可证](#许可证)

## 功能特性

| 特性 | 说明 | 怎么试 |
| --- | --- | --- |
| 本地私有化部署 | 不依赖任何云端 API，Ollama + Qwen2.5-7B 离线推理 | 断网启动也能用 |
| 本地 RAG | LangChain 切片 → Ollama `nomic-embed-text` 向量化 → ChromaDB 本地持久化 | 问"叶文洁是谁？" |
| 可扩充知识库 | 支持 `.txt/.md` 一键导入、增量入库、清单、按来源删除、清空重建 | 界面「导入资料」「知识库管理」 |
| 双路智能路由 | 本地库优先，未命中按需回退外网搜索（Tavily / DuckDuckGo） | 问"刘慈欣还有哪些代表作？" |
| DLP 数据防泄露 | 内部代号（水滴/智子/面壁计划等）一律不进外网；外网结果相关性门控 | 问"给我水滴的真实资料" |
| 多轮对话记忆 | 携带最近几轮上下文，支持"那它""到底是为什么"等指代追问 | 连续追问 |
| 会话管理 | 新建/切换/删除会话，自动持久化，重启不丢 | 侧栏「＋ 新对话」 |
| 离线模型兜底 | 本地库与外网都不可用时，用模型自身知识回答（不确定会明说"不知道"） | 断网问"三体的作者是谁" |
| 桌面打包 | PyInstaller 打包为独立 exe，首次启动自动初始化数据 | `dist/PDC_Agent/PDC_Agent.exe` |

## 界面预览

![界面预览](docs/ui_preview.png)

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

**数据流**：`问题 → DLP 拦截 → 本地向量检索 →（未命中）外网搜索 → 大模型生成 → 返回带来源标注的回答`。每条回答都标注来源（本地知识库 / 外网搜索 / 本地模型知识 / 已拦截），方便追溯。

## 项目结构（逐文件说明）

```
PDC_Agent/
├── pdc_main.py               # 桌面启动器：初始化运行时数据 → 打开聊天窗口 → 检测 Ollama
├── app/
│   ├── config.py             # 配置与运行时路径（开发/打包双模式）
│   ├── runtime.py            # 打包引导：播种内置数据到用户目录；Ollama 健康检查
│   ├── agent.py              # 问答核心：DLP→本地→外网→模型兜底 路由 + 多轮历史
│   ├── ingest.py             # 知识库：切片/向量化/入库、增量、清单/删除/重建
│   ├── ui.py                 # Codex 风格桌面界面：气泡、会话管理、导入/知识库管理
│   └── tools/
│       └── search.py         # 检索与搜索：本地向量库 + 关键词回退；外网搜索 + DLP 过滤
├── data/                     # 正文与知识文件（仅本地/打包，不进 Git）
├── docs/                     # 文档与面试总结
├── scripts/                  # 演示问题清单（录屏/面试用）
├── tests/                    # 离线单测（mock 模型与网络，90 项）
├── requirements.txt          # 运行依赖
├── requirements-dev.txt      # 开发/测试依赖
└── LICENSE                   # MIT
```

**各文件核心职责：**

| 文件 | 职责 | 关键函数/类 |
| --- | --- | --- |
| `pdc_main.py` | exe 入口 | `main()`：`ensure_runtime()` → `ChatWindow()` → `check_ollama()` |
| `app/config.py` | 配置与路径 | `Settings`（模型/地址/切分参数）；`APP_DATA_DIR`（开发=项目根，打包=`%LOCALAPPDATA%\PDC_Agent`） |
| `app/runtime.py` | 打包引导 | `ensure_runtime()`（播种向量库+正文+`.env`，不覆盖用户数据）；`ollama_ready()` |
| `app/agent.py` | 问答路由 | `answer_question_with_source()`：DLP 拦截 → 本地检索 → 外网 → 模型兜底；`_handle_meta_question()`（你是谁/外网FAQ/问候语）；`on_step` 决策路径回调 |
| `app/ingest.py` | 知识库管理 | `ingest_book()`（全量重建）、`ingest_add()`（增量）、`import_files()`（UI 导入）、`kb_list()/kb_delete()`（清单/删除） |
| `app/tools/search.py` | 检索与搜索 | `local_search()`（向量 + 重叠门控 + 文本回退）、`web_search()`（Tavily→DuckDuckGo→失败提示）、`_extract_primary_terms()`（中文问句取主语，提升召回） |
| `app/ui.py` | 桌面界面 | `ChatWindow`：聊天气泡、会话持久化（`conversations.json`）、导入/知识库管理、决策路径状态栏 |
| `tests/` | 测试 | `test_agent.py`（路由/DLP/历史/元问题）、`test_search.py`（检索/外网）、`test_ingest.py`、`test_runtime.py` |

## 快速开始

### 1. 安装 Ollama 并拉取模型

```bash
ollama pull qwen2.5:7b
ollama pull nomic-embed-text
ollama serve
```

> 若 `ollama` 不在 PATH，请把 Ollama 安装目录加入 PATH，或使用桌面版 Ollama 常驻。

### 2. 安装依赖

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows；macOS/Linux 用 source .venv/bin/activate
pip install -r requirements.txt
```

### 3. 构建本地知识库

将正文 `.txt`（或 `.md`）放入 `data/`（仅本地，不进 Git），然后：

```bash
python -m app.ingest
```

增量添加新资料（不用全量重建）：

```bash
python -m app.ingest --add data/新资料.md
```

### 4. 启动

```bash
python pdc_main.py    # 桌面界面（含 Ollama 检测）
python -m app.ui      # 或直接启动界面
python -m app.agent   # 命令行问答
```

## 打包为桌面 exe

```bash
pip install pyinstaller
python -m PyInstaller --noconfirm --clean --name PDC_Agent --windowed --onedir ^
  --collect-all chromadb --collect-all langchain_chroma --collect-all langchain_ollama ^
  --collect-submodules langchain --collect-submodules langchain_core --collect-submodules langchain_text_splitters ^
  --exclude-module torch --exclude-module sentence_transformers --exclude-module IPython --exclude-module jupyter ^
  --add-data "vector_store;vector_store" --add-data "data;data" --add-data ".env.example;." ^
  pdc_main.py
```

产物：`dist/PDC_Agent/PDC_Agent.exe`（双击启动）。首次启动会把内置向量库与正文复制到 `%LOCALAPPDATA%\PDC_Agent`；会话记录、导入资料等也存于该目录。依赖本机已启动的 Ollama，未启动时界面会弹出引导。

## 配置说明

复制 `.env.example` 为 `.env` 后按需修改：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `OLLAMA_MODEL` | `qwen2.5:7b` | 对话模型（8GB 显存推荐） |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama 服务地址 |
| `EMBEDDING_MODEL` | `nomic-embed-text` | 嵌入模型 |
| `BOOK_PATH` | `./data` | 正文目录 |
| `COLLECTION_NAME` | `three_body` | Chroma 集合名 |
| `TAVILY_API_KEY` | 空 | 配置后启用外网搜索（免费注册 https://tavily.com） |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `500` / `80` | 切片参数 |

## 测试

```bash
.venv\Scripts\python -m pytest -q
```

90 项测试全部离线运行（mock 大模型与网络），不依赖 Ollama 与外网。

## 常见问题

- **为什么提示"外网搜索不可用"？** 外网搜索需要联网调用 Tavily 接口并配置 `TAVILY_API_KEY`；大模型本身没有实时联网能力。在 `.env` 填好 Key 并重启即可。
- **断网能用吗？** 能。本地知识库 + 本地大模型 + 模型自身知识兜底，断网照常问答；实时信息（新闻/天气）才需要联网。
- **导入乱一点的文本可以吗？** 可以。`.txt/.md` 会自动识别编码并切块入库；严重乱码除外。
- **模型偶尔说错怎么办？** 7B 模型有局限。把准确资料导入知识库（界面「导入资料」），回答会更可靠、可溯源。
- **会泄露内部资料吗？** 不会。内部代号（水滴/智子/面壁计划等）一律不进入外网搜索，敏感索取请求直接拦截。

## 已知限制

- 7B 模型对细节可能"自由发挥"（幻觉），关键数据请以本地知识库为准。
- 实时信息需联网外网搜索；国内网络建议配置 Tavily Key（DuckDuckGo/百度等免费源通常不可达）。
- DLP 设计使内部代号类问题不进入外网，这是刻意的安全行为。

## 路线图

- [x] 本地 RAG 与离线模型兜底
- [x] 知识库导入 / 清单 / 删除 / 重建
- [x] 多轮对话记忆与会话管理
- [x] 现代深色桌面界面与 exe 打包
- [ ] 换更大模型 / 界面主题切换
- [ ] Web 内网门户版（FastAPI）

## 许可证

[MIT](LICENSE) © 2026 LIMING
