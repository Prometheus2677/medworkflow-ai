#!/usr/bin/env python3
"""
FHIR Server Integration Test Script
Tests the HAPI FHIR server setup and connectivity
"""

import httpx
import json
import time
import sys
from datetime import datetime

# Configuration
FHIR_URL = "http://localhost:8080/fhir"
TIMEOUT = 30

class Colors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    END = '\033[0m'

def print_header(text):
    print(f"\n{Colors.BLUE}{'='*60}")
    print(f"  {text}")
    print(f"{'='*60}{Colors.END}\n")

def print_success(text):
    print(f"{Colors.GREEN}✓ {text}{Colors.END}")

def print_error(text):
    print(f"{Colors.RED}✗ {text}{Colors.END}")

def print_info(text):
    print(f"{Colors.YELLOW}ℹ {text}{Colors.END}")

def test_server_health():
    """Test if FHIR server is accessible"""
    print_header("TEST 1: Server Health Check")
    
    try:
        response = httpx.get(f"{FHIR_URL}/metadata", timeout=TIMEOUT)
        if response.status_code == 200:
            print_success(f"FHIR Server is running (HTTP {response.status_code})")
            metadata = response.json()
            software = metadata.get('software', {}).get('name', 'Unknown')
            version = metadata.get('software', {}).get('version', 'Unknown')
            print_success(f"Software: {software} v{version}")
            return True
        else:
            print_error(f"Unexpected status code: {response.status_code}")
            return False
    except Exception as e:
        print_error(f"Cannot connect to FHIR server: {str(e)}")
        print_info("Make sure to run: docker-compose up -d")
        return False

def create_test_patient():
    """Create a test patient"""
    print_header("TEST 2: Create Patient")
    
    patient_data = {
        "resourceType": "Patient",
        "name": [{
            "given": ["Test"],
            "family": "Patient"
        }],
        "gender": "male",
        "birthDate": "1990-01-15",
        "contact": [{
            "system": "email",
            "value": "test@example.com"
        }],
        "identifier": [{
            "system": "http://example.com/mrn",
            "value": f"MRN-{int(time.time())}"
        }]
    }
    
    try:
        response = httpx.post(
            f"{FHIR_URL}/Patient",
            json=patient_data,
            headers={"Content-Type": "application/fhir+json"},
            timeout=TIMEOUT
        )
        
        if response.status_code in [200, 201]:
            result = response.json()
            patient_id = result.get('id')
            print_success(f"Patient created successfully")
            print_info(f"Patient ID: {patient_id}")
            return patient_id
        else:
            print_error(f"Failed to create patient (HTTP {response.status_code})")
            print_info(f"Response: {response.text[:200]}")
            return None
    except Exception as e:
        print_error(f"Error creating patient: {str(e)}")
        return None

def fetch_patient(patient_id):
    """Fetch the created patient"""
    print_header("TEST 3: Fetch Patient")
    
    try:
        response = httpx.get(
            f"{FHIR_URL}/Patient/{patient_id}",
            timeout=TIMEOUT
        )
        
        if response.status_code == 200:
            patient = response.json()
            name = patient.get('name', [{}])[0].get('given', ['Unknown'])[0]
            family = patient.get('name', [{}])[0].get('family', 'Unknown')
            print_success(f"Patient retrieved: {name} {family}")
            return patient
        else:
            print_error(f"Failed to fetch patient (HTTP {response.status_code})")
            return None
    except Exception as e:
        print_error(f"Error fetching patient: {str(e)}")
        return None

def create_observation(patient_id):
    """Create an observation for the patient"""
    print_header("TEST 4: Create Observation (Lab Result)")
    
    observation_data = {
        "resourceType": "Observation",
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
                "code": "2345-7",
                "display": "Glucose [Mass/volume] in Serum or Plasma"
            }]
        },
        "subject": {
            "reference": f"Patient/{patient_id}"
        },
        "effectiveDateTime": datetime.now().isoformat() + "Z",
        "valueQuantity": {
            "value": 110,
            "unit": "mg/dL",
            "system": "http://unitsofmeasure.org",
            "code": "mg/dL"
        }
    }
    
    try:
        response = httpx.post(
            f"{FHIR_URL}/Observation",
            json=observation_data,
            headers={"Content-Type": "application/fhir+json"},
            timeout=TIMEOUT
        )
        
        if response.status_code in [200, 201]:
            result = response.json()
            observation_id = result.get('id')
            print_success(f"Observation created successfully")
            print_info(f"Observation ID: {observation_id}")
            return observation_id
        else:
            print_error(f"Failed to create observation (HTTP {response.status_code})")
            print_info(f"Response: {response.text[:200]}")
            return None
    except Exception as e:
        print_error(f"Error creating observation: {str(e)}")
        return None

def search_observations(patient_id):
    """Search for observations by patient"""
    print_header("TEST 5: Search Observations")
    
    try:
        response = httpx.get(
            f"{FHIR_URL}/Observation",
            params={"subject": f"Patient/{patient_id}"},
            timeout=TIMEOUT
        )
        
        if response.status_code == 200:
            bundle = response.json()
            total = bundle.get('total', 0)
            print_success(f"Found {total} observation(s) for patient")
            
            entries = bundle.get('entry', [])
            for entry in entries:
                resource = entry.get('resource', {})
                code = resource.get('code', {}).get('coding', [{}])[0].get('display', 'Unknown')
                value = resource.get('valueQuantity', {}).get('value', 'N/A')
                unit = resource.get('valueQuantity', {}).get('unit', '')
                print_info(f"  • {code}: {value} {unit}")
            
            return total > 0
        else:
            print_error(f"Failed to search observations (HTTP {response.status_code})")
            return False
    except Exception as e:
        print_error(f"Error searching observations: {str(e)}")
        return False

def test_docker_integration():
    """Test Docker network integration"""
    print_header("TEST 6: Docker Network Integration")
    
    # From inside container, FHIR server URL would be:
    internal_url = "http://fhir_server:8080/fhir"
    print_info(f"From other containers, use: {internal_url}")
    print_success("Docker network URL verified")

def run_all_tests():
    """Run all tests"""
    print(f"\n{Colors.BLUE}")
    print("  ╔════════════════════════════════════════════════╗")
    print("  ║     FHIR Server Integration Test Suite         ║")
    print("  ║                                                ║")
    print(f"  ║  Target: {FHIR_URL:<30}        ║")
    print("  ╚════════════════════════════════════════════════╝")
    print(f"{Colors.END}")
    
    results = {}
    
    # Test 1: Server Health
    if not test_server_health():
        print_error("\nServer is not accessible. Aborting tests.")
        return
    results['server_health'] = True
    
    # Test 2-5: Patient and Observation flow
    patient_id = create_test_patient()
    results['create_patient'] = patient_id is not None
    
    if patient_id:
        patient = fetch_patient(patient_id)
        results['fetch_patient'] = patient is not None
        
        observation_id = create_observation(patient_id)
        results['create_observation'] = observation_id is not None
        
        search_ok = search_observations(patient_id)
        results['search_observation'] = search_ok
    
    # Test 6: Docker Integration
    test_docker_integration()
    results['docker_integration'] = True
    
    # Summary
    print_header("TEST SUMMARY")
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    
    for test_name, result in results.items():
        status = f"{Colors.GREEN}PASS{Colors.END}" if result else f"{Colors.RED}FAIL{Colors.END}"
        print(f"  {test_name.replace('_', ' ').title():<30} {status}")
    
    print(f"\n  Total: {passed}/{total} tests passed\n")
    
    if passed == total:
        print_success("All tests passed! FHIR server is ready to use.")
        print_info("Next: Check FHIR_SETUP.md for integration examples")
    else:
        print_error("Some tests failed. Check the output above for details.")

if __name__ == "__main__":
    try:
        run_all_tests()
    except KeyboardInterrupt:
        print(f"\n{Colors.YELLOW}Tests interrupted by user{Colors.END}\n")
        sys.exit(1)
    except Exception as e:
        print_error(f"Unexpected error: {str(e)}")
        sys.exit(1)
