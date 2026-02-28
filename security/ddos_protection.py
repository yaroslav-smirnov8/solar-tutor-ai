"""
Advanced DDoS Protection System
"""
import time
import threading
import hashlib
import json
from collections import defaultdict, deque
from typing import Optional, Tuple
import logging
from config.settings import ADMIN_IDS
from security.security_logger import centralized_security_logger as security_logger

logger = logging.getLogger(__name__)


class AdvancedDDoSProtection:
    """Advanced protection against DDoS attacks at the application level"""

    def __init__(self):
        self.request_history = defaultdict(lambda: deque(maxlen=1000))  # Request history by users
        self.ip_history = defaultdict(lambda: deque(maxlen=500))  # History by IP
        self.pattern_detection = defaultdict(list)  # Pattern detection
        self.blocked_users = set()  # Blocked users
        self.blocked_ips = set()  # Blocked IPs
        self.user_block_until = {}  # Block end time for each user
        self.suspicious_patterns = defaultdict(int)  # Suspicious patterns
        self.lock = threading.RLock()

        # Protection settings
        self.BURST_THRESHOLD = 10  # Maximum requests in burst
        self.BURST_WINDOW = 5  # Burst window in seconds
        self.SUSTAINED_THRESHOLD = 50  # Maximum requests per hour
        self.SUSTAINED_WINDOW = 3600  # Sustained window in seconds
        self.IP_THRESHOLD = 100  # Maximum requests from one IP per hour
        self.PATTERN_THRESHOLD = 10  # Threshold for pattern detection
        self.BLOCK_DURATION = 3600  # Block duration (1 hour)

        # Start background cleanup process
        self._start_cleanup_thread()

    def _start_cleanup_thread(self):
        """Start background process for cleaning old data"""
        def cleanup():
            while True:
                try:
                    time.sleep(300)  # Cleanup every 5 minutes
                    self._cleanup_old_data()
                except Exception as e:
                    logger.error(f"Error in DDoS protection cleanup process: {e}")

        cleanup_thread = threading.Thread(target=cleanup, daemon=True)
        cleanup_thread.start()

    def _cleanup_old_data(self):
        """Clean up old data"""
        current_time = time.time()

        with self.lock:
            # Clean up old entries from request history
            for user_id in list(self.request_history.keys()):
                history = self.request_history[user_id]
                # Delete requests older than 1 hour
                while history and current_time - history[0] > 3600:
                    history.popleft()

                # Delete empty entries
                if not history:
                    del self.request_history[user_id]

            # Clean up IP history
            for ip in list(self.ip_history.keys()):
                history = self.ip_history[ip]
                while history and current_time - history[0] > 3600:
                    history.popleft()

                if not history:
                    del self.ip_history[ip]

            # Clean up old patterns
            for pattern_key in list(self.pattern_detection.keys()):
                self.pattern_detection[pattern_key] = [
                    entry for entry in self.pattern_detection[pattern_key]
                    if current_time - entry['timestamp'] < 3600
                ]

                if not self.pattern_detection[pattern_key]:
                    del self.pattern_detection[pattern_key]

    def check_request_allowed(self, user_id: int, user_ip: str = None,
                            request_type: str = "general", request_data: dict = None) -> tuple[bool, str]:
        """
        Checks if request is allowed

        Returns:
            tuple[bool, str]: (whether request is allowed, block reason)
        """
        # Full exclusion for admins
        if user_id in ADMIN_IDS:
            return True, ""

        current_time = time.time()

        with self.lock:
            # Check if user is blocked
            if user_id in self.blocked_users:
                return False, "User temporarily blocked for suspicious activity"

            # Check if IP is blocked
            if user_ip and user_ip in self.blocked_ips:
                return False, "IP address temporarily blocked"

            # Add request to history
            self.request_history[user_id].append(current_time)
            if user_ip:
                self.ip_history[user_ip].append(current_time)

            # Check for burst attacks (many requests in short time)
            burst_count = sum(1 for req_time in self.request_history[user_id]
                            if current_time - req_time <= self.BURST_WINDOW)

            if burst_count > self.BURST_THRESHOLD:
                self._block_user(user_id, "BURST_ATTACK", {
                    "burst_count": burst_count,
                    "window": self.BURST_WINDOW,
                    "request_type": request_type
                })
                return False, f"Burst request limit exceeded ({self.BURST_THRESHOLD} in {self.BURST_WINDOW}s)"

            # Check for sustained attacks (many requests over time)
            sustained_count = sum(1 for req_time in self.request_history[user_id]
                                if current_time - req_time <= self.SUSTAINED_WINDOW)

            if sustained_count > self.SUSTAINED_THRESHOLD:
                self._block_user(user_id, "SUSTAINED_ATTACK", {
                    "sustained_count": sustained_count,
                    "window": self.SUSTAINED_WINDOW,
                    "request_type": request_type
                })
                return False, f"Sustained request limit exceeded ({self.SUSTAINED_THRESHOLD} per hour)"

            # Check IP limits
            if user_ip:
                ip_count = sum(1 for req_time in self.ip_history[user_ip]
                             if current_time - req_time <= self.SUSTAINED_WINDOW)

                if ip_count > self.IP_THRESHOLD:
                    self._block_ip(user_ip, "IP_LIMIT_EXCEEDED", {
                        "ip_count": ip_count,
                        "threshold": self.IP_THRESHOLD
                    })
                    return False, f"IP request limit exceeded ({self.IP_THRESHOLD} per hour)"

            # Check for suspicious patterns
            if request_data:
                pattern_detected = self._detect_suspicious_patterns(user_id, request_type, request_data)
                if pattern_detected:
                    return False, "Suspicious request pattern detected"

            return True, ""

    def _detect_suspicious_patterns(self, user_id: int, request_type: str, request_data: dict) -> bool:
        """Detection of suspicious patterns in requests"""
        current_time = time.time()

        # Create request pattern hash
        pattern_data = {
            'type': request_type,
            'data_hash': hashlib.md5(json.dumps(request_data, sort_keys=True).encode()).hexdigest()[:16]
        }
        pattern_key = f"{user_id}_{pattern_data['type']}_{pattern_data['data_hash']}"

        # Add to pattern history
        self.pattern_detection[pattern_key].append({
            'timestamp': current_time,
            'user_id': user_id,
            'request_type': request_type
        })

        # Check if pattern repeats too frequently
        recent_patterns = [
            entry for entry in self.pattern_detection[pattern_key]
            if current_time - entry['timestamp'] <= 300  # For the last 5 minutes
        ]

        if len(recent_patterns) >= self.PATTERN_THRESHOLD:
            self._block_user(user_id, "SUSPICIOUS_PATTERN", {
                "pattern_key": pattern_key,
                "pattern_count": len(recent_patterns),
                "request_type": request_type
            })
            return True

        return False

    def _block_user(self, user_id: int, reason: str, details: dict):
        """User blocking"""
        self.blocked_users.add(user_id)
        # Set block end time
        self.user_block_until[user_id] = time.time() + self.BLOCK_DURATION

        # Log blocking
        security_logger.log_security_event(
            "USER_BLOCKED_DDOS",
            user_id,
            {"reason": reason, "details": details, "block_duration": self.BLOCK_DURATION},
            "CRITICAL"
        )

        logger.warning(f"User {user_id} blocked for DDoS: {reason}")

        # Schedule unblocking
        def unblock_later():
            time.sleep(self.BLOCK_DURATION)
            with self.lock:
                self.blocked_users.discard(user_id)
            logger.info(f"User {user_id} automatically unblocked")

        threading.Thread(target=unblock_later, daemon=True).start()

    def _block_ip(self, ip: str, reason: str, details: dict):
        """IP address blocking"""
        self.blocked_ips.add(ip)

        # Log IP blocking
        security_logger.log_security_event(
            "IP_BLOCKED_DDOS",
            None,
            {"ip": ip, "reason": reason, "details": details, "block_duration": self.BLOCK_DURATION},
            "CRITICAL"
        )

        logger.warning(f"IP {ip} blocked for DDoS: {reason}")

        # Schedule IP unblocking
        def unblock_ip_later():
            time.sleep(self.BLOCK_DURATION)
            with self.lock:
                self.blocked_ips.discard(ip)
            logger.info(f"IP {ip} automatically unblocked")

        threading.Thread(target=unblock_ip_later, daemon=True).start()

    def unblock_user(self, user_id: int):
        """Manual user unblocking"""
        with self.lock:
            self.blocked_users.discard(user_id)
            # Remove block time
            if user_id in self.user_block_until:
                del self.user_block_until[user_id]
            # Clear request history
            if user_id in self.request_history:
                self.request_history[user_id].clear()

        security_logger.log_security_event(
            "USER_UNBLOCKED_MANUAL",
            user_id,
            {"unblock_type": "manual"},
            "INFO"
        )

    def get_blocked_users(self):
        """Gets list of blocked users"""
        with self.lock:
            blocked_info = {}
            current_time = time.time()

            # Get information about blocked users
            for user_id in self.blocked_users.copy():
                # Check if block has expired
                block_until = self.user_block_until.get(user_id, 0)
                if block_until > current_time:
                    blocked_info[user_id] = {
                        'blocked_until': block_until,
                        'reason': 'DDoS protection',
                        'remaining_seconds': int(block_until - current_time)
                    }
                else:
                    # Automatically unblock expired blocks
                    self.blocked_users.discard(user_id)
                    if user_id in self.user_block_until:
                        del self.user_block_until[user_id]

            return blocked_info

        logger.info(f"User {user_id} manually unblocked")

    def unblock_ip(self, ip: str):
        """Manual IP unblocking"""
        with self.lock:
            self.blocked_ips.discard(ip)
            # Clear IP history
            if ip in self.ip_history:
                self.ip_history[ip].clear()

        security_logger.log_security_event(
            "IP_UNBLOCKED_MANUAL",
            None,
            {"ip": ip, "unblock_type": "manual"},
            "INFO"
        )

        logger.info(f"IP {ip} manually unblocked")

    def get_stats(self) -> dict:
        """Getting DDoS protection statistics"""
        with self.lock:
            return {
                "blocked_users": len(self.blocked_users),
                "blocked_ips": len(self.blocked_ips),
                "active_users": len(self.request_history),
                "active_ips": len(self.ip_history),
                "detected_patterns": len(self.pattern_detection),
                "total_requests_tracked": sum(len(history) for history in self.request_history.values())
            }


# Create global DDoS protection instance
ddos_protection = AdvancedDDoSProtection()
