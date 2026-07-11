class AgentError(Exception):
    """Raised when the agent loop cannot produce a final answer."""


class ToolError(Exception):
    """Raised when a tool request is invalid or unsafe."""
