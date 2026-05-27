Awesome! Since you love **microservices**, we can build this healthcare AI prototype as a **microservices architecture**. I’ll break it **step by step**, including **all code snippets, explanations, and service responsibilities**.

We’ll keep it **beginner-friendly**, so you can expand later into real enterprise-style services.

---

# **Healthcare AI Prototype — Microservices Approach**

**Goal:** Build a **RAG-based healthcare assistant** that answers questions about patients from notes/EHR data.

We’ll split responsibilities into **separate services**, which you can deploy independently.

---

## **Step 1: Define Microservices**

We will have **four main services**:

1. **Data Service** – Stores patient data (FHIR JSON), handles CRUD, prepares data chunks, generates embeddings.
2. **Vector Search Service** – Stores embeddings in Postgres + pgvector, performs similarity search.
3. **AI Service** – Uses OpenAI LLM to answer questions using retrieved chunks.
4. **API Gateway / Frontend** – Exposes a REST API to staff (or frontend UI) for asking questions.

Optional: **Auth / Audit Service** for HIPAA compliance later.

---

### **Service Responsibilities**

| Service               | Tech             | Responsibility                                                                   |
| --------------------- | ---------------- | -------------------------------------------------------------------------------- |
| Data Service          | Python + FastAPI | Load EHR/notes → chunk text → generate embeddings → push to vector DB            |
| Vector Search Service | Python + FastAPI | Store embeddings in pgvector → similarity search → return top chunks             |
| AI Service            | Python + FastAPI | Take question + retrieved chunks → send to LLM → return answer                   |
| API Gateway           | FastAPI / Nginx  | Expose endpoints → forward requests to AI service (optionally combine responses) |

---

## **Microservices Architecture**

This system is built as a chain of services that each own a single responsibility:

- `data_service` ingests patient JSON, chunks text, generates embeddings, and stores them in `Postgres + pgvector`.
- `vector_service` performs similarity search over patient embeddings and returns the most relevant chunks.
- `ai_service` embeds the question, calls `vector_service`, builds a prompt, and sends it to OpenAI.
- `api_gateway` exposes a single external endpoint and forwards requests to `ai_service`.

### Port mapping

- `data_service`: `8000`
- `vector_service`: `8001`
- `ai_service`: `8002`
- `api_gateway`: `8003`

### Demo model recommendation

For a low-cost demo, use these defaults:

- `EMBEDDING_MODEL=text-embedding-3-small`
- `VECTOR_DIM=1536`
- `LLM_MODEL=gpt-3.5-turbo`

Override these values in `.env` when you want higher-quality embeddings or a larger LLM.

```mermaid
flowchart TB
  Client[User / Frontend]
  Gateway[API Gateway\nPOST /query]
  AI[AI Service\nPOST /ask]
  Vector[Vector Service\nPOST /search]
  Data[Data Service\nPOST /load_patient_data]
  DB[Postgres + pgvector]
  OpenAI[OpenAI API]

  Client -->|POST /query| Gateway
  Gateway -->|patient_id + question| AI
  AI -->|question embedding| Vector
  Vector -->|retrieve chunks| DB
  AI -->|send prompt + receive answer| OpenAI
  Data -->|ingest + store embeddings| DB
```

---

## **Step 2: Set Up Your Environment**

### **Tech Stack**

* Python 3.11+
* FastAPI (REST services)
* Postgres + pgvector extension
* OpenAI GPT API
* Docker (for containerized microservices)
* Optional: Redis (for caching embeddings or AI responses)
* Optional: React frontend

### **Folder Structure**

```
healthcare-ai/
├─ data_service/
│  ├─ main.py
│  ├─ requirements.txt
├─ vector_service/
│  ├─ main.py
│  ├─ requirements.txt
├─ ai_service/
│  ├─ main.py
│  ├─ requirements.txt
├─ api_gateway/
│  ├─ main.py
│  ├─ requirements.txt
├─ docker-compose.yml
```

---

## **Step 3: Data Service**

**Responsibility:** Load patient data (FHIR JSON), split into chunks, generate embeddings, store in vector DB.

### **3.1 Install Dependencies**

```bash
pip install fastapi uvicorn openai psycopg2-binary pandas
```

---

### **3.2 Code Example (data_service/main.py)**

```python
from fastapi import FastAPI
import json
import openai
import psycopg2
from psycopg2.extras import execute_values

app = FastAPI()
openai.api_key = "YOUR_OPENAI_KEY"

# Connect to Postgres + pgvector
conn = psycopg2.connect(
    host="localhost",
    dbname="healthcare",
    user="postgres",
    password="postgres"
)

VECTOR_DIM = 1536  # OpenAI embedding size

def create_table():
    with conn.cursor() as cur:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS patient_chunks (
            id SERIAL PRIMARY KEY,
            patient_id TEXT,
            chunk TEXT,
            embedding VECTOR(1536)
        );
        """)
        conn.commit()

create_table()

def embed_text(text):
    res = openai.embeddings.create(
        input=text,
        model="text-embedding-3-large"
    )
    return res['data'][0]['embedding']

@app.post("/load_patient_data")
def load_patient(file_path: str):
    # Load FHIR JSON
    with open(file_path) as f:
        patient = json.load(f)
    
    patient_id = patient["id"]
    chunks = []

    # Convert notes, medications, labs into chunks
    notes = patient.get("notes", [])
    for note in notes:
        chunks.append(note)
    meds = patient.get("medications", [])
    for med in meds:
        chunks.append(f"{med['name']} {med['dose']} {med['frequency']}")
    labs = patient.get("labResults", [])
    for lab in labs:
        chunks.append(f"{lab['test']}: {lab['value']}")

    # Embed and store in vector DB
    records = []
    for chunk in chunks:
        embedding = embed_text(chunk)
        records.append((patient_id, chunk, embedding))
    
    with conn.cursor() as cur:
        execute_values(
            cur,
            "INSERT INTO patient_chunks (patient_id, chunk, embedding) VALUES %s",
            records
        )
        conn.commit()

    return {"status": "ok", "chunks_loaded": len(chunks)}
```

> This service takes **FHIR JSON**, splits into **chunks**, embeds them, and stores embeddings in **pgvector**.

---

## **Step 4: Vector Search Service**

**Responsibility:** Search the vector DB for top-k similar chunks to a question.

### **4.1 Install Dependencies**

```bash
pip install fastapi uvicorn psycopg2-binary numpy
```

---

### **4.2 Code Example (vector_service/main.py)**

```python
from fastapi import FastAPI
import psycopg2
import numpy as np

app = FastAPI()

conn = psycopg2.connect(
    host="localhost",
    dbname="healthcare",
    user="postgres",
    password="postgres"
)

VECTOR_DIM = 1536

@app.post("/search")
def search_vector(query_embedding: list, top_k: int = 5):
    query_embedding_str = ",".join(map(str, query_embedding))
    with conn.cursor() as cur:
        cur.execute(f"""
        SELECT chunk 
        FROM patient_chunks
        ORDER BY embedding <=> ARRAY[{query_embedding_str}]::vector
        LIMIT {top_k};
        """)
        results = [row[0] for row in cur.fetchall()]
    return {"chunks": results}
```

> The service receives **query embedding** and returns **top-k relevant chunks**.

---

## **Step 5: AI Service**

**Responsibility:** Combine retrieved chunks + user question → generate answer with LLM.

### **5.1 Install Dependencies**

```bash
pip install fastapi uvicorn openai requests
```

---

### **5.2 Code Example (ai_service/main.py)**

```python
from fastapi import FastAPI
import openai
import requests

app = FastAPI()
openai.api_key = "YOUR_OPENAI_KEY"

VECTOR_SERVICE_URL = "http://localhost:8001/search"

@app.post("/ask")
def ask_question(patient_id: str, question: str):
    # 1. Embed question
    embedding = openai.embeddings.create(
        input=question,
        model="text-embedding-3-large"
    )['data'][0]['embedding']

    # 2. Retrieve top chunks
    response = requests.post(VECTOR_SERVICE_URL, json={"query_embedding": embedding, "top_k": 5})
    chunks = response.json()['chunks']
    context = "\n".join(chunks)

    # 3. Generate answer
    prompt = f"""
    You are a healthcare assistant. Using the following patient info, answer the question.
    Context: {context}
    Question: {question}
    Answer:
    """

    completion = openai.ChatCompletion.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}]
    )

    return {"answer": completion.choices[0].message.content}
```

> The AI service is **stateless** — you can scale it horizontally.

---

## **Step 6: API Gateway / Frontend**

* This can be a simple FastAPI service exposing endpoints to staff.
* Calls **AI Service** under the hood.

```python
from fastapi import FastAPI
import requests

app = FastAPI()
AI_SERVICE_URL = "http://localhost:8002/ask"

@app.post("/query")
def query_patient(patient_id: str, question: str):
    resp = requests.post(AI_SERVICE_URL, json={"patient_id": patient_id, "question": question})
    return resp.json()
```

> Later you can add **auth, audit, logging, caching**.

---

## **Step 7: Dockerize Microservices**

* Each service has its **Dockerfile**:

```dockerfile
# Example for ai_service
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002"]
```

* Use **docker-compose** to run all services + Postgres + pgvector.

---

## **Step 8: Next Improvements**

1. Add **authentication & HIPAA compliance**
2. Connect directly to **FHIR EHR APIs** instead of JSON files
3. Add **multi-patient support**
4. Implement **caching** for frequent questions
5. Automate **note summarization, lab alerts, medication checks**
6. Scale services with **Kubernetes / AWS ECS**

---

### ✅ Step 6–8 Summary

You now have:

* **Data Service** → loads patient data, generates embeddings
* **Vector Service** → retrieves top relevant chunks
* **AI Service** → generates grounded answers using LLM
* **API Gateway** → exposes endpoints for staff / frontend

> This is a **full microservices healthcare AI RAG prototype**.

---

## **Example patient payload and service requests**

Use `sample_patient.json` to load patient data into the data service.

```bash
curl -X POST "http://localhost:8000/load_patient_data" \
  -H "Content-Type: application/json" \
  -d @sample_patient.json
```

Use the gateway to ask a question about the loaded patient:

```bash
curl -X POST "http://localhost:8003/query" \
  -H "Content-Type: application/json" \
  -d '{"patient_id": "patient-001", "question": "Does the patient have any chronic conditions?"}'
```

If you want to call the AI service directly:

```bash
curl -X POST "http://localhost:8002/ask" \
  -H "Content-Type: application/json" \
  -d '{"patient_id": "patient-001", "question": "What medications is the patient currently taking?"}'
```

If you want to call the vector service directly to inspect retrieved chunks:

```bash
curl -X POST "http://localhost:8001/search" \
  -H "Content-Type: application/json" \
  -d '{"patient_id": "patient-001", "query_embedding": [0.0, 0.0, 0.0], "top_k": 3}'
```

> Note: The direct vector call example uses a placeholder embedding. In practice, the AI service generates the question embedding and forwards it to the vector service.

---

If you want, I can **draw a full architecture diagram next** showing **how patient data flows through each microservice to produce AI answers**.

Do you want me to do that?
