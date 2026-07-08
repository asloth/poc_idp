"""Extraction worker — invoked per-document by the Step Functions Map state.
The banker drops files into one box without labelling them, so each page is first CLASSIFIED
into one of the process's document types (Bedrock), then OCR'd fields are extracted for that
type. Results go attempt-versioned to `extracted_fields`; the classified type is written back
to the `documents` row. The state machine's Retry block absorbs the ~20% Textract/Bedrock
throttling.

Map ItemSelector delivers: {run_id, process_type, rule_set_version, doc:{doc_id, s3_key}}.
"""
import os

from idp.awsstore import DynamoStore
from idp.extraction import BedrockExtractor

IE_MODEL_ID = os.environ["IE_MODEL_ID"]
RAW_BUCKET = os.environ["RAW_BUCKET"]

_store = DynamoStore()
_extractor = BedrockExtractor(IE_MODEL_ID, RAW_BUCKET)


def main(event, _context):
    run_id = event["run_id"]
    doc = event["doc"]  # {doc_id, s3_key}
    attempt = int(event.get("attempt", 1))

    config = _store.load_config(event["process_type"], event["rule_set_version"])
    schemas = config.get("document_schemas", {})

    doc_type, cls_conf, fields = _extractor.classify_and_extract(doc, schemas, attempt=attempt)
    _store.set_document_type(run_id, doc["doc_id"], doc_type, cls_conf)
    _store.put_extracted_fields(run_id, fields)

    return {"run_id": run_id, "doc_id": doc["doc_id"],
            "doc_type": doc_type, "fields_extracted": len(fields)}
