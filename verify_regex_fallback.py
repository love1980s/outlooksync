import re
import logging

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("TestRegex")

def test_regex_extraction():
    # Simulate raw iCalendar data with Chinese timezone that might cause vobject to fail
    # (The failure happens in vobject parsing, but here we test if regex works on the string)
    
    raw_data_1 = """BEGIN:VCALENDAR
PRODID:-//Google Inc//Google Calendar 70.9054//EN
VERSION:2.0
CALSCALE:GREGORIAN
BEGIN:VEVENT
DTSTART;TZID="GMT 标准时间":20251121T090000
DTEND;TZID="GMT 标准时间":20251121T100000
DTSTAMP:20251120T133000Z
UID:70e3f18d-c609-11f0-8d62-70089473ca60
CREATED:20251120T133000Z
DESCRIPTION:Test Event
LAST-MODIFIED:20251120T133000Z
LOCATION:
SEQUENCE:0
STATUS:CONFIRMED
SUMMARY:Test Event
TRANSP:OPAQUE
END:VEVENT
END:VCALENDAR"""

    raw_data_2 = "UID:simple-uid-123\r\n"
    
    raw_data_3 = """
Some header
UID: multiline-uid-456
Some footer
"""

    patterns = [
        r'UID:(.*?)[\r\n]',
        r'^UID:(.*)$'
    ]

    datasets = [raw_data_1, raw_data_2, raw_data_3]
    
    print("Testing Regex Extraction...")
    
    for i, data in enumerate(datasets):
        print(f"\n--- Dataset {i+1} ---")
        found = False
        
        # Pattern 1
        match = re.search(r'UID:(.*?)[\r\n]', data)
        if match:
            print(f"Pattern 1 matched: '{match.group(1).strip()}'")
            found = True
        else:
            print("Pattern 1 failed")

        # Pattern 2
        if not found:
            match = re.search(r'^UID:(.*)$', data, re.MULTILINE)
            if match:
                print(f"Pattern 2 matched: '{match.group(1).strip()}'")
                found = True
            else:
                print("Pattern 2 failed")
        
        if found:
            print("SUCCESS: UID extracted")
        else:
            print("FAILURE: Could not extract UID")

if __name__ == "__main__":
    test_regex_extraction()
