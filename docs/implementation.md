# 实现说明

这是 v0.1 的可运行骨架，不是论文结果。三臂共用 `kbbench.budget.cap_evidence`：先按该臂自己的顺序取回，再按同一个 `limit` 和同一个预算截断；放不下的那条被截断，后面更短的条不会顶上来。stub 路径的预算是字符。预实验路径的预算是官方分词器上的 token。

## 图臂

`kbbench/arms/recall.py` 复制了 nvwabase `lib/fg.py` 在提交 `c9ec790a99c01641d566e38d8d7d7e6c63a24bcc` 的 token 重叠打分（MIT）。进程内写 JSON，不调用 `fgc dispatch`。类型化事实没有加进去。

## 向量臂与笔记臂

`pipeline-check` 和默认的 `run` / `batch` 仍用名为 `stub-hash-v0`、32 维的确定性哈希。它不是嵌入模型，日志里必须写成这个名字。

预实验的向量臂是 `BAAI/bge-small-zh-v1.5`，512 维，本机 CPU。查询前加上模型卡里的中文检索指令，段落不加。嵌入质量只记在附录，不写成结构胜出。权重不进 git。缺运行时或权重时，正式路径拒绝运行，不退回 `stub-hash-v0`。笔记臂仍是单个 `NOTES.md`，搜索是子串。

## 模型

`config/v0.1.json` 的 `model` 是 `deepseek-flash`（服务版本 DeepSeek-V4.1-Flash-1017）。这不再让命令直接失败。默认 `run` 和 `batch` 仍走 stub，用 `pipeline_check_placeholders` 的字符预算。`KBBENCH_MODEL=stub-model` 同样走 stub。

`KBBENCH_MODEL=deepseek-flash` 或 `--live` 才构造 DeepSeek 客户端。没有 `DEEPSEEK_API_KEY` 时命令退出，说明没有发送请求。退役 id `deepseek-chat`、`deepseek-reasoner`、`deepseek-v4-flash` 会被拒绝。请求体、当前的 `B_inject`（2026-12-01 确认为 95 token）、步数、输出上限和费用上限写在 [status.md](status.md)。轨迹里每次模型调用单独标明 `api_usage` 或 `official_tokenizer`，两种来源不做平均数。stub 轨迹的 `token_count_source` 仍是 `unset_tokenizer_char_proxy`。

## Juliet

下载与校验见 [status.md](status.md)。官方压缩包放在 gitignore 的 `data/juliet/`，不提交源码。

```bash
python3 -m kbbench hash-zip --zip data/juliet/Juliet_Test_Suite_v1.3_for_C_Cpp.zip
python3 -m kbbench prepare-tasks \
  --zip data/juliet/Juliet_Test_Suite_v1.3_for_C_Cpp.zip \
  --tasks config/tasks.v0.1.json \
  --out data/tasks
python3 -m kbbench fetch-tokenizer
python3 -m kbbench measure-tokens
python3 -m kbbench fee-cap
python3 -m kbbench pipeline-check --config config/v0.1.json
python3 -m kbbench run --task-id t190 --arm graph --source-dir data/tasks/agent/t190
```

`fetch-tokenizer` 下载官方分词器 zip 并核对 sha256。`fee-cap` 只打印预算闸。下面这条才会在有钥匙时访问 API，没有钥匙时退出且不发送请求：

```bash
DEEPSEEK_API_KEY=... python3 -m kbbench run --live \
  --task-id t190 --arm graph --source-dir data/tasks/agent/t190
```

向量臂的正式路径还需要本机安装 `tokenizers` 和 `sentence-transformers`，并让 `BAAI/bge-small-zh-v1.5` 的权重可被 sentence-transformers 读到。测试用模拟 HTTP，不需要钥匙，也不需要权重。

`prepare-tasks` 把脱敏后的 `file_1.c` 放进 `data/tasks/agent/<id>/`，把金标签放进 `data/tasks/gold/`。金标签不在 agent 目录里。

批量 stub 运行：

```bash
python3 -m kbbench batch --manifest config/batch.stub.json --config config/v0.1.json --out runs/stub-batch
```

`config/batch.stub.json` 要在 `prepare-tasks` 之后才有 `source_dir`。下面的文件是占位，路径指向 `data/tasks`。没有模型密钥时不要把 stub 的 `unknown` 答案写成结构比较。`--live` 的批量运行使用冻结后的 token 预算，并且在缺钥匙时同样拒绝。

## 预实验限制

每题新的 `user_id` 只是日志里的会话标识，加上文档里写明的 KV cache 隐私隔离。提供方没有承诺历史不会进入下一次请求。思考模式在这次冻结里关闭；若确认跑后三臂都还在地板上，按设计决定第 3 节和第 3.1 节处理，不要在同一次比较里混进思考模式。七题源码都不超过 1300 token，不能写成 1M 长上下文实验。

2026-11-30 的 7×3×1 付费预实验已经跑完，测量见 [status.md](status.md)。确认跑（同一 7 题，新提示与 `B_inject=95`）必须在非峰值窗口启动。工作日高峰是 Asia/Shanghai 09:00–12:00 和 14:00–18:00。不要覆盖已有轨迹目录。从本仓库根目录：

```bash
python3 -m kbbench fee-cap --config config/v0.1.json
python3 -m kbbench batch --live \
  --config config/v0.1.json \
  --manifest config/batch.v0.1-7x3x1.json \
  --out runs/confirm-7x3x1-20261201
```

需要已安装官方分词器、已 `prepare-tasks` 的 `data/tasks/agent/t*`，以及环境变量 `DEEPSEEK_API_KEY`。不要在命令或日志里打印钥匙。

## 官方文件抽查（2026-11-18）

抽查的是 Zenodo 压缩包里的成员，不是第三方镜像。脱敏后用泄漏词表再扫一遍。

| 官方成员 | 结果 |
|---|---|
| `CWE476_...__char_01.c` | 预处理块已去掉。残留字符串 `Good`。不进入任务清单 |
| `CWE476_...__char_51a.c` | 同上，残留 `Good` |
| `CWE476_...__char_51b.c` | 无残留，但这个文件单独没有 flawed 函数。不单独成题 |
| `CWE563_..._01_bad.cpp` / `_good1.cpp` | 残留标识符 `badClassObject` / `goodClassObject`。不进入任务清单 |
| `CWE480_...__basic_01.c` | 残留 `staticStringBad` / `staticStringGood` |
| `CWE562_...__return_buf_01.c` | 残留 `helperBad` / `helperGood1`。CWE 562 整类没有放进清单 |
| CWE 190、369、401、415、416、457 的第一条 flow-01，以及 CWE 476 的 `binary_if_01.c` | `agent_ready`，没有做字面量改写 |

因此候选清单是 7 题，写在 `config/tasks.v0.1.json`。设计文档里的 16 题拆分仍未冻结：Juliet 的 flow-01 文件同时包含有缺陷和无缺陷函数，本实现按脱敏笔记把标签做成“脱敏后的缺陷函数 id + 从原路径解析的 CWE”，而不是把文件拆成两题。
