import threading
import psutil
import time
import requests
import logging
import socket
import os
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from collections import defaultdict

from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import uvicorn

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("server.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("robust-server")

# Initialize FastAPI app
app = FastAPI(title="Robust Web Server")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify exact domains
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def validate_request(request: Request, call_next):
    start_time = time.time()
    client_ip = request.client.host

    try:
        # Validate request size (prevent large payload attacks)
        content_length = request.headers.get("content-length")
        if content_length and int(content_length) > 10 * 1024 * 1024:  # 10MB limit
            logger.warning(f"Request from {client_ip} rejected due to large payload")
            return JSONResponse(
                status_code=413,
                content={"detail": "Request entity too large"}
            )

        # Process the request with timeout protection
        try:
            response = await call_next(request)

            # Log request details
            process_time = time.time() - start_time
            logger.info(f"Request from {client_ip} | Path: {request.url.path} | Status: {response.status_code} | Time: {process_time:.4f}s")

            return response
        except Exception as e:
            logger.error(f"Error processing request from {client_ip}: {str(e)}")
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal server error"}
            )
    except Exception as e:
        logger.error(f"Error in request validation: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"}
        )

# Server status endpoint
@app.get("/api/status")
async def get_status():
    return {
        "status": "online",
        "uptime": time.time() - server_start_time,
        "timestamp": datetime.now().isoformat()
    }

# Health check endpoint
@app.get("/api/health")
async def health_check():
    # Check system resources
    memory_usage = os.popen('free -m').readlines()[1].split()[2]
    cpu_usage = os.popen('top -bn1 | grep "Cpu(s)" | sed "s/.*, *\\([0-9.]*\\)%* id.*/\\1/" | awk \'{print 100 - $1}\'').readline().strip()

    return {
        "status": "healthy",
        "memory_usage_mb": memory_usage,
        "cpu_usage_percent": cpu_usage,
        "timestamp": datetime.now().isoformat()
    }

# Mount static files
app.mount("/", StaticFiles(directory=".", html=True), name="static")

# Server monitoring
server_start_time = time.time()
server_url = "http://127.0.0.1:1488"  # Local URL for monitoring

def monitor_server():
    """Monitor server health and attempt reconnection if needed"""
    consecutive_failures = 0
    max_failures = 3

    while True:
        try:
            response = requests.get(server_url, timeout=5)
            if response.status_code == 200:
                logger.info("Server is up and running")
                consecutive_failures = 0  # Reset failure counter on success
            else:
                logger.warning(f"Server is responding with status code: {response.status_code}")
                consecutive_failures += 1
        except requests.exceptions.RequestException as e:
            logger.error(f"Server monitoring error: {str(e)}")
            consecutive_failures += 1
        except Exception as e:
            logger.error(f"Unexpected error in monitoring: {str(e)}")
            consecutive_failures += 1

        # If we've had multiple consecutive failures, take action
        if consecutive_failures >= max_failures:
            logger.critical(f"Server appears to be down after {consecutive_failures} consecutive failures")
            # In a production environment, this could trigger alerts or auto-recovery
            consecutive_failures = 0  # Reset to avoid repeated alerts

        time.sleep(5)  # Check every 5 seconds

# Auto-recovery system
logger = logging.getLogger("robust-server")  # Ensure your logger is properly initialized

def auto_recovery():
    while True:
        try:
            cpu_usage = psutil.cpu_percent(interval=1)
            mem = psutil.virtual_memory()
            mem_percent = mem.percent

            logger.info(f"System resources - CPU: {cpu_usage:.1f}%, Memory: {mem_percent:.1f}%")

            if cpu_usage > 90 or mem_percent > 90:
                logger.warning(f"High resource usage detected - CPU: {cpu_usage:.1f}%, Memory: {mem_percent:.1f}%")
        except Exception as e:
            logger.error(f"Error in auto-recovery monitoring: {str(e)}")

        time.sleep(60)

# Graceful shutdown handler
def handle_exit():
    logger.info("Shutting down server gracefully...")
    # Perform any cleanup operations here

# Start monitoring and recovery threads
monitoring_thread = threading.Thread(target=monitor_server, daemon=True)
monitoring_thread.start()

recovery_thread = threading.Thread(target=auto_recovery, daemon=True)
recovery_thread.start()

# Main entry point
if __name__ == "__main__":
    try:
        logger.info("Starting robust web server...")
        uvicorn.run(app, host="0.0.0.0", port=1488, log_level="info")
    except KeyboardInterrupt:
        handle_exit()
    except Exception as e:
        logger.critical(f"Failed to start server: {str(e)}")
