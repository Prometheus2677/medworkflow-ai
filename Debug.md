# Debugging Strategy for healthcare-ai

This document describes the recommended debugging workflow for the microservices in this repository.

## 1. Reproduce the failure

1. Run the service stack:
   ```bash
   docker compose up -d --build
   ```
2. Exercise the failing endpoint with `curl` or a browser.
3. Confirm that the failure is reproducible before making code changes.

## 2. Check service status

Use `docker compose ps` to see which containers are running and if any exited.

```bash
docker compose ps
```

If a container is not running, inspect its startup logs immediately.

## 3. View logs for the failing service

Always inspect the service logs first.

```bash
docker compose logs --tail 100 <service_name>
```

For live streaming logs:

```bash
docker compose logs -f <service_name>
```

Example:

```bash
docker compose logs -f data_service
```

## 4. Read the exception details

The logs show the exact Python traceback and the line that failed. Common issues include:

- wrong OpenAI SDK usage
- missing environment variables
- PostgreSQL connection failures
- malformed request payloads
- syntax or import errors in mounted code

## 5. Debug the Python service directly

### 5.1 Use FastAPI debug mode

For local development, enable debug mode in the FastAPI app:

```python
app = FastAPI(title="Healthcare Data Service", debug=True)
```

This exposes more detailed error responses in the browser or via API clients.

### 5.2 Enable Uvicorn debug logs

Run the service with:

```bash
uvicorn main:app --reload --log-level debug
```

This prints request routing, startup events, and detailed exception output.

## 6. Check environment and configuration

If a container starts but the app fails at runtime, verify:

- `.env` values are correct
- `docker-compose.yml` includes `env_file: .env`
- `docker compose up -d --build` was run after `.env` changes
- service ports and hostnames are correct

## 7. Use direct container access when needed

If logs are insufficient, shell into the container:

```bash
docker compose exec <service_name> sh
```

Then run commands like:

```bash
python main.py
python -c "import openai; print(openai.__file__)"
```

## 8. Check code and service boundaries

For this repository, the most relevant services are:

- `data_service` on port `8000`
- `vector_service` on port `8001`
- `ai_service` on port `8002`
- `api_gateway` on port `8003`

If one service fails, make sure upstream and downstream calls are passing the correct payload.

## 9. Debug common errors in this project

### OpenAI SDK errors

If logs say `module 'openai' has no attribute 'Embeddings'`, use:

```python
openai.embeddings.create(...)
```

### PostgreSQL connection issues

Verify that the `postgres` container is healthy and that service names match the `.env` values.

### Hot reload / source update issues

If code changes are not reflected, restart the container:

```bash
docker compose restart <service_name>
```

If environment changes were made, recreate containers:

```bash
docker compose up -d --build
```

## 10. Confirm the fix

After updating code or config:

1. Restart or recreate the affected service.
2. Re-run the failing request.
3. Confirm the response is now correct.

## 11. Keep the workflow simple

- Use logs first.
- Reproduce before changing code.
- Fix one service at a time.
- Use `docker compose logs -f` for live debugging.

---

This file is your single-source debugging checklist for the `healthcare-ai` microservices stack.