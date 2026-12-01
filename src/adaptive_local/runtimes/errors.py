from __future__ import annotations

from typing import Any

from adaptive_local.errors import AdaptiveError


class RuntimeManagementError(AdaptiveError):
    code = "runtime_management_error"
    remediation = "Inspect the runtime and configuration."

    def __init__(self, message: str, *, context: dict[str, Any] | None = None):
        super().__init__(message)
        self.context = context or {}


class RuntimeNotFoundError(RuntimeManagementError):
    code = "runtime_not_found"
    remediation = "Provide a runtime path or install a compatible managed artifact."


class ArtifactNotFoundError(RuntimeManagementError):
    code = "artifact_not_found"


class ArtifactIntegrityError(RuntimeManagementError):
    code = "artifact_integrity_error"
    remediation = "Discard the artifact and obtain it again from the pinned source."


class ArtifactCompatibilityError(RuntimeManagementError):
    code = "artifact_incompatible"


class InstallationError(RuntimeManagementError):
    code = "installation_error"


class InvalidRuntimeConfigurationError(RuntimeManagementError):
    code = "invalid_runtime_configuration"


class ModelIncompatibleError(RuntimeManagementError):
    code = "model_incompatible"


class GenerationCancelledError(RuntimeManagementError):
    code = "generation_cancelled"


class UnsupportedOperationError(RuntimeManagementError):
    code = "unsupported_operation"


class RollbackFailedError(RuntimeManagementError):
    code = "rollback_failed"
