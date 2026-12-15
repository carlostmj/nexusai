"""Enums centralizados do Local AI Assistant Framework."""

from enum import Enum


class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"
    AGENT = "agent"
    NOTIFICATION = "notification"
    ERROR = "error"


class MessageStatus(str, Enum):
    PENDING = "pending"
    STREAMING = "streaming"
    COMPLETED = "completed"
    FAILED = "failed"


class SessionStatus(str, Enum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class ProviderType(str, Enum):
    LLAMA_CPP = "llama_cpp"
    LM_STUDIO = "lm_studio"
    OLLAMA = "ollama"
    OPENAI_COMPAT = "openai_compat"


class ProviderStatus(str, Enum):
    ONLINE = "online"
    OFFLINE = "offline"
    ERROR = "error"
    UNKNOWN = "unknown"


class ToolRiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ContextType(str, Enum):
    GLOBAL = "global"
    SYSTEM = "system"
    USER = "user"
    PROJECT = "project"
    SESSION = "session"
    TASK = "task"
    SKILL = "skill"
    TEMPORARY = "temporary"


class TaskStatus(str, Enum):
    PENDING = "pending"
    PLANNING = "planning"
    RUNNING = "running"
    WAITING = "waiting"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class EventType(str, Enum):
    MESSAGE_CREATED = "message.created"
    MESSAGE_UPDATED = "message.updated"
    MESSAGE_COMPLETED = "message.completed"
    AGENT_STARTED = "agent.started"
    AGENT_PLANNING = "agent.planning"
    AGENT_TOOL_CALL = "agent.tool_call"
    AGENT_TOOL_RESULT = "agent.tool_result"
    AGENT_COMPLETED = "agent.completed"
    AGENT_ERROR = "agent.error"
    TASK_CREATED = "task.created"
    TASK_PROGRESS = "task.progress"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"
    CONTEXT_COMPACTED = "context.compacted"
    MODEL_CHANGED = "model.changed"
