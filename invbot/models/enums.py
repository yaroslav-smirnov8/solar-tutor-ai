import enum


class RefundStatus(enum.Enum):
    PENDING = 'pending'
    SUCCEEDED = 'succeeded'
    FAILED = 'failed'
    CANCELLED = 'cancelled'


class AdminActionType(enum.Enum):
    SEARCH = 'search'
    VIEW = 'view'
    CONFIRM = 'confirm'
    EXECUTE = 'execute'
    NOTIFICATION = 'notification'