import { useEffect, useRef, useState } from "react";
import {
  Loader2, CheckCircle2, XCircle, AlertTriangle, Circle,
  FileText, ChevronRight, Clock, ExternalLink,
} from "lucide-react";
import { apiGet, apiPost, uploadToS3 } from "../api";
import { Dropzone } from "@/components/Dropzone";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { cn } from "@/lib/utils";

interface Process { process_type: string; label: string; required_documents: string[]; }
type Stage = "idle" | "uploading" | "submitted" | "processing" | "done" | "failed";
type StepStatus = "pending" | "running" | "done" | "error";

interface WorkflowStep {
  id: string;
  title: string;
  description: string;
  status: StepStatus;
}

const makeSteps = (): WorkflowStep[] => [
  { id: "upload",   title: "Subida de documentos",        description: "Enviando PDFs a S3…",                          status: "pending" },
  { id: "submit",   title: "Inicio del pipeline",          description: "Iniciando procesamiento en la nube…",           status: "pending" },
  { id: "extract",  title: "Extracción y clasificación",   description: "OCR Textract + clasificación IA por documento", status: "pending" },
  { id: "derive",   title: "Derivación de hechos",         description: "Calculando edad, ingresos, estabilidad…",       status: "pending" },
  { id: "validate", title: "Evaluación de reglas",         description: "Aplicando reglas vigentes del proceso…",        status: "pending" },
];

function setStep(steps: WorkflowStep[], id: string, status: StepStatus): WorkflowStep[] {
  return steps.map((s) => (s.id === id ? { ...s, status } : s));
}

const SFN_URL = "https://us-east-1.console.aws.amazon.com/states/home?region=us-east-1#/statemachines";

function fmt(sec: number) {
  if (sec < 60) return `${sec}s`;
  return `${Math.floor(sec / 60)}m ${sec % 60}s`;
}

function StepIcon({ status }: { status: StepStatus }) {
  if (status === "running") return <Loader2 className="h-5 w-5 animate-spin text-primary" />;
  if (status === "done")    return <CheckCircle2 className="h-5 w-5 text-success" />;
  if (status === "error")   return <XCircle className="h-5 w-5 text-destructive" />;
  return <Circle className="h-5 w-5 text-muted-foreground/40" />;
}

const EXTRACT_PHASES: { upTo: number; label: string }[] = [
  { upTo: 7,   label: "Leyendo documentos con OCR (Textract)…" },
  { upTo: 16,  label: "Clasificando tipo de cada documento con IA…" },
  { upTo: 28,  label: "Extrayendo campos relevantes por documento…" },
  { upTo: 999, label: "Finalizando extracción…" },
];

function extractPhase(sec: number): string {
  return (EXTRACT_PHASES.find((p) => sec < p.upTo) ?? EXTRACT_PHASES.at(-1)!).label;
}

function WorkflowStepper({ steps, elapsedSec }: { steps: WorkflowStep[]; elapsedSec: number }) {
  const runningStep = steps.find((s) => s.status === "running");

  return (
    <div className="space-y-0">
      {steps.map((step, i) => {
        const isRunning = step.status === "running";
        return (
          <div key={step.id} className="flex gap-4">
            {/* icon + connector */}
            <div className="flex flex-col items-center">
              <div className="flex h-9 w-9 items-center justify-center rounded-full border bg-background">
                <StepIcon status={step.status} />
              </div>
              {i < steps.length - 1 && (
                <div className={cn(
                  "w-px flex-1 my-1 min-h-[1.5rem]",
                  step.status === "done" ? "bg-success/40" : "bg-border"
                )} />
              )}
            </div>
            {/* text */}
            <div className={cn("pb-6 pt-1.5", i === steps.length - 1 && "pb-0")}>
              <div className="flex items-center gap-2">
                <p className={cn(
                  "text-sm font-medium leading-tight",
                  step.status === "pending" && "text-muted-foreground",
                  step.status === "running" && "text-foreground",
                  step.status === "done"    && "text-foreground",
                  step.status === "error"   && "text-destructive",
                )}>
                  {step.title}
                </p>
                {isRunning && elapsedSec > 0 && (
                  <span className={cn(
                    "flex items-center gap-0.5 text-xs font-mono tabular-nums",
                    elapsedSec >= 90 ? "text-destructive" : elapsedSec >= 45 ? "text-warning" : "text-muted-foreground"
                  )}>
                    <Clock className="h-3 w-3" /> {fmt(elapsedSec)}
                  </span>
                )}
              </div>
              {(isRunning || step.status === "error") && (
                <p className="mt-0.5 text-xs text-muted-foreground">
                  {isRunning && step.id === "extract" && elapsedSec > 0
                    ? extractPhase(elapsedSec)
                    : step.description}
                </p>
              )}
              {step.status === "done" && (
                <p className="mt-0.5 text-xs text-success/80">Completado</p>
              )}
            </div>
          </div>
        );
      })}

      {/* Delay warnings — only while something is running */}
      {runningStep && elapsedSec >= 45 && elapsedSec < 90 && (
        <div className="mt-4 flex items-start gap-2 rounded-md border border-warning/40 bg-warning/5 px-3 py-2.5 text-xs text-warning">
          <Clock className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            Tardando {fmt(elapsedSec)} — normal con Bedrock + Textract. Los modelos de IA pueden tardar hasta 2 min.
          </span>
        </div>
      )}
      {runningStep && elapsedSec >= 90 && (
        <div className="mt-4 rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2.5 text-xs text-destructive space-y-1.5">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span className="font-medium">
              Lleva {fmt(elapsedSec)} — puede estar colgado.
            </span>
          </div>
          <p className="pl-5">
            Revisa el estado en{" "}
            <a
              href={SFN_URL}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-0.5 underline underline-offset-2 font-medium"
            >
              Step Functions <ExternalLink className="h-3 w-3" />
            </a>
            {" "}para ver si el pipeline falló. Causa más común: acceso al modelo Bedrock Haiku 4.5.
          </p>
        </div>
      )}
    </div>
  );
}

export default function Banker() {
  const [processes, setProcesses]   = useState<Process[]>([]);
  const [processType, setProcessType] = useState<string>("");
  const [files, setFiles]           = useState<File[]>([]);
  const [stage, setStage]           = useState<Stage>("idle");
  const [steps, setSteps]           = useState<WorkflowStep[]>(makeSteps());
  const [runId, setRunId]           = useState<string>("");
  const [verdict, setVerdict]       = useState<any>(null);
  const [err, setErr]               = useState<string>("");
  const [elapsedSec, setElapsedSec] = useState(0);
  const timerRef                    = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    apiGet("/processes")
      .then((r) => setProcesses(r.processes))
      .catch((e) => setErr(e.message));
  }, []);

  const selected = processes.find((p) => p.process_type === processType);
  const busy = stage !== "idle" && stage !== "done" && stage !== "failed";

  // Start/stop the elapsed-time ticker when the extraction step is running.
  useEffect(() => {
    if (stage === "processing") {
      setElapsedSec(0);
      timerRef.current = setInterval(() => setElapsedSec((s) => s + 1), 1000);
    } else {
      if (timerRef.current) { clearInterval(timerRef.current); timerRef.current = null; }
    }
    return () => { if (timerRef.current) clearInterval(timerRef.current); };
  }, [stage]);

  const reset = () => {
    setFiles([]); setVerdict(null); setStage("idle");
    setSteps(makeSteps()); setRunId(""); setErr(""); setElapsedSec(0);
  };

  const run = async () => {
    setErr(""); setVerdict(null);
    const fresh = makeSteps();
    setSteps(fresh.map((s) => s.id === "upload" ? { ...s, status: "running" } : s));
    setStage("uploading");

    try {
      // Step 1: create run + upload to S3
      const created = await apiPost("/runs", { process_type: processType, files: files.map((f) => f.name) });
      const id = created.run_id;
      setRunId(id);

      await Promise.all(created.upload_urls.map((u: any, i: number) => uploadToS3(u.url, files[i])));
      setSteps((s) => setStep(setStep(s, "upload", "done"), "submit", "running"));
      setStage("submitted");

      // Step 2: submit to pipeline
      await apiPost(`/runs/${id}/submit`);
      setSteps((s) => setStep(setStep(s, "submit", "done"), "extract", "running"));
      setStage("processing");

      // Steps 3–5: poll until terminal
      await poll(id);
    } catch (e: any) {
      const failingStep = stage === "uploading" ? "upload" : stage === "submitted" ? "submit" : "extract";
      setSteps((s) => setStep(s, failingStep, "error"));
      setErr(e.message ?? String(e));
      setStage("failed");
    }
  };

  const poll = async (id: string) => {
    const r = await apiGet(`/runs/${id}`);

    if (r.status === "DONE") {
      // cascade steps 3→4→5 completing
      setSteps((s) => setStep(s, "extract", "done"));
      await delay(250);
      setSteps((s) => setStep(s, "derive", "done"));
      await delay(250);
      setSteps((s) => setStep(s, "validate", "done"));
      await delay(300);
      setVerdict(r);
      setStage("done");
      return;
    }

    if (r.status === "FAILED" || r.status === "ERROR" || r.status === "TIMED_OUT") {
      setSteps((s) => setStep(s, "extract", "error"));
      setErr(r.error ?? `El pipeline falló con estado: ${r.status}. Consulta CloudWatch (run_id: ${id})`);
      setStage("failed");
      return;
    }

    // still running
    setTimeout(() => poll(id), 3000);
  };

  return (
    <div className="space-y-6">
      {/* Setup card — always visible */}
      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Nuevo proceso de elegibilidad</CardTitle>
          <CardDescription>
            Elige el producto, sube los documentos del cliente y el sistema clasifica y valida automáticamente.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          {stage === "idle" && (
            <>
              <div className="space-y-1.5">
                <Label>Producto / proceso</Label>
                <Select value={processType} onValueChange={(v) => { setProcessType(v); reset(); }}>
                  <SelectTrigger className="max-w-sm">
                    <SelectValue placeholder={processes.length ? "Selecciona un proceso…" : "Cargando procesos…"} />
                  </SelectTrigger>
                  <SelectContent>
                    {processes.map((p) => (
                      <SelectItem key={p.process_type} value={p.process_type}>{p.label}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {selected && (
                <div className="rounded-lg border bg-muted/40 p-4 space-y-2">
                  <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
                    Documentos requeridos
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {selected.required_documents.map((d) => (
                      <Badge key={d} variant="secondary" className="gap-1">
                        <FileText className="h-3 w-3" /> {d}
                      </Badge>
                    ))}
                  </div>
                </div>
              )}

              {processType && <Dropzone files={files} onChange={setFiles} disabled={false} />}

              {err && (
                <Alert variant="destructive">
                  <AlertTriangle className="h-4 w-4" />
                  <AlertTitle>Error</AlertTitle>
                  <AlertDescription>{err}</AlertDescription>
                </Alert>
              )}

              <div className="flex items-center gap-3 pt-1">
                <Button onClick={run} disabled={!processType || files.length === 0}>
                  Procesar <ChevronRight className="ml-1 h-4 w-4" />
                </Button>
              </div>
            </>
          )}

          {/* Processing phase — show stepper */}
          {(stage === "uploading" || stage === "submitted" || stage === "processing") && (
            <div className="py-2">
              <WorkflowStepper steps={steps} elapsedSec={elapsedSec} />
            </div>
          )}

          {/* Failed phase */}
          {stage === "failed" && (
            <div className="space-y-4">
              <WorkflowStepper steps={steps} elapsedSec={0} />
              <Alert variant="destructive">
                <AlertTriangle className="h-4 w-4" />
                <AlertTitle>El procesamiento falló</AlertTitle>
                <AlertDescription>
                  {err}
                  {runId && <div className="mt-1 font-mono text-xs opacity-70">run_id: {runId}</div>}
                </AlertDescription>
              </Alert>
              <Button variant="outline" onClick={reset}>Intentar de nuevo</Button>
            </div>
          )}

          {/* Done phase — show completed stepper */}
          {stage === "done" && (
            <div className="space-y-4">
              <WorkflowStepper steps={steps} elapsedSec={0} />
              <Button variant="outline" size="sm" onClick={reset}>Nueva evaluación</Button>
            </div>
          )}
        </CardContent>
      </Card>

      {verdict && <VerdictCard v={verdict} />}
    </div>
  );
}

function VerdictCard({ v }: { v: any }) {
  const cumple = v.verdict === "CUMPLE";
  const rules = [...(v.rules ?? [])].sort((a: any, b: any) => Number(b.unverified) - Number(a.unverified));

  return (
    <Card className="overflow-hidden">
      {/* Hero banner */}
      <div className={cn(
        "px-6 py-5 flex items-center justify-between",
        cumple ? "bg-success/10 border-b border-success/20" : "bg-destructive/10 border-b border-destructive/20"
      )}>
        <div className="flex items-center gap-3">
          {cumple
            ? <CheckCircle2 className="h-8 w-8 text-success" />
            : <XCircle className="h-8 w-8 text-destructive" />
          }
          <div>
            <p className={cn("text-2xl font-bold tracking-tight", cumple ? "text-success" : "text-destructive")}>
              {v.verdict ?? "—"}
            </p>
            <p className="text-xs text-muted-foreground mt-0.5">
              {v.process_type} · versión {v.rule_set_version}
            </p>
          </div>
        </div>
        <p className="font-mono text-xs text-muted-foreground hidden sm:block">{v.run_id}</p>
      </div>

      <CardContent className="space-y-5 pt-5">
        {/* Missing docs */}
        {v.missing_documents?.length > 0 && (
          <Alert variant="destructive">
            <AlertTriangle className="h-4 w-4" />
            <AlertTitle>Documentos faltantes</AlertTitle>
            <AlertDescription>
              Los siguientes tipos de documento son requeridos pero no fueron encontrados:{" "}
              <strong>{v.missing_documents.join(", ")}</strong>
            </AlertDescription>
          </Alert>
        )}

        {/* Classified documents */}
        {v.documents?.length > 0 && (
          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
              Documentos clasificados
            </p>
            <div className="grid gap-2">
              {v.documents.map((d: any) => (
                <div key={d.doc_id} className="flex items-center gap-2 text-sm">
                  <FileText className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                  <span className="truncate text-muted-foreground">{d.doc_id}</span>
                  <ChevronRight className="h-3 w-3 text-muted-foreground/50 shrink-0" />
                  <Badge
                    variant={d.doc_type === "desconocido" ? "outline" : "secondary"}
                    className={cn(d.doc_type === "desconocido" && "border-warning/50 text-warning")}
                  >
                    {d.doc_type}
                  </Badge>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Rules */}
        <div className="space-y-2">
          <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
            Resultado por regla
          </p>
          <div className="space-y-2">
            {rules.map((r: any) => (
              <div
                key={r.rule_id}
                className={cn(
                  "rounded-lg border-l-[3px] border border-border bg-muted/20 px-4 py-3",
                  r.unverified  ? "border-l-warning"     :
                  r.passed      ? "border-l-success"     :
                                  "border-l-destructive"
                )}
              >
                <div className="flex items-start justify-between gap-3">
                  <p className="text-sm leading-snug">{r.reason}</p>
                  <div className="flex shrink-0 flex-col items-end gap-1">
                    <Badge
                      variant="outline"
                      className={cn(
                        "text-[10px]",
                        r.passed ? "border-success/40 text-success" : "border-destructive/40 text-destructive"
                      )}
                    >
                      {r.passed ? "CUMPLE" : "NO CUMPLE"}
                    </Badge>
                    <span className="text-[10px] text-muted-foreground">conf. {Number(r.confidence).toFixed(2)}</span>
                  </div>
                </div>
                {r.unverified && (
                  <div className="mt-2 flex items-start gap-1.5 text-xs text-warning">
                    <AlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" />
                    <span>Campo decisivo con baja confianza — requiere verificación del banquero (fail-closed).</span>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>

        {v.warnings?.length > 0 && (
          <div className="space-y-1 text-sm text-muted-foreground">
            <p className="text-xs font-medium uppercase tracking-wide">Advertencias</p>
            {v.warnings.map((w: string, i: number) => <p key={i}>• {w}</p>)}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function delay(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
