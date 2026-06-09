#!/usr/bin/env python3
"""
FHIR Data Loader Script
Loads sample patient data into HAPI FHIR Server
"""

import httpx
import json
import sys
from datetime import datetime
from pathlib import Path

FHIR_URL = "http://localhost:8080/fhir"
TIMEOUT = 30

class Colors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    END = '\033[0m'

def print_success(text):
    print(f"{Colors.GREEN}✓ {text}{Colors.END}")

def print_error(text):
    print(f"{Colors.RED}✗ {text}{Colors.END}")

def print_info(text):
    print(f"{Colors.YELLOW}ℹ {text}{Colors.END}")

def create_sample_patient(name_first: str, name_family: str, mrn: str):
    """Create a sample patient"""
    return {
        "resourceType": "Patient",
        "identifier": [{
            "system": "http://example.com/mrn",
            "value": mrn
        }],
        "name": [{
            "given": [name_first],
            "family": name_family
        }],
        "gender": "male",
        "birthDate": "1960-01-15",
        "contact": [{
            "system": "email",
            "value": f"{name_first.lower()}.{name_family.lower()}@example.com"
        }],
        "address": [{
            "use": "home",
            "line": ["123 Main Street"],
            "city": "Springfield",
            "state": "IL",
            "postalCode": "62701"
        }]
    }

def create_sample_condition(patient_id: str, code: str, display: str, status: str = "active"):
    """Create a condition (diagnosis)"""
    return {
        "resourceType": "Condition",
        "subject": {"reference": f"Patient/{patient_id}"},
        "code": {
            "coding": [{
                "system": "http://snomed.info/sct",
                "code": code,
                "display": display
            }]
        },
        "status": status,
        "onsetDateTime": "2020-01-15T00:00:00Z",
        "recordedDate": datetime.now().isoformat() + "Z"
    }

def create_sample_observation(patient_id: str, code: str, display: str, value: float, unit: str):
    """Create an observation (lab result)"""
    return {
        "resourceType": "Observation",
        "subject": {"reference": f"Patient/{patient_id}"},
        "status": "final",
        "category": [{
            "coding": [{
                "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                "code": "laboratory"
            }]
        }],
        "code": {
            "coding": [{
                "system": "http://loinc.org",
                "code": code,
                "display": display
            }]
        },
        "effectiveDateTime": datetime.now().isoformat() + "Z",
        "valueQuantity": {
            "value": value,
            "unit": unit,
            "system": "http://unitsofmeasure.org"
        }
    }

def create_sample_medication_statement(patient_id: str, medication: str, dosage: str):
    """Create a medication statement"""
    return {
        "resourceType": "MedicationStatement",
        "subject": {"reference": f"Patient/{patient_id}"},
        "status": "active",
        "medicationCodeableConcept": {
            "coding": [{
                "system": "http://www.nlm.nih.gov/research/umls/rxnorm",
                "display": medication
            }]
        },
        "effectiveDateTime": "2023-06-15T00:00:00Z",
        "dosage": [{
            "text": dosage
        }]
    }

def upload_resource(resource):
    """Upload a FHIR resource to the server"""
    resource_type = resource.get('resourceType')
    
    try:
        response = httpx.post(
            f"{FHIR_URL}/{resource_type}",
            json=resource,
            headers={"Content-Type": "application/fhir+json"},
            timeout=TIMEOUT
        )
        
        if response.status_code in [200, 201]:
            result = response.json()
            resource_id = result.get('id')
            print_success(f"{resource_type} created: {resource_id}")
            return resource_id
        else:
            print_error(f"Failed to create {resource_type}: HTTP {response.status_code}")
            print_info(f"Response: {response.text[:100]}")
            return None
    except Exception as e:
        print_error(f"Error uploading {resource_type}: {str(e)}")
        return None

def load_sample_patients():
    """Load sample patients with their conditions, observations, and medications"""
    
    print(f"\n{Colors.BLUE}{'='*60}")
    print(f"  FHIR Data Loader - Loading Sample Patients")
    print(f"{'='*60}{Colors.END}\n")
    
    samples = [
        {
            "patient": create_sample_patient("John", "Doe", "MRN-001"),
            "conditions": [
                ("44054006", "Diabetes mellitus type 2"),
                ("59621000", "Essential hypertension")
            ],
            "observations": [
                ("2345-7", "Glucose", 145.0, "mg/dL"),
                ("3141-9", "Weight measured", 85.0, "kg"),
                ("8480-6", "Systolic blood pressure", 138.0, "mmHg")
            ],
            "medications": [
                ("Metformin 500mg", "One tablet twice daily"),
                ("Lisinopril 10mg", "One tablet daily")
            ]
        },
        {
            "patient": create_sample_patient("Jane", "Smith", "MRN-002"),
            "conditions": [
                ("389141003", "Asthma")
            ],
            "observations": [
                ("2345-7", "Glucose", 95.0, "mg/dL"),
                ("3141-9", "Weight measured", 65.0, "kg")
            ],
            "medications": [
                ("Albuterol inhaler", "As needed for symptoms"),
                ("Fluticasone propionate inhaler", "Twice daily")
            ]
        },
        {
            "patient": create_sample_patient("Robert", "Johnson", "MRN-003"),
            "conditions": [
                ("55680006", "Myocardial infarction"),
                ("59621000", "Essential hypertension")
            ],
            "observations": [
                ("2345-7", "Glucose", 105.0, "mg/dL"),
                ("3141-9", "Weight measured", 88.0, "kg"),
                ("2164-2", "Creatinine in Serum", 0.95, "mg/dL")
            ],
            "medications": [
                ("Aspirin 81mg", "One tablet daily"),
                ("Atorvastatin 20mg", "One tablet daily"),
                ("Metoprolol 50mg", "Twice daily")
            ]
        }
    ]
    
    for i, sample in enumerate(samples, 1):
        print(f"\n{Colors.BLUE}Loading Sample Patient {i}/3{Colors.END}")
        
        # Create patient
        patient_resource = sample["patient"]
        patient_name = f"{patient_resource['name'][0]['given'][0]} {patient_resource['name'][0]['family']}"
        print_info(f"Creating patient: {patient_name}")
        
        patient_id = upload_resource(patient_resource)
        if not patient_id:
            print_error(f"Failed to create patient {patient_name}. Skipping...")
            continue
        
        # Create conditions
        print_info(f"Creating {len(sample['conditions'])} condition(s)")
        for code, display in sample["conditions"]:
            condition = create_sample_condition(patient_id, code, display)
            upload_resource(condition)
        
        # Create observations
        print_info(f"Creating {len(sample['observations'])} observation(s)")
        for code, display, value, unit in sample["observations"]:
            observation = create_sample_observation(patient_id, code, display, value, unit)
            upload_resource(observation)
        
        # Create medications
        print_info(f"Creating {len(sample['medications'])} medication(s)")
        for medication, dosage in sample["medications"]:
            med_statement = create_sample_medication_statement(patient_id, medication, dosage)
            upload_resource(med_statement)
    
    print(f"\n{Colors.GREEN}Sample data loading complete!{Colors.END}\n")

def load_from_json_file(filepath: str):
    """Load patient data from a JSON file"""
    try:
        with open(filepath, 'r') as f:
            data = json.load(f)
        
        if isinstance(data, list):
            resources = data
        elif isinstance(data, dict) and data.get('resourceType') == 'Bundle':
            resources = [entry['resource'] for entry in data.get('entry', [])]
        else:
            resources = [data]
        
        print(f"\n{Colors.BLUE}{'='*60}")
        print(f"  FHIR Data Loader - Loading from {filepath}")
        print(f"{'='*60}{Colors.END}\n")
        
        print_info(f"Found {len(resources)} resource(s)")
        
        for resource in resources:
            upload_resource(resource)
        
        print(f"\n{Colors.GREEN}File loading complete!{Colors.END}\n")
        
    except FileNotFoundError:
        print_error(f"File not found: {filepath}")
    except json.JSONDecodeError:
        print_error(f"Invalid JSON in: {filepath}")
    except Exception as e:
        print_error(f"Error loading file: {str(e)}")

def main():
    if len(sys.argv) > 1:
        filepath = sys.argv[1]
        load_from_json_file(filepath)
    else:
        load_sample_patients()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n{Colors.YELLOW}Loading interrupted by user{Colors.END}\n")
        sys.exit(1)
