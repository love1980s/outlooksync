import time
import logging
from datetime import datetime

from src.app_paths import AppPaths
from src.config_manager import ConfigManager
from src.sync_engine import SyncEngine
from src.logger_config import setup_logging

def main():
    paths = AppPaths.discover()
    paths.ensure()
    manager = ConfigManager(paths)
    config = manager.load()
    sync_config = config.get("sync", {}) or {}
    log_file = setup_logging(
        paths.log_dir,
        log_file="calendar_sync.log",
        level=sync_config.get("log_level", "INFO"),
        max_bytes=5 * 1024 * 1024,
        backup_count=3,
    )
    logger = logging.getLogger("Daemon")
    
    logger.info("=== Outlook Sync Daemon Started ===")
    logger.info(f"Logging to: {log_file}")
    
    while True:
        try:
            # Reload config each iteration to allow dynamic updates
            config = manager.load()
            
            # Get sync interval, default to 30 minutes
            sync_config = config.get('sync', {})
            if sync_config is None:
                sync_config = {}
            interval_minutes = sync_config.get('interval_minutes', 30)
            
            logger.info(f"Preparing to sync... (Interval: {interval_minutes} min)")
            
            # Initialize and run sync engine
            engine = SyncEngine(config, paths=paths)
            result = engine.run_sync()
            
            logger.info("Sync cycle completed with status %s.", result.status)
            
        except Exception as e:
            logger.error(f"Critical error in sync loop: {e}", exc_info=True)
            # If config load failed, default to 30 min wait to avoid rapid retry loops
            interval_minutes = 30
        
        # Wait for next run
        next_run_timestamp = datetime.now().timestamp() + (interval_minutes * 60)
        next_run_dt = datetime.fromtimestamp(next_run_timestamp)
        logger.info(f"Sleeping until {next_run_dt.strftime('%H:%M:%S')}...")
        
        time.sleep(interval_minutes * 60)

if __name__ == "__main__":
    main()
