import sys
import os
import yaml
import logging
import time
from src.sync_engine import SyncEngine

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("sync.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

def load_config():
    config_path = os.path.join(os.path.dirname(__file__), 'config', 'config.yaml')
    if not os.path.exists(config_path):
        logger.error("Config file not found!")
        sys.exit(1)
    
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)

def main():
    logger.info("Starting Outlook to Synology Sync...")
    config = load_config()
    
    engine = SyncEngine(config)
    
    if len(sys.argv) > 1 and sys.argv[1] == '--once':
        engine.run_sync()
    else:
        engine.run_loop()

if __name__ == "__main__":
    main()
