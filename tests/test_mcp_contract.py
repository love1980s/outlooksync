import unittest

from mcp_bridge import TOOLS


class McpContractTests(unittest.TestCase):
    def test_expected_tools_only(self):
        names = {tool["name"] for tool in TOOLS}
        self.assertEqual(
            names,
            {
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


if __name__ == "__main__":
    unittest.main()
