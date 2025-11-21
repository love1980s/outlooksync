import win32com.client
import sys

print("1. Starting debug script...")
try:
    print("2. Dispatching Outlook.Application...")
    outlook = win32com.client.Dispatch("Outlook.Application")
    print("3. Dispatch successful.")
    
    print("4. Getting MAPI Namespace...")
    namespace = outlook.GetNamespace("MAPI")
    print("5. Got Namespace.")
    
    print("6. Logging on...")
    namespace.Logon()
    print("7. Logon successful.")
    
    print("8. Getting Default Calendar Folder...")
    calendar = namespace.GetDefaultFolder(9)
    print(f"9. Got Calendar: {calendar.Name}")
    
    print("10. Counting items...")
    count = calendar.Items.Count
    print(f"11. Item count: {count}")
    
    print("12. Done.")

except Exception as e:
    print(f"ERROR: {e}")
