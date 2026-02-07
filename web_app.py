import json
from typing import Any, Dict, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from client import MCPClient

app = FastAPI()
app.mount("/static", StaticFiles(directory="web"), name="static")


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    with open("web/index.html", "r", encoding="utf-8") as f:
        return HTMLResponse(f.read())


class SessionState:
    def __init__(self):
        self.client: Optional[MCPClient] = None
        self.connected: bool = False


def _extract_text(content_list: Any) -> str:
    if not content_list:
        return ""
    parts = []
    for item in content_list:
        text = getattr(item, "text", None)
        if text is not None:
            parts.append(text)
        else:
            parts.append(str(item))
    return "\n".join(parts)


def _extract_json_text(content_list: Any) -> Dict[str, Any]:
    text = _extract_text(content_list)
    if not text:
        return {}
    return json.loads(text)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    state = SessionState()

    try:
        while True:
            raw = await ws.receive_text()
            payload = json.loads(raw)
            msg_type = payload.get("type")

            if msg_type == "connect":
                if state.client and state.connected:
                    await ws.send_json(
                        {"type": "error", "message": "Already connected."}
                    )
                    continue

                server_path = payload.get("server_path")
                offline = bool(payload.get("offline"))
                model = payload.get("model") or "claude-sonnet-4-20250514"

                if not server_path:
                    await ws.send_json(
                        {"type": "error", "message": "server_path is required."}
                    )
                    continue

                state.client = MCPClient(offline=offline, model=model)
                try:
                    await state.client.connect_to_server(server_path)
                    state.connected = True
                    tools = [
                        {
                            "name": t.name,
                            "description": t.description,
                            "input_schema": t.inputSchema,
                        }
                        for t in state.client.tools
                    ]
                    await ws.send_json({"type": "status", "message": "Connected."})
                    await ws.send_json({"type": "tools", "tools": tools})
                except Exception as exc:
                    await ws.send_json(
                        {"type": "error", "message": f"Connect failed: {exc}"}
                    )
                    if state.client:
                        await state.client.cleanup()
                        state.client = None
                        state.connected = False

            elif msg_type == "query":
                if not state.client or not state.connected:
                    await ws.send_json(
                        {"type": "error", "message": "Not connected."}
                    )
                    continue
                text = payload.get("text", "")
                if not text.strip():
                    continue
                try:
                    response = await state.client.process_query(text)
                    await ws.send_json(
                        {"type": "response", "text": response, "query": text}
                    )
                except Exception as exc:
                    await ws.send_json(
                        {"type": "error", "message": f"Query failed: {exc}"}
                    )

            elif msg_type == "disconnect":
                if state.client:
                    await state.client.cleanup()
                await ws.send_json({"type": "status", "message": "Disconnected."})
                state.client = None
                state.connected = False

            elif msg_type == "auto_pr":
                if not state.client or not state.connected:
                    await ws.send_json(
                        {"type": "error", "message": "Not connected."}
                    )
                    continue

                repo_path = payload.get("repo_path")
                branch_name = payload.get("branch_name")
                commit_message = payload.get("commit_message")
                pr_title = payload.get("pr_title")
                pr_body = payload.get("pr_body")
                base = payload.get("base") or "main"
                check_commands = payload.get("check_commands") or []
                fix_instructions = payload.get("fix_instructions") or ""

                if not repo_path or not branch_name:
                    await ws.send_json(
                        {
                            "type": "error",
                            "message": "repo_path and branch_name are required.",
                        }
                    )
                    continue

                try:
                    # Create branch
                    await state.client.session.call_tool(
                        "create_branch",
                        {
                            "repo_path": repo_path,
                            "branch_name": branch_name,
                            "base": base,
                        },
                    )

                    # Run checks (capture)
                    check_result = None
                    if check_commands:
                        check_result = await state.client.session.call_tool(
                            "run_commands_capture",
                            {
                                "repo_path": repo_path,
                                "commands": check_commands,
                            },
                        )

                    # If any failures, try to fix with Claude
                    if check_result:
                        parsed = _extract_json_text(check_result.content)
                        failed = [
                            r for r in parsed.get("results", [])
                            if r.get("returncode", 0) != 0
                        ]
                        if failed:
                            if state.client.offline:
                                await ws.send_json(
                                    {
                                        "type": "error",
                                        "message": "Checks failed and offline mode is enabled.",
                                    }
                                )
                                continue

                            # Ask Claude for a patch
                            prompt = (
                                "You are an expert engineer. Fix the issues below. "
                                "Return ONLY a unified diff patch (no markdown).\\n\\n"
                                f"Repo: {repo_path}\\n"
                                f"Commands: {check_commands}\\n"
                                f"Failures: {json.dumps(failed, indent=2)}\\n"
                                f"Notes: {fix_instructions}\\n"
                            )

                            response = state.client.anthropic.messages.create(
                                model=state.client.model,
                                max_tokens=1200,
                                messages=[{"role": "user", "content": prompt}],
                            )
                            patch = _extract_text(response.content)

                            await state.client.session.call_tool(
                                "apply_patch",
                                {"repo_path": repo_path, "patch": patch},
                            )

                            # Re-run checks
                            recheck = await state.client.session.call_tool(
                                "run_commands_capture",
                                {
                                    "repo_path": repo_path,
                                    "commands": check_commands,
                                },
                            )
                            re_parsed = _extract_json_text(recheck.content)
                            still_failed = [
                                r
                                for r in re_parsed.get("results", [])
                                if r.get("returncode", 0) != 0
                            ]
                            if still_failed:
                                await ws.send_json(
                                    {
                                        "type": "error",
                                        "message": "Fix applied, but checks still failing.",
                                    }
                                )
                                continue

                    # Commit, push, PR
                    if not commit_message:
                        commit_message = f"Fix: {branch_name}"
                    if not pr_title:
                        pr_title = commit_message
                    if pr_body is None:
                        pr_body = ""

                    await state.client.session.call_tool(
                        "commit_all",
                        {"repo_path": repo_path, "message": commit_message},
                    )
                    await state.client.session.call_tool(
                        "push_branch",
                        {"repo_path": repo_path, "branch_name": branch_name},
                    )
                    pr = await state.client.session.call_tool(
                        "open_pr",
                        {
                            "repo_path": repo_path,
                            "title": pr_title,
                            "body": pr_body,
                            "base": base,
                            "head": branch_name,
                        },
                    )
                    pr_data = _extract_json_text(pr.content)
                    await ws.send_json(
                        {"type": "pr", "data": pr_data}
                    )

                except Exception as exc:
                    await ws.send_json(
                        {"type": "error", "message": f"Auto PR failed: {exc}"}
                    )

            else:
                await ws.send_json(
                    {"type": "error", "message": f"Unknown message type: {msg_type}"}
                )

    except WebSocketDisconnect:
        if state.client:
            await state.client.cleanup()
    except Exception:
        if state.client:
            await state.client.cleanup()
        await ws.close()
