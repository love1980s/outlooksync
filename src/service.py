import win32serviceutil
import win32service
import win32event
import servicemanager
import socket
import sys
import os
import logging
import time
from src.sync_engine import SyncEngine
from main import load_config

# Setup logging for service
log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'service.log')
logging.basicConfig(
    filename=log_path,
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class OutlookSyncService(win32serviceutil.ServiceFramework):
    _svc_name_ = "OutlookSynologySync"
    _svc_display_name_ = "Outlook to Synology Calendar Sync"
    _svc_description_ = "Synchronizes Outlook Calendar events to Synology Calendar via CalDAV."

    def __init__(self, args):
        win32serviceutil.ServiceFramework.__init__(self, args)
        self.hWaitStop = win32event.CreateEvent(None, 0, 0, None)
        socket.setdefaulttimeout(60)
        self.is_running = False

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        win32event.SetEvent(self.hWaitStop)
        self.is_running = False
        logger.info("Service stopping...")

    def SvcDoRun(self):
        servicemanager.LogMsg(servicemanager.EVENTLOG_INFORMATION_TYPE,
                              servicemanager.PYS_SERVICE_STARTED,
                              (self._svc_name_, ''))
        self.is_running = True
        logger.info("Service started.")
        self.main()

    def main(self):
        try:
            # Load config
            config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'config', 'config.yaml')
            import yaml
            with open(config_path, 'r') as f:
                config = yaml.safe_load(f)
            
            engine = SyncEngine(config)
            interval = config['sync']['interval_minutes'] * 60

            while self.is_running:
                try:
                    engine.run_sync()
                except Exception as e:
                    logger.error(f"Error in service loop: {e}")
                
                # Wait for stop signal or timeout
                rc = win32event.WaitForSingleObject(self.hWaitStop, int(interval * 1000))
                if rc == win32event.WAIT_OBJECT_0:
                    break
        except Exception as e:
            logger.error(f"Service failed: {e}")

if __name__ == '__main__':
    if len(sys.argv) == 1:
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(OutlookSyncService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        win32serviceutil.HandleCommandLine(OutlookSyncService)
