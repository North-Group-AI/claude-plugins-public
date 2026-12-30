# MCP server playbook

1. **Start the server** the way VERIFY.md says (stdio command or local HTTP URL). Use local or test credentials only.
2. **List the tools** with the MCP Inspector command line and confirm the changed tool is there with the expected input schema:
   - stdio: `npx @modelcontextprotocol/inspector --cli <command> <args> --method tools/list`
   - HTTP: `npx @modelcontextprotocol/inspector --cli <url> --method tools/list`
3. **Call each changed tool** with realistic input and check the answer is right, not just that it returned:
   `npx @modelcontextprotocol/inspector --cli <command> --method tools/call --tool-name <name> --tool-arg key=value`
4. **Try the failure paths**: missing or bad arguments, an item that doesn't exist, a permission the caller lacks. The error should be clear and must not leak secrets or other clients' data.
5. Check the tool description still says what the tool does; that text is what the model reads.
6. Run the server's own test suite for the changed code.
