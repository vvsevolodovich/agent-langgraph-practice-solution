#!/usr/bin/env python3
"""Verify that the QA LangGraph agent is correctly configured."""

import sys
from pathlib import Path

ROOT = Path(__file__).parent

PASS = "\033[32m✓ PASS\033[0m"
FAIL = "\033[31m✗ FAIL\033[0m"

PLACEHOLDERS = {
    "lin_api_your_key_here",
    "ntn_your_key_here",
    "sk-ant-your_key_here",
    "lsv2_your_key_here",
}


def check(label: str, ok: bool, detail: str = "") -> bool:
    status = PASS if ok else FAIL
    line = f"  {status}  {label}"
    if detail:
        line += f"\n         {detail}"
    print(line)
    return ok


def section(title: str) -> None:
    print(f"\n{title}")
    print("-" * len(title))


def _env_vars(path: Path) -> dict[str, str]:
    """Parse KEY=value lines from an env file."""
    result: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            k, _, v = line.partition("=")
            result[k.strip()] = v.strip()
    return result


def verify_env() -> bool:
    section("Environment (.env)")
    results = []

    env_file = ROOT / ".env"
    exists = env_file.is_file()
    results.append(check(".env file exists", exists))
    if not exists:
        return False

    env = _env_vars(env_file)

    required = {
        "LINEAR_API_KEY": "Linear API key for fetching and commenting on tickets",
        "NOTION_API_KEY": "Notion API key for searching specs",
        "ANTHROPIC_API_KEY": "Anthropic API key for Claude LLM calls",
        "LANGCHAIN_API_KEY": "LangSmith API key for tracing",
        "LANGCHAIN_TRACING_V2": "LangSmith tracing flag",
        "LANGCHAIN_ENDPOINT": "LangSmith endpoint URL",
        "LANGCHAIN_PROJECT": "LangSmith project name",
    }

    for var, hint in required.items():
        value = env.get(var, "")
        present = bool(value) and value not in PLACEHOLDERS
        detail = f"({hint})" if not present else ""
        results.append(check(f"{var} set", present, detail))

    return all(results)


def verify_project() -> bool:
    section("Project files")
    results = []

    results.append(check("pyproject.toml exists", (ROOT / "pyproject.toml").is_file()))
    results.append(check("main.py exists", (ROOT / "main.py").is_file()))
    results.append(check("mcp_config.json exists", (ROOT / "mcp_config.json").is_file()))

    if (ROOT / "pyproject.toml").is_file():
        content = (ROOT / "pyproject.toml").read_text()
        deps = [
            ("langgraph", "langgraph"),
            ("langchain-anthropic", "langchain-anthropic"),
            ("langchain-mcp-adapters", "langchain-mcp-adapters"),
            ("langsmith", "langsmith"),
            ("python-dotenv", "python-dotenv"),
        ]
        for label, needle in deps:
            results.append(check(f'  dependency "{label}" declared', needle in content))

    return all(results)


def verify_agent_package() -> bool:
    section("qa_agent package")
    results = []

    pkg = ROOT / "qa_agent"
    results.append(check("qa_agent/ package exists", pkg.is_dir()))
    if not pkg.is_dir():
        return False

    for module in ("state.py", "config.py", "graph.py", "memory.py", "mcp_client.py"):
        results.append(check(f"  qa_agent/{module} exists", (pkg / module).is_file()))

    if (pkg / "state.py").is_file():
        content = (pkg / "state.py").read_text()
        results.append(check("  QAState defines ticket_id field", "ticket_id" in content))
        results.append(check("  QAState defines messages field", "messages" in content))
        results.append(check("  QAState defines approved field", "approved" in content))

    if (pkg / "graph.py").is_file():
        content = (pkg / "graph.py").read_text()
        nodes = ["extract", "notion_search", "generate", "self_review", "review", "publish"]
        for node in nodes:
            results.append(check(f'  graph includes "{node}" node', f'"{node}"' in content))
        results.append(check("  graph uses interrupt (human-in-the-loop)", "interrupt" in content or "interrupt_before" in content))

    if (pkg / "config.py").is_file():
        content = (pkg / "config.py").read_text()
        results.append(check("  Settings class defined", "class Settings" in content))
        results.append(check("  Settings.load() reads from env", "load_dotenv" in content or "os.getenv" in content))

    return all(results)


def verify_nodes() -> bool:
    section("qa_agent/nodes")
    results = []

    nodes_dir = ROOT / "qa_agent" / "nodes"
    results.append(check("qa_agent/nodes/ directory exists", nodes_dir.is_dir()))
    if not nodes_dir.is_dir():
        return False

    expected_files = [
        "extract.py", "notion.py", "generate.py",
        "review.py", "playwright.py", "publish.py",
    ]
    for filename in expected_files:
        results.append(check(f"  nodes/{filename} exists", (nodes_dir / filename).is_file()))

    fn_checks = [
        ("extract.py", "extract_node"),
        ("notion.py", "search_notion_node"),
        ("generate.py", "generate_test_cases_node"),
        ("review.py", "review_node"),
        ("playwright.py", "generate_playwright_node"),
        ("playwright.py", "publish_node"),
    ]
    for filename, fn_name in fn_checks:
        path = nodes_dir / filename
        if path.is_file():
            results.append(check(f"  {fn_name} defined in nodes/{filename}", fn_name in path.read_text()))

    return all(results)


def verify_tools() -> bool:
    section("qa_agent/tools")
    results = []

    tools_dir = ROOT / "qa_agent" / "tools"
    results.append(check("qa_agent/tools/ directory exists", tools_dir.is_dir()))
    if not tools_dir.is_dir():
        return False

    linear_path = tools_dir / "linear.py"
    exists = linear_path.is_file()
    results.append(check("  tools/linear.py exists", exists))
    if exists:
        content = linear_path.read_text()
        results.append(check("  get_linear_ticket tool defined", "get_linear_ticket" in content))
        results.append(check("  post_linear_comment tool defined", "post_linear_comment" in content))
        results.append(check("  uses LINEAR_API_KEY env var", "LINEAR_API_KEY" in content))

    return all(results)


def verify_mcp() -> bool:
    section("MCP configuration (mcp_config.json)")
    results = []

    import json

    mcp_file = ROOT / "mcp_config.json"
    if not mcp_file.is_file():
        results.append(check("mcp_config.json exists", False))
        return False

    try:
        data = json.loads(mcp_file.read_text())
    except json.JSONDecodeError as e:
        results.append(check("valid JSON", False, str(e)))
        return False

    results.append(check("notion server configured", "notion" in data))
    if "notion" in data:
        notion = data["notion"]
        results.append(check('  transport: "stdio"', notion.get("transport") == "stdio"))
        results.append(check("  command: npx", notion.get("command") == "npx"))

    return all(results)


def main() -> int:
    print("=== QA LangGraph Agent — solution verification ===")

    env_ok = verify_env()
    project_ok = verify_project()
    package_ok = verify_agent_package()
    nodes_ok = verify_nodes()
    tools_ok = verify_tools()
    mcp_ok = verify_mcp()

    section("Summary")
    check("Environment configured", env_ok)
    check("Project files in place", project_ok)
    check("qa_agent package complete", package_ok)
    check("Nodes implemented", nodes_ok)
    check("Tools implemented", tools_ok)
    check("MCP configured", mcp_ok)

    all_ok = all([env_ok, project_ok, package_ok, nodes_ok, tools_ok, mcp_ok])
    print()
    if all_ok:
        print("\033[32mAll checks passed.\033[0m")
    else:
        print("\033[31mSome checks failed — see details above.\033[0m")

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
