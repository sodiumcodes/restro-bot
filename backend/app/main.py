"""
Main application entry point for Cafe Chatbot.

Responsibilities:
- Initialize the FastAPI application.
- Configure CORS.
- Initialize LLM and menu retrieval services.
- Build and compile the LangGraph workflow.
- Manage application startup and shutdown.
"""

import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.security import is_jwt_secret_valid
from app.errors.handlers import register_exception_handlers
from app.llm.llm_router import get_llm
from app.llm.graph import build_graph
from app.llm.retrieval import MenuRetriever

logger = logging.getLogger(__name__)

# --------------------------------------------------
# Application lifespan
# --------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Initialize application resources during startup and release them during shutdown.
    """

    print("\nStarting Cafe Chatbot...")
    if not is_jwt_secret_valid(settings.JWT_SECRET_KEY):
        logger.warning(
            "JWT_SECRET_KEY is missing, default, or shorter than 32 characters; "
            "staff login and token verification are disabled."
        )

    # Step 1: Initialize LLM router.
    llm = get_llm(temperature=settings.LLM_TEMPERATURE)

    # Step 2: Initialize menu retriever.
    menu_retriever = MenuRetriever()

    # Step 3: Build and compile LangGraph workflow.
    graph = build_graph(
        llm=llm,
        retrieval_fn=menu_retriever.retrieve,
    )

    # Step 4: Store resources in application state.
    app.state.menu_retriever = menu_retriever
    app.state.graph = graph

    print("LLM router initialized.")
    print("Menu retriever initialized.")
    print("LangGraph workflow compiled.")
    print("Cafe Chatbot is ready!\n")

    yield

    # Shutdown: release resources.
    menu_retriever.close()

    print("\nCafe Chatbot shut down.")


# --------------------------------------------------
# FastAPI application
# --------------------------------------------------

app = FastAPI(
    title=settings.APP_NAME,
    debug=settings.DEBUG,
    version="1.0.0",
    lifespan=lifespan,
)
register_exception_handlers(app)


# --------------------------------------------------
# CORS configuration
# --------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --------------------------------------------------
# API router registration
# --------------------------------------------------
from app.api.v1 import router
# Importing the endpoint modules registers their routes on the routers.
from app.api.v1.endpoints import health_endpoint, cafes_endpoint, sessions_endpoint, chat_endpoint, cart_endpoint, orders_endpoint, staff_endpoint  # noqa: F401
app.include_router(router.health_router)
app.include_router(router.cafe_router)
app.include_router(router.session_router)
app.include_router(router.chat_router)
app.include_router(router.cart_router)
app.include_router(router.order_router)
app.include_router(router.staff_auth_router)
app.include_router(router.staff_router)

# --------------------------------------------------
# Root endpoint
# --------------------------------------------------
@app.get("/")
async def root():
    return {
        "message": "Welcome to Cafe Chatbot API"
    }
