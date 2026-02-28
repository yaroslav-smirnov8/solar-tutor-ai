import functools
import time
import logging
from contextlib import contextmanager
from sqlalchemy.exc import SQLAlchemyError, DisconnectionError, TimeoutError as SQLTimeoutError
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy import text

logger = logging.getLogger(__name__)

class DatabaseManager:
    """Centralized database manager with retry logic and connection pooling"""

    def __init__(self, session_factory, max_retries=3, retry_delay=1.0):
        self.session_factory = session_factory
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self._health_check_interval = 300  # 5 minutes
        self._last_health_check = 0

    @contextmanager
    def get_session(self):
        """
        Context manager for safe session acquisition and closure
        Automatically handles commit/rollback and retry logic
        """
        session = None
        for attempt in range(self.max_retries + 1):
            try:
                session = self.session_factory()

                # Periodically check connection health
                current_time = time.time()
                if current_time - self._last_health_check > self._health_check_interval:
                    self._check_connection_health(session)
                    self._last_health_check = current_time

                yield session
                session.commit()
                break

            except (DisconnectionError, SQLTimeoutError, ConnectionError) as e:
                logger.warning(f"DB connection error (attempt {attempt + 1}/{self.max_retries + 1}): {e}")
                if session:
                    try:
                        session.rollback()
                        session.close()
                    except:
                        pass
                    session = None

                if attempt < self.max_retries:
                    time.sleep(self.retry_delay * (2 ** attempt))  # Exponential backoff
                    continue
                else:
                    logger.error(f"DB connection failed after {self.max_retries + 1} attempts")
                    raise

            except StaleDataError as e:
                logger.warning(f"Stale data error (attempt {attempt + 1}/{self.max_retries + 1}): {e}")
                if session:
                    try:
                        session.rollback()
                        session.close()
                    except:
                        pass
                    session = None

                if attempt < self.max_retries:
                    time.sleep(self.retry_delay)
                    continue
                else:
                    raise

            except SQLAlchemyError as e:
                logger.error(f"Database error: {e}")
                if session:
                    try:
                        session.rollback()
                    except:
                        pass
                raise

            except Exception as e:
                logger.error(f"Unexpected database error: {e}")
                if session:
                    try:
                        session.rollback()
                    except:
                        pass
                raise

            finally:
                if session:
                    try:
                        session.close()
                    except:
                        pass

    def _check_connection_health(self, session):
        """Checks database connection health"""
        try:
            session.execute(text("SELECT 1"))
            logger.debug("Database connection health check passed")
        except Exception as e:
            logger.warning(f"Database health check failed: {e}")
            raise DisconnectionError("Database connection health check failed")

    def execute_with_retry(self, operation, *args, **kwargs):
        """
        Executes database operation with retry logic
        operation: function that takes session as first argument
        """
        with self.get_session() as session:
            return operation(session, *args, **kwargs)
        
def db_operation(max_retries=3, retry_delay=1.0):
    """
    Decorator for functions working with database
    Automatically provides session and handles errors
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            # Check if session is already in arguments
            if 'session' in kwargs or (args and hasattr(args[0], 'query')):
                # If session is already provided, execute function as is
                return func(*args, **kwargs)
            
            # Otherwise create new session through manager
            # Lazy import Session to avoid circular import
            from models.db import Session
            manager = DatabaseManager(Session)
            def operation(session):
                return func(session, *args, **kwargs)
            
            return manager.execute_with_retry(operation)
        
        return wrapper
    return decorator

def db_operation_async(max_retries=3, retry_delay=1.0):
    """
    Decorator for asynchronous functions working with database
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            # For asynchronous functions, use synchronous session in separate thread
            import asyncio
            
            def sync_operation():
                # Check if session is already in arguments
                if 'session' in kwargs or (args and hasattr(args[0], 'query')):
                    # If session is already provided, execute function as is
                    return asyncio.run(func(*args, **kwargs))
                
                # Otherwise create new session through manager
                # Lazy import Session to avoid circular import
                from models.db import Session
                manager = DatabaseManager(Session)
                def operation(session):
                    return asyncio.run(func(session, *args, **kwargs))
                
                return manager.execute_with_retry(operation)
            
            # Execute in executor to avoid blocking event loop
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(None, sync_operation)
        
        return wrapper
    return decorator
