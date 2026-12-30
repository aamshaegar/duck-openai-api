from typing import Optional, Any, Dict, Iterable
from fastapi import HTTPException
from fastapi.responses import JSONResponse

class BridgeError(Exception):
    def __init__(
        self,
        message: str,
        code: str,
        status_code: int = 400,
        error_type: str = "invalid_request_error",
        param: Optional[str] = None
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.error_type = error_type
        self.param = param

    def to_dict(self) -> Dict[str, Any]:
        return {
            "error": {
                "message": self.message,
                "type": self.error_type,
                "param": self.param,
                "code": self.code
            }
        }

    def to_response(self) -> JSONResponse:
        return JSONResponse(status_code=self.status_code, content=self.to_dict())

class InvalidApiKeyError(BridgeError):
    def __init__(self, message: str = "Invalid or missing API key."):
        super().__init__(
            message=message,
            code="invalid_api_key",
            status_code=401,
            error_type="authentication_error"
        )

class UnsupportedModelError(BridgeError):
    def __init__(self, model_id: str, supported: Iterable[str] = ()):
        super().__init__(
            message=f"Model '{model_id}' is not supported. Supported models: {', '.join(supported)}.",
            code="unsupported_model",
            status_code=400,
            param="model"
        )

class ModelUnavailableError(BridgeError):
    def __init__(self, message: str = "Duck.ai does not offer this model in the open tab.",
                 code: str = "duck_model_unavailable"):
        super().__init__(
            message=message,
            code=code,
            status_code=400,
            param="model"
        )

class UnsupportedFeatureError(BridgeError):
    def __init__(self, feature: str, details: str = ""):
        super().__init__(
            message=f"Feature '{feature}' is not supported by the Duck.ai bridge. {details}".strip(),
            code="unsupported_feature",
            status_code=400,
            param=feature
        )

class UnsupportedParameterError(BridgeError):
    def __init__(self, param: str, details: str = ""):
        super().__init__(
            message=f"Parameter '{param}' is not supported in strict compatibility mode. {details}".strip(),
            code="unsupported_parameter",
            status_code=400,
            param=param
        )

class ExtensionDisconnectedError(BridgeError):
    def __init__(self, message: str = "Chrome extension is disconnected. Please ensure the extension is installed and running."):
        super().__init__(
            message=message,
            code="extension_disconnected",
            status_code=503,
            error_type="service_unavailable_error"
        )

class DuckAuthRequiredError(BridgeError):
    def __init__(self, message: str = "Duck.ai requires manual authentication or terms agreement. Please check the visible Duck.ai browser tab."):
        super().__init__(
            message=message,
            code="duck_auth_required",
            status_code=503,
            error_type="service_unavailable_error"
        )

class DuckUIChangedError(BridgeError):
    def __init__(self, message: str = "Duck.ai web interface structure has changed or key controls could not be found."):
        super().__init__(
            message=message,
            code="duck_ui_changed",
            status_code=502,
            error_type="bad_gateway_error"
        )

class DuckRateLimitedError(BridgeError):
    def __init__(self, message: str = "Duck.ai usage limit reached or model cooldown active. Try again later.", retry_after: Optional[int] = None):
        super().__init__(
            message=message,
            code="duck_rate_limited",
            status_code=429,
            error_type="requests"
        )
        self.retry_after = retry_after

class QueueFullError(BridgeError):
    def __init__(self, message: str = "Request queue is currently full. Please reduce request frequency."):
        super().__init__(
            message=message,
            code="queue_full",
            status_code=429,
            error_type="requests"
        )

class RequestTimeoutError(BridgeError):
    def __init__(self, message: str = "Request timed out waiting for Duck.ai browser automation."):
        super().__init__(
            message=message,
            code="request_timeout",
            status_code=504,
            error_type="timeout_error"
        )

class BrowserJobFailedError(BridgeError):
    def __init__(self, message: str = "Browser automation job failed."):
        super().__init__(
            message=message,
            code="browser_job_failed",
            status_code=500,
            error_type="api_error"
        )
