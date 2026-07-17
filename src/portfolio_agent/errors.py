class AgentError(Exception):
    """Base error for controlled agent failures."""


class ToolError(AgentError):
    """A tool request was invalid, unsafe, rejected, or failed."""


class ModelError(AgentError):
    """A model provider request failed permanently."""


class TransientModelError(ModelError):
    """A model provider request may succeed when retried."""


class WorkflowStopped(AgentError):
    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status
