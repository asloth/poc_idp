"""Extraction (OCR + IE). The pipeline depends only on the `extract` interface.

  - StubExtractor: case input already carries extracted fields + confidence (simulates the
    OCR+IE output) so the whole pipeline runs offline.
  - BedrockExtractor: Textract OCR -> Bedrock IE (pinned model) -> normalized fields. This is
    the production path; it imports boto3 lazily so the local path needs no AWS.
"""
from __future__ import annotations

import json
import re

from .models import ExtractedField


def _schema_field_names(fields):
    """Normalize dual-format schema fields (string[] | object[]) to field name strings."""
    names = []
    for f in fields or []:
        if isinstance(f, str):
            names.append(f)
        elif isinstance(f, dict) and f.get("name"):
            names.append(str(f["name"]))
        else:
            # tolerate objects with .name if any
            name = getattr(f, "name", None)
            if name:
                names.append(str(name))
    return names


class StubExtractor:
    def extract(self, documents: list[dict]) -> list[ExtractedField]:
        out: list[ExtractedField] = []
        for d in documents:
            for fname, fv in d.get("fields", {}).items():
                out.append(
                    ExtractedField(
                        doc_id=d["doc_id"],
                        doc_type=d["doc_type"],
                        field=fname,
                        value=fv["value"],
                        confidence=float(fv.get("confidence", 1.0)),
                        source_region=fv.get("region"),
                        attempt=int(d.get("attempt", 1)),
                    )
                )
        return out


def _strip_fences(text: str) -> str:
    """Pull the JSON object out of an LLM reply that may be wrapped in ```json fences."""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    return m.group(0) if m else text


def _parse_textract(blocks: list[dict]) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]]]:
    """Return (full_text, key_value_pairs, line_regions) from Textract blocks.

    line_regions maps line text -> a provenance string `pN:bbox(l,t,w,h)` so an extracted
    value can be traced back to where it sits on the page.
    """
    by_id = {b["Id"]: b for b in blocks}
    lines: list[str] = []
    line_regions: list[tuple[str, str]] = []
    for b in blocks:
        if b["BlockType"] == "LINE":
            txt = b.get("Text", "")
            lines.append(txt)
            bb = b.get("Geometry", {}).get("BoundingBox", {})
            page = b.get("Page", 1)
            region = "p%s:bbox(%.3f,%.3f,%.3f,%.3f)" % (
                page, bb.get("Left", 0), bb.get("Top", 0), bb.get("Width", 0), bb.get("Height", 0))
            line_regions.append((txt, region))

    def _words(block: dict) -> str:
        out = []
        for rel in block.get("Relationships", []):
            if rel["Type"] == "CHILD":
                for cid in rel["Ids"]:
                    c = by_id.get(cid, {})
                    if c.get("BlockType") == "WORD":
                        out.append(c.get("Text", ""))
        return " ".join(out)

    kvs: list[tuple[str, str]] = []
    for b in blocks:
        if b["BlockType"] == "KEY_VALUE_SET" and "KEY" in b.get("EntityTypes", []):
            key_txt = _words(b)
            val_txt = ""
            for rel in b.get("Relationships", []):
                if rel["Type"] == "VALUE":
                    for vid in rel["Ids"]:
                        val_txt = _words(by_id.get(vid, {}))
            if key_txt:
                kvs.append((key_txt, val_txt))

    return "\n".join(lines), kvs, line_regions


class BedrockExtractor:
    """Production extractor: Textract OCR + Bedrock IE (pinned Haiku-class model).

    Per-document: AnalyzeDocument (FORMS+TABLES) -> a compact text+KV view of the page ->
    one Bedrock IE call that returns the requested fields as strict JSON {field:{value,
    confidence}} -> ExtractedField rows with best-effort source_region provenance.
    """

    def __init__(self, ie_model_id: str, raw_bucket: str, region: str | None = None):
        import boto3

        self.ie_model_id = ie_model_id
        self.raw_bucket = raw_bucket
        self.textract = boto3.client("textract", region_name=region)
        self.bedrock = boto3.client("bedrock-runtime", region_name=region)

    def analyze(self, s3_key: str):
        """Run Textract once; return (full_text, key_value_pairs, line_regions)."""
        resp = self.textract.analyze_document(
            Document={"S3Object": {"Bucket": self.raw_bucket, "Name": s3_key}},
            FeatureTypes=["FORMS", "TABLES"],
        )
        return _parse_textract(resp.get("Blocks", []))

    def classify(self, full_text: str, candidates: list[str]) -> tuple[str, float]:
        """Decide which of the process's document types this page is, from its OCR text.
        Returns (doc_type, confidence); doc_type='desconocido' if none fit."""
        if not candidates:
            return "desconocido", 0.0
        prompt = (
            "Clasifica el siguiente documento bancario en UNO de estos tipos: "
            f"{', '.join(candidates)}, o 'desconocido' si no corresponde a ninguno.\n"
            'Responde SOLO JSON: {"doc_type": <tipo>, "confidence": <0..1>}.\n\n'
            f"== TEXTO ==\n{full_text[:4000]}"
        )
        parsed = self._invoke_json(prompt)
        dt = parsed.get("doc_type", "desconocido")
        if dt not in candidates:
            dt = "desconocido"
        return dt, float(parsed.get("confidence", 0.5))

    def classify_and_extract(self, doc: dict, document_schemas: dict, attempt: int = 1
                             ) -> tuple[str, float, list[ExtractedField]]:
        """Single dropzone flow: OCR once, then ONE combined Bedrock call that both
        classifies the document type and extracts that type's fields simultaneously.
        Replaces the previous 2-serial-call approach (classify then extract) to cut
        per-document Bedrock latency roughly in half.
        `doc` = {doc_id, s3_key}."""
        full_text, kvs, line_regions = self.analyze(doc["s3_key"])
        parsed = self._invoke_classify_and_extract(full_text, kvs, document_schemas)

        doc_type = parsed.get("doc_type", "desconocido")
        candidates = list(document_schemas.keys())
        if doc_type not in candidates:
            doc_type = "desconocido"
        cls_conf = float(parsed.get("doc_confidence", 0.5))

        out: list[ExtractedField] = []
        fields_wanted = _schema_field_names(document_schemas.get(doc_type, []))
        raw_fields = parsed.get("fields", {})
        for fname in fields_wanted:
            fv = raw_fields.get(fname)
            if fv is None:
                continue
            value = fv.get("value") if isinstance(fv, dict) else fv
            confidence = float(fv.get("confidence", 0.5)) if isinstance(fv, dict) else 0.5
            out.append(ExtractedField(
                doc_id=doc["doc_id"], doc_type=doc_type, field=fname,
                value=value, confidence=confidence,
                source_region=self._locate(value, line_regions), attempt=attempt,
            ))
        return doc_type, cls_conf, out

    def _invoke_classify_and_extract(self, full_text: str, kvs: list[tuple[str, str]],
                                     document_schemas: dict) -> dict:
        """Single Bedrock call: classify doc type AND extract its fields in one shot.
        Returns {"doc_type": ..., "doc_confidence": ..., "fields": {campo: {value, confidence}}}
        """
        kv_view = "\n".join(f"- {k}: {v}" for k, v in kvs)
        schema_lines = "\n".join(
            f"  - {dt}: {', '.join(_schema_field_names(fields))}"
            for dt, fields in document_schemas.items()
        )
        candidates = ", ".join(document_schemas.keys())
        prompt = (
            "Eres un extractor de información para documentos bancarios. Haz DOS cosas a la vez:\n"
            f"1. Clasifica el documento en UNO de estos tipos: {candidates}, o 'desconocido'.\n"
            "2. Extrae los campos correspondientes al tipo identificado según este esquema:\n"
            f"{schema_lines}\n"
            "Si el tipo es 'desconocido', fields puede ser {{}}.\n\n"
            "Responde SOLO JSON (sin texto adicional):\n"
            '{{"doc_type": <tipo>, "doc_confidence": <0..1>, '
            '"fields": {{"<campo>": {{"value": <valor>, "confidence": <0..1>}}}}}}\n\n'
            "Usa el tipo natural del valor (número para montos/edades, string para fechas ISO "
            "YYYY-MM-DD y nombres). confidence refleja qué tan seguro estás de la lectura. "
            "Si un campo no aparece en el texto, omítelo del objeto fields.\n\n"
            f"== PARES CLAVE-VALOR ==\n{kv_view}\n\n== TEXTO ==\n{full_text[:6000]}"
        )
        return self._invoke_json(prompt)

    def _invoke_json(self, prompt: str) -> dict:
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 512,
            "messages": [{"role": "user", "content": prompt}],
        }
        resp = self.bedrock.invoke_model(modelId=self.ie_model_id, body=json.dumps(body))
        raw = resp["body"].read().decode()
        text = json.loads(raw)["content"][0]["text"]
        try:
            return json.loads(_strip_fences(text))
        except json.JSONDecodeError:
            return {}

    def _invoke_ie(self, doc_type: str, fields_wanted, full_text: str,
                   kvs: list[tuple[str, str]]) -> dict:
        names = _schema_field_names(fields_wanted)
        kv_view = "\n".join(f"- {k}: {v}" for k, v in kvs)
        prompt = (
            "Eres un extractor de información para documentos bancarios. "
            f"Tipo de documento: {doc_type}. "
            "A partir del texto OCR siguiente, extrae EXACTAMENTE estos campos: "
            f"{', '.join(names)}.\n"
            "Responde SOLO un objeto JSON con esta forma, sin texto adicional:\n"
            '{"campo": {"value": <valor>, "confidence": <0..1>}, ...}\n'
            "Usa el tipo natural del valor (número para montos/edades, string para fechas ISO "
            "YYYY-MM-DD y nombres). confidence refleja qué tan seguro estás de la lectura. "
            "Si un campo no aparece, omítelo.\n\n"
            f"== PARES CLAVE-VALOR ==\n{kv_view}\n\n== TEXTO ==\n{full_text[:6000]}"
        )
        return self._invoke_json(prompt)

    @staticmethod
    def _locate(value, line_regions: list[tuple[str, str]]) -> str | None:
        if value is None:
            return None
        needle = str(value).strip().lower()
        if not needle:
            return None
        for txt, region in line_regions:
            if needle in txt.lower():
                return region
        return None
