"""AutoGen's McpWorkbench can see and call the DataPilot tools. No network."""

from __future__ import annotations

import json

import pytest

from app.inspect_data import materialize_dataset
from app.mcp_client import workbench_for
from app.sandbox import work_dir_for
from tests.conftest import sample_csv


@pytest.mark.asyncio
async def test_workbench_lists_and_calls_the_tools():
    work = work_dir_for("mcp-tools")
    materialize_dataset(sample_csv(), work)
    async with workbench_for(work / "sales.csv", work) as workbench:
        tools = await workbench.list_tools()
        names = sorted(tool["name"] if isinstance(tool, dict) else tool.name for tool in tools)
        assert names == [
            "execute_python",
            "inspect_dataset",
            "list_artifacts",
            "read_artifact",
            "search_past_analyses",
        ]
        inspected = json.loads((await workbench.call_tool("inspect_dataset", {})).to_text())
        assert "category" in inspected["columns"]
        failed = json.loads(
            (
                await workbench.call_tool(
                    "execute_python",
                    {
                        "code": "import pandas as pd\ndf = pd.read_csv('sales.csv')\nprint(df['unitprice'].sum())\n",
                        "filename": "attempt_1.py",
                    },
                )
            ).to_text()
        )
        assert failed["exit_code"] != 0
        assert "KeyError" in failed["output"] or "unitprice" in failed["output"]
        ran = json.loads(
            (
                await workbench.call_tool(
                    "execute_python",
                    {"code": "print('sandbox-ok')\n", "filename": "ping.py"},
                )
            ).to_text()
        )
        assert ran["exit_code"] == 0
        assert "sandbox-ok" in ran["output"]
        files = json.loads((await workbench.call_tool("list_artifacts", {})).to_text())
        assert any(item["filename"] == "ping.py" for item in files)
        memory = json.loads((await workbench.call_tool("search_past_analyses", {"query": "sales"})).to_text())
        assert memory["enabled"] is False
