import unittest
from datetime import datetime

from src.mail_adapter import OutlookMailAdapter


class FakePropertyAccessor:
    def __init__(self, value=None, error=None):
        self.value = value
        self.error = error

    def GetProperty(self, _name):
        if self.error:
            raise self.error
        return self.value


class FakeAttachments:
    Count = 0


class FakeExchangeUser:
    PrimarySmtpAddress = "person@example.com"


class FakeSender:
    def GetExchangeUser(self):
        return FakeExchangeUser()


class FakeFolder:
    EntryID = "folder-id"
    StoreID = "store-id"
    Name = "Inbox"


class FakeItem:
    EntryID = "00ABCDEF"
    Subject = "Approval required"
    SenderName = "Person"
    SenderEmailAddress = "/O=EXAMPLE/OU=USERS/CN=PERSON"
    SenderEmailType = "EX"
    Sender = FakeSender()
    ReceivedTime = datetime(2026, 7, 28, 8, 30)
    SentOn = datetime(2026, 7, 28, 8, 29)
    UnRead = True
    Attachments = FakeAttachments()
    Categories = ""
    PropertyAccessor = FakePropertyAccessor("<message@example.com>")


class MailAdapterMetadataTests(unittest.TestCase):
    def test_metadata_exposes_smtp_sender_and_internet_message_id(self):
        result = OutlookMailAdapter._metadata(FakeItem(), FakeFolder())

        self.assertEqual(result["sender_email"], "person@example.com")
        self.assertEqual(result["internet_message_id"], "<message@example.com>")
        self.assertNotIn("desktop_url", result)
        self.assertNotIn("web_url", result)

    def test_missing_message_id_does_not_invent_a_link(self):
        item = FakeItem()
        item.PropertyAccessor = FakePropertyAccessor(error=RuntimeError("missing"))

        result = OutlookMailAdapter._metadata(item, FakeFolder())

        self.assertEqual(result["internet_message_id"], "")
        self.assertNotIn("desktop_url", result)
        self.assertNotIn("web_url", result)


if __name__ == "__main__":
    unittest.main()
