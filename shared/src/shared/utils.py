ALL_HTTP_METHODS = ["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"]

from enum import Enum
class SVC(Enum):
    GTWY = "Gateway"
    AUTH = "Auth"
    USER = "User"
    NOTIFY = "Notification"