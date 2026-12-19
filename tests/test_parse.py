import agent

fence = chr(96) * 3
samples = [
    fence + "json\n{\"tool\": \"list_dir\", \"args\": {\"path\": \".\"}}\n" + fence,
    fence + "tool\n{\"tool\": \"write_file\", \"args\": {\"path\": \"a.txt\", \"content\": \"x\"}}\n" + fence,
    "{\"tool\": \"list_dir\", \"args\": {\"path\": \".\"}}",
    "这里是普通回答，没有工具调用。",
]
for s in samples:
    print(repr(agent._parse_tool(s)))
