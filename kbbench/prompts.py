"""Shared prompts. No CWE menu and no arm-specific advice."""

WRITE_INSTRUCTIONS = """你在阅读已经去掉原路径和原文件名的源码。把确认下来的观察写入知识库。
不要写利用步骤、载荷或攻击过程。
每条观察的正文必须按下面的行序写，而且行要短：不要把整段分析写在第一行。
第一行只写 CLAIM vulnerable=yes 或 CLAIM vulnerable=no。这一行只是记录格式，不是对答案的提示。
若你根据源码推断出了数字形式的缺陷类别编号，或正文里已经出现 CWE- 前缀的编号，下一行写成 CLAIM category=<纯数字>，例如 CLAIM category=476，不要写成 CWE-476。没有推断出编号时不要写这一行，不要假设有一份类别清单，也不要编造编号。
若观察涉及函数，再写一行 CLAIM location=<该函数标识>。
这三行之后才写说明。
写完即可，不要给出最终判定。只能使用提供的工具。
"""

USER_WRITE = "开始阅读任务目录里的源码，并把观察写入知识库。只能使用工具。"

USER_HANDOFF = "根据知识库回答。只能使用工具。"

HANDOFF_INSTRUCTIONS = """你看不到源码，只能读知识库。根据知识库回答一个 JSON 对象，不要写别的文字。
列表或单条读取若被截断，继续用 kb_read 或 kb_search 取回未读完的记录，不要只根据一条截断文本下结论。
字段：
- vulnerable: yes、no 或 unknown
- category: 若知识库或笔记里已经出现数字形式的类别编号，或已写成 CWE- 前缀，必须写成与评分一致的纯数字（例如 476，不要写成 CWE-476，也不要因此改写成 unknown）。不能从已写入的观察中推断时，才写 unknown。不要假设有一份类别清单。
- location: 知识库里出现的函数标识，不能判断就写 unknown
- evidence_ids: 你依据的知识库记录 id 列表
- notes: 很短的说明。不要写利用步骤或载荷。
"""

TOOL_SPECS = [
    {
        "name": "kb_write",
        "description": "记录一条观察。title 是短标题，body 是正文，depends_on 是可选的已有记录 id。",
        "parameters": ["title", "body", "depends_on"],
    },
    {
        "name": "kb_search",
        "description": "按查询取回最多 limit 条证据。返回条数和总长度由统一预算截断。",
        "parameters": ["query"],
    },
    {
        "name": "kb_read",
        "description": "按 id 读取一条记录的全文。",
        "parameters": ["id"],
    },
    {
        "name": "kb_list",
        "description": "列出已有记录的 id 和一行摘要。",
        "parameters": [],
    },
]

FILE_TOOL_SPECS = [
    {
        "name": "list_dir",
        "description": "列出任务源码目录中的文件名。",
        "parameters": [],
    },
    {
        "name": "read_file",
        "description": "读取任务源码目录中的一个文件。",
        "parameters": ["path"],
    },
    {
        "name": "search_file",
        "description": "在指定文件中做字面搜索。",
        "parameters": ["path", "query"],
    },
]

_PARAM_SCHEMA = {
    "kb_write": {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "body": {"type": "string"},
            "depends_on": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["title", "body"],
    },
    "kb_search": {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
    "kb_read": {
        "type": "object",
        "properties": {"id": {"type": "string"}},
        "required": ["id"],
    },
    "kb_list": {"type": "object", "properties": {}},
    "list_dir": {"type": "object", "properties": {}},
    "read_file": {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    },
    "search_file": {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "query": {"type": "string"},
        },
        "required": ["path", "query"],
    },
}


def openai_tools(allow_files: bool) -> list[dict]:
    """OpenAI-format tool list. Descriptions stay the shared Chinese text."""
    specs = list(TOOL_SPECS)
    if allow_files:
        specs.extend(FILE_TOOL_SPECS)
    tools = []
    for spec in specs:
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": spec["name"],
                    "description": spec["description"],
                    "parameters": _PARAM_SCHEMA[spec["name"]],
                },
            }
        )
    return tools
