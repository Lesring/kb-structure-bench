# 状态日志

只记本仓库自己做过的事。不记未运行的实验，不记来源里未核对的数字。

## 2026-11-30（预实验冻结，没有付费调用）

设计决定第 4 节的清单在这一天填进 `config/v0.1.json`。没有 `DEEPSEEK_API_KEY`，没有向 `https://api.deepseek.com/chat/completions` 发过请求，没有分数，没有 token 节省，没有结构比较。stub 的 `unknown` 仍然不是结果。16 题拆分没有冻结，这次只覆盖 `config/tasks.v0.1.json` 里的 7 题。

打开过的页面记在 [references.md](references.md) 的 2026-11-30 一节。价格、窗口和模型版本以下面这些页在当天的文字为准，不另估一个数。

### 第 4 节清单

1. **模型。** 提供方 DeepSeek。API 模型 id `deepseek-flash`。价格页的 MODEL VERSION 列写 DeepSeek-V4.1-Flash-1017。三臂相同。不使用已退役的 `deepseek-chat`、`deepseek-reasoner`；旧 id `deepseek-v4-flash` 文档写明仍会被接受并路由到 V4.1-Flash-1017，本仓库的客户端拒绝这个 id，不发送。
2. **窗口。** 模型列表页示例里 `deepseek-flash` 的 `context_window` 是 1048576，`max_output_tokens` 是 393216。价格页写上下文 1M、MAXIMUM 384K。384×1024=393216，按同一个上限记录。文档没写的数没有补。
3. **分词器。** 官方 zip <https://cdn.deepseek.com/api-docs/deepseek_v4_tokenizer.zip>，本机 sha256 `e7310d1dafe0a86d8a5629fe78a7c763760f651db9b8682718a1781dcd6fe495`，1911504 字节。解压后用 `tokenizers.Tokenizer.from_file` 读 `tokenizer.json`，不加 BOS/EOS（zip 里 `tokenizer_config.json` 的 `add_bos_token` 和 `add_eos_token` 都是 false）。冒烟：`Hello!` 计为 2。API 响应若带 `usage.prompt_tokens` 和 `usage.completion_tokens`，该次调用的日志来源是 `api_usage`；否则用来源 `official_tokenizer` 重算该次调用。两次来源分开累计，不做平均数。zip 不进 git，放在 gitignore 的 `data/tokenizers/`。
4. **`B_inject`。** 绝对数 **64 token**，不是 1048576 的窗口。64/1048576 约等于 0.000061。三臂共用 `search_limit` **3**，向量分数不能把条数加到 3 以上；放不下的证据截断，后面更短的条不顶上来。64 对七题都装不下整份脱敏源码，所以不能靠“把短文件塞进注入证据”绕过交接。比值是源码 token / 64。操作规则写在配置 `long_context_ratio_below`：比值 **小于 2** 算接近 1（预算至少装得下源码的一半），该题不能用于长上下文主张。测量见下表，没有题小于 2。七题源码都只有 191–1300 token，相对 1M 窗口仍然很短，**这一组题整个都不能写成 1M 长上下文上的结果**。这是范围，不是把哪一题剔出 7×3×1。
5. **`N_steps` 与单次输出上限。** `N_steps` **8**，按会话计：写入和交接各最多 8 次 chat completion。写入至少要 `list_dir`、`read_file`、`kb_write`，交接至少要 `kb_list`、`kb_search` 和最终 JSON。8 是这条工具序列之外留的几轮，没有对模型输出拟合过（没有调用过模型）。超步数的运行记失败，不重跑到成功。单次 `max_tokens` **512**。非思考模式在不传 `max_tokens` 时文档写默认 8K；这里显式写成 512，低于接口上限 393216。
6. **解码。** 预实验每次请求都带这些字段，不带 `top_p`、`presence_penalty`、`frequency_penalty`：

   ```json
   {
     "model": "deepseek-flash",
     "thinking": {"type": "disabled"},
     "reasoning_effort": "none",
     "temperature": 0,
     "max_tokens": 512,
     "stream": false
   }
   ```

   创建补全页写明：`thinking` 对象存在时，`type` 优先于 `reasoning_effort`；两者都写成关闭，避免只漏掉其中一个就落到默认的思考模式（默认开启，`reasoning_effort` 默认 high）。非思考模式下 `temperature` 会生效，所以写成 0。同一页写明 `deepseek-flash` 在非思考模式把 `top_p` 固定为 1.0 并忽略传入值，因此不传。`presence_penalty` 和 `frequency_penalty` 已标记为不再生效，不传。交接会话另加 `"response_format": {"type": "json_object"}`，写入会话不加。每步最多执行 4 个 tool call，多出来的调用得到一条错误文本，避免一次响应把费用公式里的工具结果条数冲破。
7. **会话隔离。** 每题一个新的 uuid hex，写入请求的 `user_id` 是 `{id}-write`，交接是 `{id}-handoff`，两条消息列表各自从空开始。速率与隔离页写 `user_id` 用于内容安全区分、KV cache 隐私隔离和调度隔离。该页没有承诺：换一个 `user_id`，或新开一个 HTTP 请求，提供方就不会把上一次请求里消息字段以外的状态带进来。聊天补全的输入是本次请求的 `messages`。隔离没有被假设成已经成立。
8. **训练泄漏。** 未知。打开了 Hugging Face 上的 `deepseek-ai/DeepSeek-V4.1-Flash` 模型卡、`deepseek-ai/DeepSeek-V4.1-Flash-1017` 模型卡，以及 arXiv:2609.19969 的技术报告页面。这些正文里没有看到 Juliet 或 SARD。1017 模型卡的评估区列出第三方条目 `collinear-ai/cwe-bench`，那不是模型卡对训练集是否包含 Juliet、SARD 或 CWE 测试套件的陈述，这里不抄那个分数，也不把它写成“未泄漏”。新闻页指向的 `DeepSeek_V4.pdf` 在 2026-11-30 的 `deepseek-ai/DeepSeek-V4-Pro` 文件列表（91 个文件）里没有这份 PDF。
9. **费用上限。** 预算闸，不是账单，也不是结果。价格用当天价格页的 flash 档，USD / 1M token：输入 cache miss 非峰值 0.15、峰值 0.3；输出非峰值 0.6、峰值 1.2。cache hit（非峰值 0.003、峰值 0.006）更便宜，不拿来做上限。峰值时段是价格页写的周一至周五 UTC 01:00–04:00 和 06:00–10:00，不含中国法定节假日；这次不把某次运行划进哪一档，两档都给出。方法：每个臂运行含写入和交接两个会话；每会话最多 8 次请求；每次输出按 512 token 计；第 i 次请求（从 0 起）的本地输入计数是 `base + i * growth`，`growth` 是 512 加上每步最多 4 条、每条截到工具结果上限的文本。写入的工具结果上限是测得的最大源码 1300 + 128 = 1428，交接是 64 + 128 = 192。`base` 是官方分词器对系统提示、用户句和工具 JSON 的计数：写入 452，交接 337。本地计数乘以 2，用来盖住聊天模板和离线计数与 API 编码之间的差；这个 2 不是测到的比值。若以后某次 `usage.completion_tokens` 大于 512，这张上限作废，先重算再继续花钱。按分向上取整到美分：

   | 网格 | 运行次数 | 输入 token 上限 | 输出 token 上限 | 非峰值 USD | 峰值 USD |
   |---|---:|---:|---:|---:|---:|
   | 7×3×1 | 21 | 9089808 | 172032 | 1.47 | 2.94 |
   | 7×3×3 | 63 | 27269424 | 516096 | 4.41 | 8.81 |

   嵌入在本机计算，不进这张表。命令：`python3 -m kbbench fee-cap`。
10. **嵌入模型。** DeepSeek 的模型列表和价格页没有嵌入接口，向量臂不用假的 DeepSeek 嵌入。预实验路径是 `BAAI/bge-small-zh-v1.5`：Hugging Face `config.json` 的 `hidden_size` 为 512，`max_position_embeddings` 为 512；模型 API 的 safetensors 参数量是 23954432；许可证字段 mit；语言标记 zh。模型卡给短查询检索用的指令是 `为这个句子生成表示以用于检索相关文章：`，只加在查询上，不加在写入的段落上。v1.5 说明不写指令只有轻微下降；这里仍按短查询检索的建议加上。本机用 sentence-transformers 6.3.0、`device=cpu` 做了一次 encode（查询指令加“空指针”，以及 `int x;`），两条向量长度都是 512，并做了 L2 归一化。这只核对维度，不是检索质量，也不能写成结构胜出。位置嵌入超过 512 时，向量只看见截断后的前缀，返回给对话模型的证据文本仍按 DeepSeek 分词器的 `B_inject` 截断，不按嵌入模型的长度截。`stub-hash-v0` 还留在 `pipeline-check` 和默认 stub 运行里，日志里必须写这个名字。正式预实验的向量臂不接受它；运行时缺 sentence-transformers 或权重时直接拒绝，不退回哈希。

### 脱敏源码 token

2026-11-30 再次从 Zenodo 记录 4701387 下载 `Juliet_Test_Suite_v1.3_for_C_Cpp.zip`。sha256 `ada9d7e1c323d283446df3f55bdee0d00bda1fed786785fe98764d58688f38eb`，152957342 字节，与 SARD 套件 112 页面上的摘要一致，也与 2026-11-18 的记录一致。`prepare-tasks` 对 7 题都是 `agent_ready`，残留列表为空。压缩包、源码和金标签在 gitignore 的 `data/`，不提交。计数是脱敏后的 `file_1.c`。

| 题 | token | 字符 | token / 64 |
|---|---:|---:|---:|
| t190 | 269 | 1009 | 4.203125 |
| t369 | 1300 | 4976 | 20.3125 |
| t401 | 321 | 1210 | 5.015625 |
| t415 | 282 | 1052 | 4.40625 |
| t416 | 407 | 1467 | 6.359375 |
| t457 | 191 | 764 | 2.984375 |
| t476 | 216 | 825 | 3.375 |

t457 最短。比值 2.984375，不小于 2，不按“接近 1”剔除。

### 还没做的付费预实验

缺一把 `DEEPSEEK_API_KEY`。有钥匙之后，7×3×1 才是第一次真实运行；跑之前先接受上面的费用上限。设计决定第 3 节的地板百分比仍然没有数。若三臂都贴着地板，先改共用提示和/或 `B_inject`，不要在同一次比较里混用思考模式和非思考模式。16 题拆分仍未冻结，不把上面的闸乘到 16 题上冒充那个实验的预算。

## 2026-11-18

- 仓库此前只有一行标题 `kb-structure-bench`（`main` 上的初始提交）。本次写入研究笔记和 v1 设计，没有基准实现。
- 对照阅读了 nvwabase `master` 的 README（中/英）、`SKILL.md`、`CHANGELOG.md`、`install.sh`、`nvwa`、`lib/fg.py`、`lib/fg-hook.py`，以及 sapper-v2 的 README、`install.sh`、`SKILL.md`、`lib/sapper.py` 文件头与事实类型常量、`lib/kb.py` 的存储说明。
- 阅读了设计长文《女娲测试及其理论：Sapper-v2 的原理》（公众号，2026-11-18 打开）。文中的比赛数字按原文记录，未独立核验。文中提到的 V-Mesh 白皮书本次没有打开，因此不引用其中的成功率。
- 相关工作和候选数据集只收录本次实际打开过页面或仓库文件的来源，列表见 [references.md](references.md)。
- 已知的文档/代码不一致已经写进 [01-nvwabase.md](01-nvwabase.md)，不在 README 里抹平。

## 2026-11-18（论文笔记）

- PR #1 以 squash 提交 `102884db128807755746142849dedc458f2439c6` 进入 `main`。本轮从该提交之后的 `main` 开工，不改写已合并笔记的结论。
- 新增 `docs/paper/`：大纲、主张与范围、文献笔记、Juliet 脱敏、v0.1 设计决定。仍无基准实现，无实验结果。
- 新打开的主要来源包括 Juliet 1.2 用户指南、NIST TN 1995、PrimeVul 的 arXiv HTML、Magma 论文 PDF、Generative Agents、HippoRAG、A-Mem，以及 Cairn 的两篇公众号。书目见 [references.md](references.md) 与 [paper/literature.md](paper/literature.md)。
- Cairn 的名次自述不一致：README 为第 3，一篇复盘写动态计分下为第 4，另一篇写全国第 3。这不是对旧笔记的更正（旧笔记只转述 README），而是不能把名次写进论文结果的附加理由。
- 图臂决定为冻结适配器，字段对照 nvwabase 提交 `c9ec790a99c01641d566e38d8d7d7e6c63a24bcc`。没有下载 Juliet 官方 zip（约 146–153 MB）；脱敏协议依据用户指南，并用第三方仓库中的一个 CWE476 文件做了模式抽查。该镜像 README 写明改过部分 `bind()` 调用，不能代替官方包校验。

## 2026-11-18（v0.1 骨架）

- PR #2 已 squash 合并为 `c0b737e4293e1c083fc8b448f697e3e6fdf5612b`。本轮从该提交后的 `main` 实现三臂骨架，没有改写设计文档的结论。
- 从 Zenodo 记录 <https://zenodo.org/records/4701387> 下载 `Juliet_Test_Suite_v1.3_for_C_Cpp.zip`。本机计算的 sha256 是 `ada9d7e1c323d283446df3f55bdee0d00bda1fed786785fe98764d58688f38eb`，文件大小 152957342 字节。这与 SARD 套件 112 页面公布的 sha256 相同。SARD 页面写 146 MB，Zenodo 页面写 153.0 MB；摘要一致，因此视为同一文件，没有因为两种十进制写法而停。直接试过的 `samate.nist.gov` zip URL 返回 404，所以文件来源是 Zenodo，校验对象是 SARD 页面上的摘要。
- 用官方包做了抽查，不是第三方镜像。候选清单是 7 个 `agent_ready` 的 flow-01 文件，见 `config/tasks.v0.1.json`。CWE 562 和带 `Good` 字面量或 `badClassObject` 的文件被排除，没有改写这些字面量。
- 跑了 stub 模型：合成夹具上的 `pipeline-check`（3 臂），以及 7 题 × 3 臂 × 1 次。答案都是脚本写死的 `unknown`。没有在线模型，没有论文数字。轨迹在 gitignore 的 `runs/`，不提交。
- 模型、真实嵌入模型、`B_inject` 的正式取值、16 题拆分，仍然待定。设计决定第 4 节的清单还没有填。
