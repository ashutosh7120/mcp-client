import asyncio
from typing import Optional
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()  # load environment variables from .env


class MCPClient:
    def __init__(self, offline: bool = False, model: str = "claude-sonnet-4-20250514"):
        # Initialize session and client objects
        self.session: Optional[ClientSession] = None
        self.exit_stack = AsyncExitStack()
        self.anthropic = Anthropic()
        self.stdio = None
        self.write = None
        self.offline = offline
        self.model = model
        self.tools = []

    async def connect_to_server(self, server_script_path: str):
        """Connect to an MCP server

        Args:
            server_script_path: Path to the server script (.py or .js)
        """
        is_python = server_script_path.endswith('.py')
        is_js = server_script_path.endswith('.js')
        if not (is_python or is_js):
            raise ValueError("Server script must be a .py or .js file")

        command = "python" if is_python else "node"
        server_params = StdioServerParameters(
            command=command,
            args=[server_script_path],
            env=None,
        )

        stdio_transport = await self.exit_stack.enter_async_context(
            stdio_client(server_params)
        )
        self.stdio, self.write = stdio_transport
        self.session = await self.exit_stack.enter_async_context(
            ClientSession(self.stdio, self.write)
        )

        await self.session.initialize()

        # List available tools
        response = await self.session.list_tools()
        self.tools = response.tools
        print("\nConnected to server with tools:", [tool.name for tool in self.tools])

    async def process_query(self, query: str) -> str:
        """Process a query using Claude and available tools."""
        if query.strip().lower() == "help":
            return await self._format_tools()
        if self.offline:
            return await self._process_query_offline(query)

        messages = [
            {
                "role": "user",
                "content": query,
            }
        ]

        if not self.tools:
            response = await self.session.list_tools()
            self.tools = response.tools

        available_tools = [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.inputSchema,
            }
            for tool in self.tools
        ]

        # Initial Claude API call
        try:
            response = self.anthropic.messages.create(
                model=self.model,
                max_tokens=1000,
                messages=messages,
                tools=available_tools,
            )
        except Exception as exc:
            return (
                "Anthropic request failed. If you have no credits, run with "
                "`--offline` to call tools directly.\n"
                f"Error: {exc}"
            )

        # Process response and handle tool calls
        final_text = []

        assistant_message_content = []
        for content in response.content:
            if content.type == 'text':
                final_text.append(content.text)
                assistant_message_content.append(content)
            elif content.type == 'tool_use':
                tool_name = content.name
                tool_args = content.input

                # Execute tool call
                result = await self.session.call_tool(tool_name, tool_args)
                final_text.append(
                    f"[Calling tool {tool_name} with args {tool_args}]"
                )

                assistant_message_content.append(content)
                messages.append(
                    {
                        "role": "assistant",
                        "content": assistant_message_content,
                    }
                )
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": content.id,
                                "content": result.content,
                            }
                        ],
                    }
                )

                # Get next response from Claude
                response = self.anthropic.messages.create(
                    model=self.model,
                    max_tokens=1000,
                    messages=messages,
                    tools=available_tools,
                )

                final_text.append(response.content[0].text)

        return "\n".join(final_text)

    async def _format_tools(self) -> str:
        import json

        if not self.tools:
            response = await self.session.list_tools()
            self.tools = response.tools

        lines = ["Available tools:"]
        for tool in self.tools:
            schema = json.dumps(tool.inputSchema, indent=2, sort_keys=True)
            lines.append(f"- {tool.name}: {tool.description or ''}")
            lines.append(schema)
        return "\n".join(lines)

    async def _process_query_offline(self, query: str) -> str:
        """Call tools directly without Anthropic.

        Input formats:
        - tool_name {json}
        - tool_name key=value key2=value2
        """
        query = query.strip()
        if not query:
            return "Empty query."
        if query.lower() == "help":
            return await self._format_tools()

        try:
            tool_name, raw_args = query.split(" ", 1)
        except ValueError:
            tool_name, raw_args = query, ""

        tool_args = {}
        raw_args = raw_args.strip()
        if raw_args:
            if raw_args.startswith("{") and raw_args.endswith("}"):
                import json

                tool_args = json.loads(raw_args)
            else:
                parts = raw_args.split()
                for part in parts:
                    if "=" not in part:
                        raise ValueError(
                            "Invalid arg format. Use key=value or JSON."
                        )
                    key, value = part.split("=", 1)
                    tool_args[key] = value

        result = await self.session.call_tool(tool_name, tool_args)
        return f"{tool_name} -> {self._format_tool_result(result.content)}"

    def _format_tool_result(self, content) -> str:
        import json

        if content is None:
            return ""
        if isinstance(content, list):
            parts = []
            for item in content:
                text = getattr(item, "text", None)
                if text is None:
                    parts.append(str(item))
                    continue
                try:
                    parsed = json.loads(text)
                    parts.append(json.dumps(parsed, indent=2, sort_keys=True))
                except Exception:
                    parts.append(text)
            return "\n".join(parts)
        return str(content)

    async def chat_loop(self):
        """Run an interactive chat loop"""
        print("\nMCP Client Started!")
        print("Type your queries or 'quit' to exit.")
        print("Type 'help' to list tools.")

        while True:
            try:
                query = input("\nQuery: ").strip()
                if not query:
                    continue
                if query.lower() == 'quit':
                    break

                response = await self.process_query(query)
                print("\n" + response)

            except Exception as e:
                print(f"\nError: {str(e)}")

    async def cleanup(self):
        """Clean up resources"""
        await self.exit_stack.aclose()


async def main():
    import sys

    if len(sys.argv) < 2:
        print("Usage: python client.py <path_to_server_script> [--offline] [--model MODEL]")
        sys.exit(1)

    offline = "--offline" in sys.argv
    model = "claude-sonnet-4-20250514"
    if "--model" in sys.argv:
        try:
            model = sys.argv[sys.argv.index("--model") + 1]
        except Exception:
            print("Usage: python client.py <path_to_server_script> [--offline] [--model MODEL]")
            sys.exit(1)

    server_path = next(
        (
            arg
            for arg in sys.argv[1:]
            if arg not in {"--offline", "--model", model}
        ),
        None,
    )
    if not server_path:
        print("Usage: python client.py <path_to_server_script> [--offline] [--model MODEL]")
        sys.exit(1)

    client = MCPClient(offline=offline, model=model)
    try:
        await client.connect_to_server(server_path)
        await client.chat_loop()
    finally:
        await client.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
