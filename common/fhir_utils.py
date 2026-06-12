import json
import re
from typing import Any, Dict, List, Optional


def strip_html(text: str) -> str:
    if not isinstance(text, str):
        return str(text)
    clean = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", clean).strip()


def normalize_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return strip_html(value)
    if isinstance(value, (int, float, bool)):
        return str(value)
    try:
        return strip_html(json.dumps(value, ensure_ascii=False))
    except Exception:
        return str(value)


def extract_reference_id(reference: Any) -> Optional[str]:
    if isinstance(reference, str) and "/" in reference:
        return reference.split("/")[-1]
    if isinstance(reference, dict):
        return extract_reference_id(reference.get("reference"))
    return None


def chunk_from_values(text: str, chunk_type: str, resource_type: Optional[str] = None) -> Dict[str, Any]:
    return {
        "chunk": normalize_text(text),
        "metadata": {
            "type": chunk_type,
            "resourceType": resource_type,
        },
    }


def extract_code_text(code: Any) -> str:
    if not isinstance(code, dict):
        return normalize_text(code)
    if text := code.get("text"):
        return normalize_text(text)
    if coding := code.get("coding"):
        coding_list = coding if isinstance(coding, list) else [coding]
        for item in coding_list:
            if display := item.get("display"):
                return normalize_text(display)
    return ""


def parse_patient_resource(resource: Dict[str, Any]) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []
    names = []
    for item in resource.get("name", []) if isinstance(resource.get("name"), list) else [resource.get("name")]:
        if not isinstance(item, dict):
            continue
        given = " ".join(item.get("given", [])) if isinstance(item.get("given"), list) else item.get("given", "")
        family = item.get("family", "")
        full_name = " ".join(filter(None, [given, family])).strip()
        if full_name:
            names.append(full_name)
    if names:
        chunks.append(chunk_from_values(f"Patient name: {', '.join(names)}", "patient_name", "Patient"))
    if gender := resource.get("gender"):
        chunks.append(chunk_from_values(f"Gender: {gender}", "patient_gender", "Patient"))
    if birth_date := resource.get("birthDate"):
        chunks.append(chunk_from_values(f"Birth date: {birth_date}", "patient_birthdate", "Patient"))
    addresses = []
    for item in resource.get("address", []) if isinstance(resource.get("address"), list) else [resource.get("address")]:
        if not isinstance(item, dict):
            continue
        lines = item.get("line", []) if isinstance(item.get("line"), list) else [item.get("line")]
        city = item.get("city")
        state = item.get("state")
        postal = item.get("postalCode")
        addresses.append(
            ", ".join(filter(None, [" ".join(lines) if lines else None, city, state, postal]))
        )
    if addresses:
        chunks.append(chunk_from_values(f"Address: {'; '.join(addresses)}", "patient_address", "Patient"))
    contacts = []
    for item in resource.get("telecom", []) if isinstance(resource.get("telecom"), list) else [resource.get("telecom")]:
        if not isinstance(item, dict):
            continue
        system = item.get("system")
        value = item.get("value")
        if system and value:
            contacts.append(f"{system}: {value}")
    if contacts:
        chunks.append(chunk_from_values(f"Contact: {', '.join(contacts)}", "patient_contact", "Patient"))
    if text := resource.get("text", {}).get("div"):
        chunks.append(chunk_from_values(text, "patient_text", "Patient"))
    return chunks


def parse_observation_resource(resource: Dict[str, Any]) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []
    code_name = extract_code_text(resource.get("code"))
    value = None
    if value_quantity := resource.get("valueQuantity"):
        value = f"{value_quantity.get('value')} {value_quantity.get('unit') or ''}".strip()
    elif value_string := resource.get("valueString"):
        value = normalize_text(value_string)
    elif value_codeable_concept := resource.get("valueCodeableConcept"):
        value = extract_code_text(value_codeable_concept)
    elif value := resource.get("value"):
        value = normalize_text(value)
    if code_name:
        if value:
            chunks.append(chunk_from_values(f"Observation: {code_name} = {value}", "observation", "Observation"))
        else:
            chunks.append(chunk_from_values(f"Observation: {code_name}", "observation", "Observation"))
    if text := resource.get("text", {}).get("div"):
        chunks.append(chunk_from_values(text, "observation_text", "Observation"))
    note_items = resource.get("note") or []
    for item in note_items if isinstance(note_items, list) else [note_items]:
        if isinstance(item, dict):
            chunks.append(chunk_from_values(item.get("text", ""), "observation_note", "Observation"))
        else:
            chunks.append(chunk_from_values(str(item), "observation_note", "Observation"))
    return chunks


def parse_medication_resource(resource: Dict[str, Any]) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []
    medication = resource.get("medicationCodeableConcept") or resource.get("medicationReference") or resource.get("medication")
    med_text = None
    if isinstance(medication, dict):
        med_text = extract_code_text(medication)
    elif isinstance(medication, str):
        med_text = medication
    if med_text:
        chunks.append(chunk_from_values(f"Medication: {med_text}", "medication", resource.get("resourceType")))
    dosage_items = resource.get("dosage") or resource.get("dosageInstruction") or []
    for item in dosage_items if isinstance(dosage_items, list) else [dosage_items]:
        if not isinstance(item, dict):
            continue
        text = item.get("text") or item.get("route", {}).get("text") or item.get("dose", {}).get("text")
        if text:
            chunks.append(chunk_from_values(f"Dosage: {normalize_text(text)}", "medication_dosage", resource.get("resourceType")))
        elif dose_quantity := item.get("doseQuantity"):
            dose_text = f"{dose_quantity.get('value')} {dose_quantity.get('unit') or ''}".strip()
            if dose_text:
                chunks.append(chunk_from_values(f"Dosage: {dose_text}", "medication_dosage", resource.get("resourceType")))
    if text := resource.get("text", {}).get("div"):
        chunks.append(chunk_from_values(text, "medication_text", resource.get("resourceType")))
    return chunks


def parse_condition_resource(resource: Dict[str, Any]) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []
    condition_name = extract_code_text(resource.get("code"))
    status = resource.get("clinicalStatus") or resource.get("verificationStatus")
    if condition_name:
        details = f"Condition: {condition_name}"
        if status:
            details += f" ({normalize_text(status)})"
        chunks.append(chunk_from_values(details, "condition", resource.get("resourceType")))
    if text := resource.get("text", {}).get("div"):
        chunks.append(chunk_from_values(text, "condition_text", resource.get("resourceType")))
    return chunks


def parse_generic_resource(resource: Dict[str, Any]) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []
    if text := resource.get("text", {}).get("div"):
        chunks.append(chunk_from_values(text, "resource_text", resource.get("resourceType")))
    note_items = resource.get("note") or []
    for item in note_items if isinstance(note_items, list) else [note_items]:
        if isinstance(item, dict):
            chunks.append(chunk_from_values(normalize_text(item.get("text")), "resource_note", resource.get("resourceType")))
        else:
            chunks.append(chunk_from_values(normalize_text(item), "resource_note", resource.get("resourceType")))
    flattened = flatten_json(resource)
    if flattened:
        chunks.append(chunk_from_values("\n".join(flattened), "resource_flattened", resource.get("resourceType")))
    return chunks


def flatten_json(data: Any, prefix: str = "") -> List[str]:
    lines: List[str] = []
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, (str, int, float, bool)):
                lines.append(f"{prefix}{key}: {normalize_text(value)}")
            elif isinstance(value, dict):
                lines.extend(flatten_json(value, f"{prefix}{key}."))
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    lines.extend(flatten_json(item, f"{prefix}{key}[{index}]."))
            else:
                lines.append(f"{prefix}{key}: {normalize_text(value)}")
    elif isinstance(data, list):
        for index, item in enumerate(data):
            lines.extend(flatten_json(item, f"{prefix}[{index}]."))
    return lines


def parse_fhir_resource(resource: Dict[str, Any]) -> List[Dict[str, Any]]:
    resource_type = resource.get("resourceType")
    if resource_type == "Patient":
        return parse_patient_resource(resource)
    if resource_type in {"Observation", "DiagnosticReport"}:
        return parse_observation_resource(resource)
    if resource_type in {"MedicationStatement", "MedicationRequest", "Medication"}:
        return parse_medication_resource(resource)
    if resource_type in {"Condition", "AllergyIntolerance"}:
        return parse_condition_resource(resource)
    return parse_generic_resource(resource)


def parse_fhir_document(payload: Dict[str, Any]) -> Dict[str, Any]:
    patient_id = payload.get("id") or payload.get("patient_id")
    chunks: List[Dict[str, Any]] = []
    if payload.get("resourceType") == "Bundle":
        for entry in payload.get("entry", []):
            resource = entry.get("resource", {})
            if not patient_id and resource.get("resourceType") == "Patient":
                patient_id = resource.get("id")
            if not patient_id:
                for lookup_key in ["subject", "patient", "patientReference"]:
                    reference_id = extract_reference_id(resource.get(lookup_key))
                    if reference_id:
                        patient_id = reference_id
                        break
            chunks.extend(parse_fhir_resource(resource))
    else:
        patient_id = payload.get("id") or payload.get("patient_id") or patient_id
        chunks.extend(parse_fhir_resource(payload))
    return {"patient_id": patient_id or "unknown", "chunks": chunks}


def parse_legacy_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    patient_id = payload.get("patient_id") or payload.get("id") or "unknown"
    chunks: List[Dict[str, Any]] = []
    if demographics := payload.get("demographics"):
        demographics_text = " ".join(f"{k}: {v}" for k, v in demographics.items())
        if demographics_text:
            chunks.append(chunk_from_values(f"Patient demographics: {demographics_text}", "demographics", "Legacy"))
    for note in payload.get("notes", []):
        chunks.append(chunk_from_values(str(note), "note", "Legacy"))
    for med in payload.get("medications", []):
        if isinstance(med, dict):
            med_description = "Medication: " + ", ".join(
                str(v) for k, v in med.items() if v and k in {"name", "dose", "frequency", "strength", "route"}
            )
        else:
            med_description = f"Medication: {normalize_text(med)}"
        chunks.append(chunk_from_values(med_description, "medication", "Legacy"))
    for lab in payload.get("lab_results", []):
        if isinstance(lab, dict):
            lab_description = "Lab result: " + ", ".join(
                str(v) for k, v in lab.items() if v and k in {"test", "value", "units", "result"}
            )
        else:
            lab_description = f"Lab result: {normalize_text(lab)}"
        chunks.append(chunk_from_values(lab_description, "lab_result", "Legacy"))
    if not chunks:
        fallback_text = json.dumps(payload, ensure_ascii=False, indent=2)
        chunks.append(chunk_from_values(fallback_text, "raw_payload", "Legacy"))
    return {"patient_id": patient_id, "chunks": chunks}


def parse_patient_data(payload: Dict[str, Any]) -> Dict[str, Any]:
    if payload.get("resourceType"):
        return parse_fhir_document(payload)
    if any(key in payload for key in ["notes", "medications", "lab_results", "demographics", "patient_id"]):
        return parse_legacy_payload(payload)
    return {"patient_id": payload.get("patient_id") or payload.get("id") or "unknown", "chunks": parse_generic_resource(payload)}
