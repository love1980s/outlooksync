import io
import unittest
from unittest.mock import patch

from mcp_bridge import SERVER_VERSION, TOOLS, configure_stdio_utf8
from src.tool_contract import API_PROTOCOL_VERSION, capabilities


class McpContractTests(unittest.TestCase):
    def test_expected_tools_only(self):
        names = {tool["name"] for tool in TOOLS}
        self.assertEqual(
            names,
            {
                "calendar_list_events",
                "calendar_get_event",
                "mail_list_folders",
                "mail_search",
                "mail_get_message",
                "mail_list_attachments",
                "mail_export_attachment",
                "mail_plan_actions",
                "mail_get_action_status",
            },
        )
        self.assertFalse(
            names.intersection(
                {"mail_send", "mail_reply", "mail_delete", "mail_empty_folder"}
            )
        )

    def test_every_tool_has_json_schema(self):
        for tool in TOOLS:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertIn("annotations", tool)

    def test_capabilities_are_the_same_contract(self):
        contract = capabilities()
        self.assertEqual(contract["api_protocol"], API_PROTOCOL_VERSION)
        self.assertEqual(contract["tool_count"], 9)
        self.assertEqual(contract["tools"], TOOLS)

    def test_server_version_matches_portable_release(self):
        from src.version import APP_VERSION
        self.assertEqual(SERVER_VERSION, APP_VERSION)

    def test_stdio_is_reconfigured_to_utf8(self):
        stdin = io.TextIOWrapper(io.BytesIO(), encoding="cp936")
        stdout_bytes = io.BytesIO()
        stdout = io.TextIOWrapper(stdout_bytes, encoding="cp936")
        stderr = io.TextIOWrapper(io.BytesIO(), encoding="cp936")

        with (
            patch("mcp_bridge.sys.stdin", stdin),
            patch("mcp_bridge.sys.stdout", stdout),
            patch("mcp_bridge.sys.stderr", stderr),
        ):
            configure_stdio_utf8()
            stdout.write("收件箱")
            stdout.flush()

        self.assertEqual(stdin.encoding.lower().replace("-", ""), "utf8")
        self.assertEqual(stdout.encoding.lower().replace("-", ""), "utf8")
        self.assertEqual(stderr.encoding.lower().replace("-", ""), "utf8")
        self.assertEqual(stdout_bytes.getvalue(), "收件箱".encode("utf-8"))


if __name__ == "__main__":
    unittest.main()
