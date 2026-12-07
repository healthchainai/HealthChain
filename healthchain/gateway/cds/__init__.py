import logging

from typing import Any, Callable, Dict, List, Optional, TypeVar

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from healthchain.gateway.base import BaseProtocolHandler
from healthchain.gateway.cds.events import create_cds_hook_event
from healthchain.gateway.events.dispatcher import EventDispatcher
from healthchain.models.requests.cdsrequest import CDSRequest
from healthchain.models.responses.cdsdiscovery import CDSService, CDSServiceInformation
from healthchain.models.responses.cdsresponse import CDSResponse
from healthchain.sandbox.workflows import UseCaseMapping


logger = logging.getLogger(__name__)

# Type variable for self-referencing return types
T = TypeVar("T", bound="CDSHooksService")


class CDSHooksConfig(BaseModel):
    """Configuration options for CDS Hooks service"""

    system_type: str = "CDS-HOOKS"
    base_path: str = "/cds"
    discovery_path: str = "/cds-discovery"
    service_path: str = "/cds-services"
    allowed_hooks: List[str] = UseCaseMapping.ClinicalDecisionSupport.allowed_workflows


class CDSHooksService(BaseProtocolHandler[CDSRequest, CDSResponse], APIRouter):
    """
    Service for CDS Hooks protocol integration.

    This service implements the CDS Hooks standard for integrating clinical decision
    support with EHR systems. It provides discovery and hook execution endpoints
    that conform to the CDS Hooks specification.

    Example:
        ```python
        # Create a CDS Hooks service
        cds_service = CDSHooksService()

        # Register a hook handler
        @cds_service.hook("patient-view", id="patient-summary")
        def handle_patient_view(request: CDSRequest) -> CDSResponse:
            # Create cards based on the patient context
            return CDSResponse(
                cards=[
                    {
                        "summary": "Patient has allergies",
                        "indicator": "warning",
                        "detail": "Patient has multiple allergies that may be relevant"
                    }
                ]
            )

        # Register the service with the API
        app.register_service(cds_service)
        ```
    """

    def __init__(
        self,
        config: Optional[CDSHooksConfig] = None,
        event_dispatcher: Optional[EventDispatcher] = None,
        use_events: bool = True,
        **options,
    ):
        """
        Initialize a new CDS Hooks service.

        Args:
            config: Configuration options for the service
            event_dispatcher: Optional event dispatcher for publishing events
            use_events: Whether to enable event dispatching functionality
            **options: Additional options for the service
        """
        # Initialize the base protocol handler
        BaseProtocolHandler.__init__(self, use_events=use_events, **options)

        # Initialize specific configuration
        self.config = config or CDSHooksConfig()

        # Initialize APIRouter with configuration
        APIRouter.__init__(self, prefix=self.config.base_path, tags=["CDS Hooks"])

        self._handler_metadata = {}

        # Set event dispatcher if provided
        if event_dispatcher and use_events:
            self.events.set_dispatcher(event_dispatcher)

        self._register_base_routes()

    def _get_service_dependency(self):
        """Create a dependency function that returns this service instance."""

        def get_self_service():
            return self

        return get_self_service

    def _register_base_routes(self):
        """Register base routes for CDS Hooks service."""
        get_self_service = self._get_service_dependency()

        # Discovery endpoint
        discovery_path = self.config.discovery_path.lstrip("/")

        @self.get(
            f"/{discovery_path}",
            response_model=CDSServiceInformation,
            response_model_exclude_none=True,
        )
        async def discovery_handler(cds: "CDSHooksService" = Depends(get_self_service)):
            """CDS Hooks discovery endpoint."""
            return cds.handle_discovery()

    def _register_hook_route(self, hook_type: str, hook_id: str):
        """Register a route for a specific hook ID that serves one hook type."""
        get_self_service = self._get_service_dependency()
        service_path = self.config.service_path.lstrip("/")
        endpoint = f"/{service_path}/{hook_id}"

        async def service_handler(
            request: CDSRequest = Body(...),
            cds: "CDSHooksService" = Depends(get_self_service),
        ):
            """CDS Hook service endpoint."""
            if request.hook != hook_type:
                raise HTTPException(
                    status_code=400,
                    detail=f"Service '{hook_id}' serves '{hook_type}', got '{request.hook}'",
                )
            try:
                return cds.handle_request(request, service_id=hook_id)
            except StarletteHTTPException:
                raise
            except Exception as e:
                logger.error(f"CDS service '{hook_id}' failed", exc_info=True)
                raise HTTPException(
                    status_code=500,
                    detail=f"CDS service '{hook_id}' failed: {type(e).__name__}",
                ) from e

        self.add_api_route(
            path=endpoint,
            endpoint=service_handler,
            methods=["POST"],
            response_model=CDSResponse,
            response_model_exclude_none=True,
            summary=f"CDS Hook: {hook_id}",
            description=f"Execute CDS Hook service: {hook_id}",
        )

        logger.debug(f"Registered CDS Hook endpoint: {self.prefix}{endpoint}")

    def hook(
        self,
        hook_type: str,
        id: str,
        title: Optional[str] = None,
        description: Optional[str] = "CDS Hook service created by HealthChain",
        usage_requirements: Optional[str] = None,
    ) -> Callable:
        """
        Decorator to register a handler for a specific CDS hook type.

        Args:
            hook_type: The CDS Hook type (e.g., "patient-view")
            id: Unique identifier for this specific hook
            title: Human-readable title for this hook. If not provided, the hook type will be used.
            description: Human-readable description of this hook
            usage_requirements: Human-readable description of any preconditions for the use of this CDS service.

        Returns:
            Decorator function that registers the handler

        Raises:
            ValueError: If the hook type is not allowed or the id is already registered
        """

        def decorator(handler):
            if hook_type not in self.config.allowed_hooks:
                raise ValueError(
                    f"Hook type {hook_type} is not allowed. Must be one of: {self.config.allowed_hooks}"
                )

            if id in self._handlers:
                raise ValueError(f"CDS service id '{id}' is already registered")

            # Services are keyed by id: several services may serve one hook type
            self._handlers[id] = handler
            self._handler_metadata[id] = {
                "hook": hook_type,
                "title": title or hook_type.replace("-", " ").title(),
                "description": description,
                "usage_requirements": usage_requirements,
            }

            # Register the route for this hook
            self._register_hook_route(hook_type, id)

            return handler

        return decorator

    def register_handler(self, operation: str, handler: Callable) -> "CDSHooksService":
        """Not supported: register CDS services with `hook()` instead."""
        raise TypeError(
            "Register CDS services with @CDSHooksService.hook(hook_type, id=...)"
        )

    def get_capabilities(self) -> List[str]:
        """
        Get the hook types served by registered CDS services.

        Returns:
            Sorted list of unique hook types
        """
        return sorted({meta["hook"] for meta in self._handler_metadata.values()})

    def _resolve_hook_type(self, hook_type: str) -> str:
        """Return the id of the one service serving a hook type, or raise."""
        ids = [
            service_id
            for service_id, meta in self._handler_metadata.items()
            if meta["hook"] == hook_type
        ]
        if not ids:
            raise ValueError(f"No handler registered for hook type: {hook_type}")
        if len(ids) > 1:
            raise ValueError(
                f"Several CDS services serve '{hook_type}' ({', '.join(ids)}); "
                "pass service_id"
            )
        return ids[0]

    def handle_discovery(self) -> CDSServiceInformation:
        """
        Get the CDS Hooks service definition for discovery.

        Returns:
            CDSServiceInformation containing the CDS Hooks service definition
        """
        services = []
        hook_metadata = self.get_metadata()

        for metadata in hook_metadata:
            service_info = CDSService(
                hook=metadata["hook"],
                description=metadata["description"],
                id=metadata["id"],
                title=metadata["title"],
                usage_requirements=metadata["usage_requirements"],
            )
            services.append(service_info)

        return CDSServiceInformation(services=services)

    def handle_request(
        self, request: CDSRequest, service_id: Optional[str] = None
    ) -> CDSResponse:
        """
        CDS service endpoint handler.

        Args:
            request: CDSRequest object
            service_id: Id of the service to run. If omitted, the one service
                serving `request.hook` runs.

        Returns:
            CDSResponse object

        Raises:
            ValueError: If no service matches, several services serve the hook type
                and no `service_id` is given, or the service serves another hook type
        """
        hook_type = request.hook

        if service_id is None:
            service_id = self._resolve_hook_type(hook_type)
        elif service_id not in self._handlers:
            raise ValueError(f"No CDS service registered with id '{service_id}'")

        response = self._execute_handler(service_id, request)

        # If we have an event dispatcher, emit an event for the hook execution
        if self.events.dispatcher and self.use_events:
            try:
                self._emit_hook_event(hook_type, service_id, request, response)
            except Exception as e:
                # Log error but don't fail the request
                logger.error(
                    f"Error dispatching event for CDS hook: {str(e)}", exc_info=True
                )

        return response

    def _extract_request(self, operation: str, params: Dict) -> CDSRequest:
        """
        Extract or construct a CDSRequest from parameters.

        Args:
            operation: The hook type e.g. "patient-view"
            params: The parameters passed to dispatch

        Returns:
            CDSRequest object
        """
        # Case 1: Direct CDSRequest passed as a parameter
        if "request" in params and isinstance(params["request"], CDSRequest):
            return params["request"]

        # Case 2: First parameter is a CDSRequest
        if len(params) == 1 and isinstance(next(iter(params.values())), CDSRequest):
            return next(iter(params.values()))

        # Case 3: Build a CDSRequest from params
        return CDSRequest(**params)

    def dispatch(self, operation: str, **params) -> CDSResponse:
        """
        Process a CDS Hooks request using registered handlers.

        Args:
            operation: The hook type being triggered e.g. "patient-view"
            **params: Either a CDSRequest object or raw parameters

        Returns:
            CDSResponse object with the results of the operation

        Raises:
            ValueError: If no handler, or more than one, serves the hook type
        """
        service_id = self._resolve_hook_type(operation)

        request = self._extract_request(operation, params)

        return self._execute_handler(service_id, request)

    def _execute_handler(self, service_id: str, request: CDSRequest) -> CDSResponse:
        """
        Execute a registered CDS service with the given request.

        Args:
            service_id: Id of the service to run
            request: CDSRequest object containing hook parameters

        Returns:
            CDSResponse object with cards

        Raises:
            ValueError: If the service serves a different hook type than the request
        """
        hook_type = self._handler_metadata[service_id]["hook"]
        if request.hook != hook_type:
            raise ValueError(
                f"CDS service '{service_id}' serves '{hook_type}', got '{request.hook}'"
            )

        logger.debug(f"Calling handler for CDS service: {service_id}")
        handler = self._handlers[service_id]

        result = handler(request)

        return self._process_result(result)

    def _process_result(self, result: Any) -> CDSResponse:
        """
        Convert handler result to a CDSResponse.

        Args:
            result: The result returned by the handler

        Returns:
            CDSResponse object

        Raises:
            TypeError: If the result is not a CDSResponse or a dict with 'cards'
        """
        if isinstance(result, CDSResponse):
            return result

        if isinstance(result, dict) and "cards" in result:
            return CDSResponse(**result)

        raise TypeError(
            "CDS hook handler must return CDSResponse or a dict with 'cards', "
            f"got {type(result).__name__}"
        )

    def _emit_hook_event(
        self,
        hook_type: str,
        service_id: str,
        request: CDSRequest,
        response: CDSResponse,
    ):
        """
        Emit an event for CDS hook invocation.

        Args:
            hook_type: The hook type being invoked (e.g., "patient-view")
            service_id: Id of the service that handled the request
            request: The CDSRequest object
            response: The CDSResponse object
        """
        # shortcut: custom creators from set_event_creator get only the positional
        # args, so their signature is unchanged but they get no service_id.
        self.events.emit_event(
            create_cds_hook_event,
            hook_type,
            request,
            response,
            use_events=self.use_events,
            extra_payload={"service_id": service_id},
        )

    def get_metadata(self) -> List[Dict[str, Any]]:
        """
        Get metadata for all registered hooks.

        Returns:
            List of hook metadata dictionaries
        """
        metadata = []

        for service_id, hook_metadata in self._handler_metadata.items():
            metadata.append(
                {
                    "hook": hook_metadata["hook"],
                    "id": service_id,
                    "title": hook_metadata["title"],
                    "description": hook_metadata["description"],
                    "usage_requirements": hook_metadata["usage_requirements"],
                }
            )

        return metadata
