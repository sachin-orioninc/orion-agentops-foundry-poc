"""Exit codes follow the AgentOps CI contract (adapter design 1.4)."""


class AgentOpsError(Exception):
    exit_code = 1


class ManifestValidationError(AgentOpsError):
    exit_code = 2


class QualityGateError(AgentOpsError):
    exit_code = 5


class DriftDetectedError(AgentOpsError):
    exit_code = 7


class AuthenticationOrIamError(AgentOpsError):
    exit_code = 9


class PlatformError(AgentOpsError):
    exit_code = 8
