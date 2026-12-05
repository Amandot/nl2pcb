# NL2PCB: Natural Language to Printed Circuit Board

This project combines a Next.js frontend, a Python-based FastAPI backend, and an ML pipeline to generate manufacturable, EMC-optimized PCBs from natural language specifications.

## Project Structure

```text
.
├── backend/          # FastAPI server, ML workers, and orchestration logic
├── pipeline/         # Core ML algorithms (GNN placement, CNN surrogate scoring, NSGA-II)
├── src/              # Next.js frontend (App Router, UI components, Chat interface)
├── data/             # Circuit datasets and artifacts
├── checkpoints/      # Pre-trained model weights
├── docker-compose.yml# Container orchestration
└── package.json      # Frontend dependencies
```

## Prerequisites

Before running the project, make sure you have the following installed:
- [Node.js](https://nodejs.org/) (v18+)
- [Python](https://www.python.org/) (3.10+)
- [Docker](https://www.docker.com/) (Optional, but recommended for production deployment)

### API Keys Setup

This project uses the Gemini AI SDK for both the frontend assistant and backend NLP parsing. You need to configure your Gemini API key in two places.

1. **Backend Environment**
   Create a `.env` file in the `backend/` directory:
   ```bash
   # backend/.env
   GEMINI_API_KEY=your_gemini_api_key_here
   ```

2. **Frontend Environment**
   Create a `.env.local` file in the root directory:
   ```bash
   # .env.local
   GEMINI_API_KEY=your_gemini_api_key_here
   GOOGLE_GENERATIVE_AI_API_KEY=your_gemini_api_key_here
   ```

## How to Run (Local Development)

To run the project in development mode, you need to start the frontend, backend, and background worker.

### 1. Start the Backend Server
Open a terminal, install the dependencies, and start the FastAPI server:
```bash
pip install -r backend/requirements.txt
python -m uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```
The backend will run on `http://localhost:8000`.

### 2. Start the Backend Worker (Optional Health Monitor)
The current worker process publishes a heartbeat and reports the available compute device. The FastAPI server currently executes the NLU, schematic, GNN placement, and NSGA-II layout stages when jobs are submitted, so this process is not a separate pipeline executor. Open a new terminal if you want the worker heartbeat running:
```bash
python backend/worker.py
```

### 3. Start the Frontend Application
Open a third terminal, install the Node packages, and start the Next.js dev server:
```bash
npm install
npm run dev
```
Open [http://localhost:3000](http://localhost:3000) with your browser to access the NL2PCB interface.

The application flow above runs the pipeline stages on demand through the backend API. The standalone DVC data-generation and model-training pipeline in `dvc.yaml` is separate; run it explicitly with `dvc repro` when you need to regenerate datasets or train model checkpoints.

---

## How to Run (Docker)

If you prefer to run the entire stack using Docker Compose without installing local dependencies:

```bash
docker-compose up --build
```

This will spin up three containers:
- `nl2pcb-backend`: The FastAPI orchestration server (Port 8000).
- `nl2pcb-worker`: The compute worker service.
- `nl2pcb-frontend`: The Next.js web application (Port 3000).

Once the containers are running, navigate to [http://localhost:3000](http://localhost:3000).

## Learn More

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [FastAPI Documentation](https://fastapi.tiangolo.com/) - learn about FastAPI framework.
