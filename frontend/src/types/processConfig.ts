export type FieldType = "string" | "number" | "date";
export interface SchemaField {
  name: string;
  description?: string;
  type: FieldType;
  required: boolean;
}
export type SchemaFields = SchemaField[] | string[]; // dual-format during migration
export interface DocumentSchemas {
  [docType: string]: SchemaFields;
}
export interface DerivedFactSpec {
  name: string;
  primitive: string;
  args: Record<string, unknown>;
}
export type RuleOp = ">=" | "<=" | ">" | "<" | "==" | "!=";
export interface RuleExpr {
  fact: string;
  op: RuleOp;
  value: unknown;
}
export type RuleType = "deterministic" | "probabilistic" | "inferential";
export interface RuleSpec {
  id: string;
  name: string;
  type: RuleType;
  expr: RuleExpr;
  confidence_threshold: number;
  decision_critical: boolean;
}
export interface ProcessConfig {
  process_type: string;
  label?: string;
  version?: string;
  required_documents: string[];
  document_schemas: DocumentSchemas;
  derived_facts: DerivedFactSpec[];
  rules: RuleSpec[];
}
/** Normalize schema field entries to names for APIs that still expect strings. */
export function schemaFieldNames(fields: SchemaFields): string[] {
  return fields.map((f) => (typeof f === "string" ? f : f.name));
}
