import { useState } from "react";
import { Search, Loader2, Copy, Check, AlertTriangle, CheckCircle2, XCircle } from "lucide-react";
import { apiGet } from "../api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { cn } from "@/lib/utils";

export default function Auditor() {
  const [runId, setRunId]     = useState("");
  const [summary, setSummary] = useState<any>(null);
  const [prov, setProv]       = useState<any>(null);
  const [err, setErr]         = useState("");
  const [busy, setBusy]       = useState(false);
  const [copied, setCopied]   = useState(false);

  const load = async () => {
    setErr(""); setBusy(true); setSummary(null); setProv(null);
    try {
      const id = runId.trim();
      const [s, p] = await Promise.all([
        apiGet(`/runs/${id}`),
        apiGet(`/runs/${id}/provenance`),
      ]);
      setSummary(s); setProv(p);
    } catch (e: any) {
      setErr(e.message ?? String(e));
    } finally {
      setBusy(false);
    }
  };

  const copyRunId = () => {
    navigator.clipboard.writeText(summary?.run_id ?? runId.trim()).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const cumple = summary?.verdict === "CUMPLE";

  return (
    <div className="space-y-6">
      {/* Search */}
      <Card>
        <CardHeader><CardTitle className="text-lg">Auditoría y trazabilidad</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          <div className="flex gap-2">
            <Input
              placeholder="run_id"
              value={runId}
              onChange={(e) => setRunId(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && load()}
              className="font-mono text-sm"
            />
            <Button onClick={load} disabled={busy || !runId.trim()}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
              Buscar
            </Button>
          </div>
          {err && (
            <Alert variant="destructive">
              <AlertTriangle className="h-4 w-4" />
              <AlertTitle>Error</AlertTitle>
              <AlertDescription>{err}</AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>

      {/* Verdict summary */}
      {summary && (
        <Card className="overflow-hidden">
          <div className={cn(
            "px-6 py-4 flex items-center justify-between border-b",
            cumple ? "bg-success/10 border-success/20" : "bg-destructive/10 border-destructive/20"
          )}>
            <div className="flex items-center gap-3">
              {cumple
                ? <CheckCircle2 className="h-6 w-6 text-success" />
                : <XCircle className="h-6 w-6 text-destructive" />
              }
              <div>
                <p className={cn("font-bold text-xl", cumple ? "text-success" : "text-destructive")}>
                  {summary.verdict ?? "—"}
                </p>
                <p className="text-xs text-muted-foreground">
                  {summary.process_type} · versión {summary.rule_set_version}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-1.5">
              <span className="font-mono text-xs text-muted-foreground hidden sm:block">{summary.run_id}</span>
              <Button variant="ghost" size="icon" className="h-7 w-7" onClick={copyRunId}>
                {copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
              </Button>
            </div>
          </div>

          {summary.status === "FAILED" && (
            <div className="p-4">
              <Alert variant="destructive">
                <AlertTriangle className="h-4 w-4" />
                <AlertTitle>El run falló</AlertTitle>
                <AlertDescription>{summary.error ?? "Revisa el execution en Step Functions."}</AlertDescription>
              </Alert>
            </div>
          )}
        </Card>
      )}

      {/* Extracted fields */}
      {prov && (
        <>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Campos extraídos</CardTitle>
            </CardHeader>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Tipo de doc</TableHead>
                    <TableHead>Campo</TableHead>
                    <TableHead>Valor</TableHead>
                    <TableHead>Conf.</TableHead>
                    <TableHead>Región fuente</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {prov.extracted_fields.map((f: any, i: number) => (
                    <TableRow key={i}>
                      <TableCell>
                        <Badge variant="secondary" className="text-xs">{f.doc_type}</Badge>
                      </TableCell>
                      <TableCell className="text-sm">{f.field}</TableCell>
                      <TableCell className="text-sm font-medium">{String(f.value)}</TableCell>
                      <TableCell>
                        <span className={cn(
                          "text-xs font-mono",
                          Number(f.confidence) >= 0.85 ? "text-success" : "text-warning"
                        )}>
                          {Number(f.confidence).toFixed(2)}
                        </span>
                      </TableCell>
                      <TableCell className="font-mono text-xs text-muted-foreground">
                        {f.source_region ?? "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          {/* Rule results */}
          <Card>
            <CardHeader><CardTitle className="text-base">Resultados por regla</CardTitle></CardHeader>
            <CardContent className="space-y-2">
              {prov.rule_results.map((r: any) => (
                <div
                  key={r.rule_id}
                  className={cn(
                    "rounded-lg border-l-[3px] border border-border bg-muted/20 px-4 py-3",
                    r.unverified  ? "border-l-warning"     :
                    r.passed      ? "border-l-success"     :
                                    "border-l-destructive"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium">{r.rule_id}</span>
                    <div className="flex items-center gap-2">
                      {r.unverified && (
                        <Badge variant="outline" className="border-warning/50 text-warning text-[10px]">
                          NO VERIFICADO
                        </Badge>
                      )}
                      <Badge
                        variant="outline"
                        className={cn(
                          "text-[10px]",
                          r.passed ? "border-success/40 text-success" : "border-destructive/40 text-destructive"
                        )}
                      >
                        {r.passed ? "CUMPLE" : "NO CUMPLE"}
                      </Badge>
                    </div>
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">{r.reason}</p>
                  {r.model_version && (
                    <details className="mt-2">
                      <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">
                        Inferencia · {r.model_version}
                      </summary>
                      <pre className="mt-2 overflow-auto rounded-md bg-muted p-3 text-xs whitespace-pre-wrap">
                        {`PROMPT:\n${r.prompt}\n\nRESPONSE:\n${r.response}`}
                      </pre>
                    </details>
                  )}
                </div>
              ))}
            </CardContent>
          </Card>

          {/* WORM bundle */}
          <Card>
            <CardHeader><CardTitle className="text-base">Bundle inmutable (WORM)</CardTitle></CardHeader>
            <CardContent>
              <pre className="overflow-auto rounded-md bg-muted p-3 text-xs whitespace-pre-wrap">
                {prov.audit_object}
              </pre>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
