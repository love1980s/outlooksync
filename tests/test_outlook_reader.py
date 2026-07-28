from unittest.mock import MagicMock, patch

from src.outlook_reader import OutlookReader


@patch("src.outlook_reader.win32com.client.Dispatch")
def test_default_profile_uses_existing_outlook_session_without_logon(dispatch):
    namespace = MagicMock()
    namespace.GetDefaultFolder.return_value.Name = "Calendar"
    dispatch.return_value.GetNamespace.return_value = namespace

    assert OutlookReader().connect() is True

    namespace.Logon.assert_not_called()
    namespace.GetDefaultFolder.assert_called_once_with(9)


@patch("src.outlook_reader.win32com.client.Dispatch")
def test_explicit_profile_logs_on_to_named_profile(dispatch):
    namespace = MagicMock()
    namespace.GetDefaultFolder.return_value.Name = "Calendar"
    dispatch.return_value.GetNamespace.return_value = namespace

    assert OutlookReader("Work").connect() is True

    namespace.Logon.assert_called_once_with("Work")
