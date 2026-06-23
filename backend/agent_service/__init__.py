"""LiveKit Agents service (ADR 0002). Runs as a SEPARATE worker process with its
own venv (`requirements-agent.txt`), isolated from the FastAPI backend's deps."""
