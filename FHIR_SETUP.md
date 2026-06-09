# FHIR Server Setup & Configuration Guide

## Overview

This guide covers the setup and usage of **HAPI FHIR Server v6.7.0** integrated into your Healthcare AI project. HAPI FHIR is an open-source FHIR server that runs as a Docker container and uses PostgreSQL for storage.

---

## Prerequisites

✅ Docker installed and running  
✅ Docker Compose installed  
✅ PostgreSQL 12+ (included in docker-compose.yml)  
✅ Working internet connection (to pull Docker images)

---

## Step 1: Start the FHIR Server

Navigate to your project directory and start all services:

```bash
cd /home/master/workspace/healthcare-ai
docker-compose up -d
```

**What happens:**
- PostgreSQL starts and creates two databases: `healthcare` and `fhir`
- HAPI FHIR Server initializes and connects to the `fhir` database
- Your microservices (data_service, vector_service, ai_service, api_gateway) start
- All services establish network connectivity

**Check status:**

```bash
docker-compose ps
```

You should see all services with status `Up` or `healthy`.

---

## Step 2: Verify FHIR Server is Running

### Option A: Browser

Open your browser and visit:
```
http://localhost:8080/fhir/metadata
```

You should see a FHIR **Capability Statement** in JSON format:

```json
{
  "resourceType": "CapabilityStatement",
  "status": "active",
  "date": "2024-01-15T10:30:00Z",
  "software": {
    "name": "HAPI FHIR Server"
  },
  ...
}
```

### Option B: Terminal (curl)

```bash
curl -s http://localhost:8080/fhir/metadata | jq .
```

### Option C: Docker Logs

```bash
docker-compose logs fhir_server
```

Look for:
```
Tomcat started on port(s): 8080 (http)
```

---

## Step 3: Create a Test Patient

The FHIR server accepts FHIR resources (Patient, Observation, MedicationStatement, etc.) via REST API.

### Create a Patient

```bash
curl -X POST http://localhost:8080/fhir/Patient \
  -H "Content-Type: application/fhir+json" \
  -d '{
    "resourceType": "Patient",
    "name": [{
      "given": ["John"],
      "family": "Doe"
    }],
    "gender": "male",
    "birthDate": "1980-01-15",
    "contact": [{
      "system": "email",
      "value": "john.doe@example.com"
    }]
  }'
```

**Response (201 Created):**
```json
{
  "resourceType": "Patient",
  "id": "1234567890",
  "meta": {
    "versionId": "1",
    "lastUpdated": "2024-01-15T10:45:00Z"
  },
  "name": [{
    "given": ["John"],
    "family": "Doe"
  }],
  ...
}
```

**Save the Patient ID** (e.g., `1234567890`) for next steps.

---

## Step 4: Add Observations (Lab Results)

Create lab results linked to the patient:

```bash
PATIENT_ID="1234567890"  # Replace with actual ID from Step 3

curl -X POST http://localhost:8080/fhir/Observation \
  -H "Content-Type: application/fhir+json" \
  -d "{
    \"resourceType\": \"Observation\",
    \"status\": \"final\",
    \"category\": [{
      \"coding\": [{
        \"system\": \"http://terminology.hl7.org/CodeSystem/observation-category\",
        \"code\": \"laboratory\"
      }]
    }],
    \"code\": {
      \"coding\": [{
        \"system\": \"http://loinc.org\",
        \"code\": \"2345-7\",
        \"display\": \"Glucose [Mass/volume] in Serum or Plasma\"
      }]
    },
    \"subject\": {
      \"reference\": \"Patient/$PATIENT_ID\"
    },
    \"effectiveDateTime\": \"2024-01-15T09:00:00Z\",
    \"valueQuantity\": {
      \"value\": 110,
      \"unit\": \"mg/dL\",
      \"system\": \"http://unitsofmeasure.org\",
      \"code\": \"mg/dL\"
    }
  }"
```

---

## Step 5: Query FHIR Data

### Get All Patients

```bash
curl http://localhost:8080/fhir/Patient | jq .
```

### Get Specific Patient

```bash
curl http://localhost:8080/fhir/Patient/1234567890 | jq .
```

### Get Patient Observations

```bash
curl "http://localhost:8080/fhir/Observation?subject=Patient/1234567890" | jq .
```

### Search by Name

```bash
curl "http://localhost:8080/fhir/Patient?name=John" | jq .
```

---

## Step 6: Integrate with Your Data Service

Your `data_service` can now pull FHIR data from the server and process it for embeddings.

### Update `data_service/main.py`

Add a route to fetch FHIR data:

```python
import httpx
from fastapi import FastAPI, HTTPException

app = FastAPI()

FHIR_SERVER_URL = "http://fhir_server:8080/fhir"

@app.get("/fetch-fhir-patient/{patient_id}")
async def fetch_fhir_patient(patient_id: str):
    """Fetch patient data from FHIR server"""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{FHIR_SERVER_URL}/Patient/{patient_id}")
            response.raise_for_status()
            return response.json()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/fetch-fhir-observations/{patient_id}")
async def fetch_fhir_observations(patient_id: str):
    """Fetch observations for a patient"""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{FHIR_SERVER_URL}/Observation",
                params={"subject": f"Patient/{patient_id}"}
            )
            response.raise_for_status()
            return response.json()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
```

### Update `.env.example`

```env
FHIR_SERVER_URL=http://fhir_server:8080/fhir
```

---

## Step 7: Common FHIR Resource Examples

### Medication Statement

```json
{
  "resourceType": "MedicationStatement",
  "status": "active",
  "subject": {"reference": "Patient/1234567890"},
  "medicationCodeableConcept": {
    "coding": [{
      "system": "http://www.nlm.nih.gov/research/umls/rxnorm",
      "code": "854,890",
      "display": "Aspirin 500mg oral tablet"
    }]
  },
  "effectiveDateTime": "2024-01-01T00:00:00Z",
  "dosage": [{
    "text": "One tablet twice daily"
  }]
}
```

### Condition (Diagnosis)

```json
{
  "resourceType": "Condition",
  "status": "active",
  "subject": {"reference": "Patient/1234567890"},
  "code": {
    "coding": [{
      "system": "http://snomed.info/sct",
      "code": "44054006",
      "display": "Diabetes mellitus type 2"
    }]
  },
  "onsetDateTime": "2015-06-15T00:00:00Z"
}
```

---

## Step 8: Upload Sample Data

Use the provided `sample_patient.json` and load it into FHIR:

```bash
# First, create the patient from sample_patient.json
curl -X POST http://localhost:8080/fhir/Patient \
  -H "Content-Type: application/fhir+json" \
  -d @sample_patient.json
```

---

## Troubleshooting

### FHIR Server not starting

```bash
# Check logs
docker-compose logs fhir_server

# Ensure postgres is healthy
docker-compose ps

# Restart the service
docker-compose restart fhir_server
```

### Connection refused on port 8080

```bash
# Check if port 8080 is in use
lsof -i :8080

# If in use, either:
# 1. Stop the process: kill -9 <PID>
# 2. Or change port in docker-compose.yml: 8081:8080
```

### Database errors

```bash
# Check postgres logs
docker-compose logs postgres

# Reset the FHIR database
docker-compose exec postgres psql -U postgres -c "DROP DATABASE IF EXISTS fhir; CREATE DATABASE fhir;"
docker-compose restart fhir_server
```

### FHIR API returning 404

```bash
# Verify correct endpoint
curl http://localhost:8080/fhir/metadata

# If 404, wait 30-60 seconds for server initialization
docker-compose logs fhir_server | tail -20
```

---

## Useful FHIR Endpoints

| Resource | Endpoint |
|----------|----------|
| Capability Statement | `GET /metadata` |
| Create Patient | `POST /Patient` |
| Get Patient | `GET /Patient/{id}` |
| Search Patients | `GET /Patient?name=John&gender=male` |
| Create Observation | `POST /Observation` |
| Get Observations | `GET /Observation?subject=Patient/{id}` |
| Create Condition | `POST /Condition` |
| Create Medication | `POST /Medication` |

---

## Next Steps

1. ✅ Start FHIR server and verify it's running
2. ✅ Create test patients and observations
3. ✅ Integrate FHIR data fetching into `data_service`
4. ✅ Process FHIR data for embeddings (chunks → vectors)
5. ✅ Use RAG to query patient data with AI

---

## References

- **HAPI FHIR Documentation:** https://hapifhir.io/
- **FHIR Official Spec:** https://www.hl7.org/fhir/
- **FHIR Patient Resource:** https://www.hl7.org/fhir/patient.html
- **FHIR Observation Resource:** https://www.hl7.org/fhir/observation.html
- **Docker Hub HAPI FHIR:** https://hub.docker.com/r/hapiproject/hapi
