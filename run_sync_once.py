import logging
import yaml
import os
import sys
from src.sync_engine import SyncEngine

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("ManualSync")

def load_config():
    config_path = os.path.join(os.path.dirname(__file__), 'config', 'config.yaml')
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)

def main():
    print("=== Starting Manual Sync Cycle ===")
    try:
        config = load_config()
        engine = SyncEngine(config)
        engine.run_sync()
        print("=== Sync Cycle Finished ===")
    except Exception as e:
        logger.error(f"Sync failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
