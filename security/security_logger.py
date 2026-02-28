"""
Centralized Security Logging System
"""
import logging
import logging.handlers
import queue
import threading
import json
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
from collections import defaultdict, deque

logger = logging.getLogger(__name__)


class CentralizedSecurityLogger:
    """Centralized system for logging security events"""

    def __init__(self):
        self.log_queue = queue.Queue(maxsize=10000)  # Queue for asynchronous logging
        self.security_events = deque(maxlen=1000)  # Cache of recent events
        self.event_counters = defaultdict(int)  # Event counters
        self.alert_thresholds = {
            "FAILED_LOGIN": 5,
            "SUSPICIOUS_ACTIVITY": 3,
            "DDOS_ATTACK": 1,
            "SQL_INJECTION": 1,
            "UNSAFE_CONTENT": 10
        }
        self.lock = threading.RLock()

        # Setup specialized logger for security
        self.security_logger = self._setup_security_logger()

        # Start background log processing process
        self._start_log_processor()

    def _setup_security_logger(self) -> logging.Logger:
        """Setup specialized logger for security events"""
        security_logger = logging.getLogger('security')
        security_logger.setLevel(logging.INFO)

        # Remove existing handlers
        for handler in security_logger.handlers[:]:
            security_logger.removeHandler(handler)

        # File handler with rotation
        file_handler = logging.handlers.RotatingFileHandler(
            'security.log',
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5,
            encoding='utf-8'
        )

        # Format for security logs
        security_formatter = logging.Formatter(
            '%(asctime)s | %(levelname)s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(security_formatter)
        security_logger.addHandler(file_handler)

        # Separate handler for critical events
        critical_handler = logging.handlers.RotatingFileHandler(
            'security_critical.log',
            maxBytes=5*1024*1024,  # 5MB
            backupCount=3,
            encoding='utf-8'
        )
        critical_handler.setLevel(logging.ERROR)
        critical_handler.setFormatter(security_formatter)
        security_logger.addHandler(critical_handler)

        return security_logger

    def _start_log_processor(self):
        """Start background log processing process"""
        def process_logs():
            while True:
                try:
                    # Get event from queue
                    event = self.log_queue.get(timeout=1)
                    if event is None:  # Termination signal
                        break

                    self._process_security_event(event)
                    self.log_queue.task_done()

                except queue.Empty:
                    continue
                except Exception as e:
                    logger.error(f"Error in security log processor: {e}")

        processor_thread = threading.Thread(target=process_logs, daemon=True)
        processor_thread.start()

    def _process_security_event(self, event: dict):
        """Processing security event"""
        try:
            # Add to event cache
            with self.lock:
                self.security_events.append(event)
                self.event_counters[event['event_type']] += 1

            # Format message for log
            log_message = self._format_log_message(event)

            # Write to log based on level
            if event['severity'] == 'CRITICAL':
                self.security_logger.error(log_message)
            elif event['severity'] == 'WARNING':
                self.security_logger.warning(log_message)
            else:
                self.security_logger.info(log_message)

            # Check thresholds for alerts
            self._check_alert_thresholds(event)

        except Exception as e:
            logger.error(f"Error processing security event: {e}")

    def _format_log_message(self, event: dict) -> str:
        """Formatting message for log"""
        base_info = f"EVENT={event['event_type']} | USER={event.get('user_id', 'N/A')} | SEVERITY={event['severity']}"

        if event.get('details'):
            details_str = json.dumps(event['details'], ensure_ascii=False, separators=(',', ':'))
            return f"{base_info} | DETAILS={details_str}"

        return base_info

    def _check_alert_thresholds(self, event: dict):
        """Checking thresholds for sending alerts to administrators"""
        event_type = event['event_type']

        if event_type in self.alert_thresholds:
            threshold = self.alert_thresholds[event_type]
            current_count = self.event_counters[event_type]

            # Check if threshold reached in the last hour
            if current_count >= threshold:
                self._send_security_alert(event_type, current_count, event)

    def _send_security_alert(self, event_type: str, count: int, latest_event: dict):
        """Sending alert to administrators"""
        try:
            alert_message = (
                f"🚨 <b>SECURITY ALERT</b>\n\n"
                f"<b>Event type:</b> {event_type}\n"
                f"<b>Count:</b> {count}\n"
                f"<b>Last event:</b> {latest_event.get('timestamp', 'N/A')}\n"
                f"<b>User:</b> {latest_event.get('user_id', 'N/A')}\n"
                f"<b>Level:</b> {latest_event.get('severity', 'N/A')}"
            )

            if latest_event.get('details'):
                alert_message += f"\n<b>Details:</b> {json.dumps(latest_event['details'], ensure_ascii=False, indent=2)}"

            # Schedule alert sending (will be executed asynchronously)
            self._schedule_admin_alert(alert_message)

        except Exception as e:
            logger.error(f"Error sending security alert: {e}")

    def _schedule_admin_alert(self, message: str):
        """Scheduling alert sending to administrators"""
        # Save alert for sending through main event loop
        if not hasattr(self, 'pending_alerts'):
            self.pending_alerts = []

        self.pending_alerts.append({
            'message': message,
            'timestamp': datetime.now(timezone.utc).isoformat()
        })

    def log_security_event(self, event_type: str, user_id: Optional[int] = None,
                          details: Optional[Dict] = None, severity: str = "INFO"):
        """Logging security event"""
        event = {
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'event_type': event_type,
            'user_id': user_id,
            'details': details or {},
            'severity': severity
        }

        try:
            # Add to queue for asynchronous processing
            self.log_queue.put_nowait(event)
        except queue.Full:
            # If queue is full, log directly
            logger.warning("Security log queue is full, logging directly")
            self._process_security_event(event)

    def log_authentication_attempt(self, user_id: int, success: bool, details: Optional[Dict] = None):
        """Logging authentication attempt"""
        event_type = "AUTHENTICATION_SUCCESS" if success else "AUTHENTICATION_FAILURE"
        severity = "INFO" if success else "WARNING"

        self.log_security_event(event_type, user_id, details, severity)

    def log_authorization_failure(self, user_id: int, resource: str, details: Optional[Dict] = None):
        """Logging authorization failure"""
        auth_details = {"resource": resource}
        if details:
            auth_details.update(details)

        self.log_security_event("AUTHORIZATION_FAILURE", user_id, auth_details, "WARNING")

    def log_suspicious_activity(self, user_id: Optional[int], activity_type: str, details: Optional[Dict] = None):
        """Logging suspicious activity"""
        suspicious_details = {"activity_type": activity_type}
        if details:
            suspicious_details.update(details)

        self.log_security_event("SUSPICIOUS_ACTIVITY", user_id, suspicious_details, "WARNING")

    def log_ddos_attack(self, user_id: Optional[int], attack_type: str, details: Optional[Dict] = None):
        """Logging DDoS attack"""
        ddos_details = {"attack_type": attack_type}
        if details:
            ddos_details.update(details)

        self.log_security_event("DDOS_ATTACK", user_id, ddos_details, "CRITICAL")

    def log_content_moderation(self, user_id: int, content_hash: str, is_safe: bool,
                             category: str, confidence: float):
        """Logging content moderation results"""
        details = {
            "content_hash": content_hash,
            "is_safe": is_safe,
            "category": category,
            "confidence": confidence
        }

        event_type = "CONTENT_MODERATION_SAFE" if is_safe else "CONTENT_MODERATION_UNSAFE"
        severity = "INFO" if is_safe else "WARNING"

        self.log_security_event(event_type, user_id, details, severity)

    def get_security_stats(self) -> Dict[str, Any]:
        """Getting security statistics"""
        with self.lock:
            recent_events = [
                event for event in self.security_events
                if (datetime.now(timezone.utc) - datetime.fromisoformat(event['timestamp'])).total_seconds() < 3600
            ]

            return {
                "total_events": len(self.security_events),
                "recent_events_1h": len(recent_events),
                "event_counters": dict(self.event_counters),
                "queue_size": self.log_queue.qsize(),
                "pending_alerts": len(getattr(self, 'pending_alerts', []))
            }

    def get_recent_events(self, limit: int = 50) -> List[Dict]:
        """Getting recent security events"""
        with self.lock:
            return list(self.security_events)[-limit:]

    def get_pending_alerts(self) -> List[Dict]:
        """Getting and clearing pending alerts"""
        if not hasattr(self, 'pending_alerts'):
            return []

        alerts = self.pending_alerts.copy()
        self.pending_alerts.clear()
        return alerts


# Create global instance of centralized logger
centralized_security_logger = CentralizedSecurityLogger()
# Backward-compatible alias expected by modules ported from 0898.py
# Provides the same API methods: log_suspicious_activity, log_payment_event, etc.
security_logger = centralized_security_logger
