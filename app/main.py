"""FastAPI application entry point."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config.settings import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Global Error Handlers ---


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Handle request validation errors with consistent format."""
    errors = exc.errors()
    first_error = errors[0] if errors else {}
    field = " -> ".join(str(loc) for loc in first_error.get("loc", [])) or None
    message = first_error.get("msg", "Validation error")

    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": message,
                "details": {
                    "field": field,
                    "reason": message,
                    "errors": [
                        {
                            "field": " -> ".join(str(loc) for loc in e.get("loc", [])),
                            "message": e.get("msg", ""),
                        }
                        for e in errors
                    ],
                },
            }
        },
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all handler for unhandled exceptions.

    Returns a consistent error response format and logs the error details
    without exposing internal information to the client.
    """
    logger.error(
        "Unhandled exception on %s %s: %s",
        request.method,
        request.url.path,
        str(exc),
        exc_info=True,
    )

    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred. Please try again later.",
                "details": None,
            }
        },
    )


# Router includes
from app.routers import auth

app.include_router(auth.router, prefix=settings.api_v1_prefix)

# Session router
from app.routers import session

app.include_router(session.router, prefix=settings.api_v1_prefix)

# Design generation router
from app.routers import designs

app.include_router(designs.router, prefix=settings.api_v1_prefix)

# Material customization router
from app.routers import materials

app.include_router(materials.router, prefix=settings.api_v1_prefix)

# Resource identification router
from app.routers import resources

app.include_router(resources.router, prefix=settings.api_v1_prefix)

# Accessory matching router
from app.routers import accessories

app.include_router(accessories.router, prefix=settings.api_v1_prefix)

# Virtual try-on router
from app.routers import tryon

app.include_router(tryon.router, prefix=settings.api_v1_prefix)

# Cost estimation router
from app.routers import cost

app.include_router(cost.router, prefix=settings.api_v1_prefix)


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": settings.app_name}
