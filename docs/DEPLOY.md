# Deploy BaySaver

BaySaver serves its built dashboard and API from one container. The deployment
files (`Dockerfile`, `.dockerignore`, `render.yaml`, and the CI workflow) belong
at the repository root; no separate deployment directory is required.

## Deploy with Render

1. Sign in to Render with GitHub and select **New → Blueprint**.
2. Select the BaySaver repository. Render reads `render.yaml` and builds the
   Docker service from the repository root.
3. When prompted, set `GROQ_API_KEY` using the key Alisha shared privately.
   Never commit the key or post it in a team chat.
4. Confirm `LLM_MODEL` is `openai/gpt-oss-120b`, then deploy.
5. After the service is healthy, open its Render URL. Click **Reset**, then
   **Fast mode**; all four stuck cars should be unstuck.

The service health check is `/api/health`. On Render's free plan, the service
may sleep when idle and take about a minute to wake; Fast mode can take around
25 seconds on the free instance.

## Run locally with Docker

From the repository root:

```sh
docker build -t baysaver .
docker run --rm -p 8000:8000 baysaver
```

Open <http://localhost:8000>, click **Reset**, then **Fast mode**. The app can
run Fast mode without an LLM key; AI mode uses the rule-based fallback when no
key is configured.

## Continuous integration

GitHub Actions runs backend tests, builds the dashboard, and builds and smoke
tests the Docker image on pushes and pull requests targeting `main`.
