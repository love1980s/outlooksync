        days_future = (test_date - now).days + 1
        
        # Get all events in range
        all_events = outlook.get_events(days_past=60, days_future=60)
        
        # Filter to only November 21, 2025
        target_events = []
        for event in all_events:
            event_date = event.start.date()
            if event_date == test_date.date():
                target_events.append(event)
        
        print(f"Found {len(target_events)} event(s) on {test_date.strftime('%Y-%m-%d')}:")
        for event in target_events:
            print(f"  - [{event.start.strftime('%H:%M')}] {event.subject}")
        
        if len(target_events) == 0:
            print("\nNo events found for November 21, 2025. Nothing to sync.")
            return
        
        # Sync these events
        print(f"\nSyncing {len(target_events)} event(s) to Lenovo calendar...")
        synced_count = 0
        
        for event in target_events:
            o_id = event.entry_id
            mapping = mapper.get_mapping(o_id)
            
            if mapping:
                print(f"  - Event already synced: {event.subject}")
            else:
                # Create new event
                new_uid = caldav.add_event(event)
                if new_uid:
                    import hashlib
                    event_hash = hashlib.md5(
                        f"{event.subject}|{event.start}|{event.end}|{event.location}|{event.body}".encode('utf-8')
                    ).hexdigest()
                    mapper.add_mapping(o_id, new_uid, event_hash)
                    synced_count += 1
                    print(f"  ✓ Synced: {event.subject}")
                else:
                    print(f"  ✗ Failed to sync: {event.subject}")
        
        print(f"\n=== Sync Complete: {synced_count} event(s) synced ===")
        print(f"Check your Google Calendar 'Lenovo' for the synced events.")
        
    except Exception as e:
        logger.error(f"Test failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
