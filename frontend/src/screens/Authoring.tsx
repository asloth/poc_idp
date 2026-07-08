import { useEffect, useState } from "react";
import { Loader2, RefreshCw, ChevronDown } from "lucide-react";
import { apiGet, apiPost } from "../api";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import { AlertTriangle, CheckCircle2 } from "lucide-react";

interface Process { process_type: string; label: string; }

export default function Authoring() {
  const [processes, setProcesses]   = useState<Process[]>([]);
  const [selected, setSelected]     = useState<string>("");
  const [text, setText]             = useState<string>("");
  const [draft, setDraft]           = useState<{ process_type: string; version: string } | null>(null);
  const [loadingConfig, setLoadingConfig] = useState(false);
  const [busy, setBusy]             = useState(false);
  const [msg, setMsg]               = useState("");
  const [err, setErr]               = useState("");

  useEffect(() => {
    apiGet("/processes")
      .then((r) => setProcesses(r.processes))
      .catch((e) => setErr(e.message));
  }, []);

  const loadConfig = async (processType: string) => {
    if (!processType) return;
    setLoadingConfig(true); setErr(""); setMsg(""); setDraft(null);
    try {
      const r = await apiGet(`/processes/${processType}/config`);
      setText(JSON.stringify(r.config, null, 2));
    } catch (e: any) {
      // If no dedicated endpoint, fall back to the process list info
      const p = processes.find((p) => p.process_type === processType);
      if (p) {
        setText(JSON.stringify({ process_type: processType, label: p.label, _note: "Config no disponible via API — edita desde aquí" }, null, 2));
      }
      setErr(e.message);
    } finally {
      setLoadingConfig(false);
    }
  };

  const onSelectProcess = (value: string) => {
    setSelected(value);
    setDraft(null); setMsg(""); setErr("");
    loadConfig(value);
  };

  const saveDraft = async () => {
    setErr(""); setMsg(""); setBusy(true);
    try {
      const config = JSON.parse(text);
      const res = await apiPost("/rules", config);
      setDraft({ process_type: res.process_type, version: res.version });
      setMsg(`Borrador guardado: ${res.process_type} versión ${res.version}`);
    } catch (e: any) {
      setErr(e.message ?? "Error al guardar");
    } finally { setBusy(false); }
  };

  const publish = async () => {
    if (!draft) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const res = await apiPost(`/rules/${draft.process_type}/publish`, draft);
      setMsg(`Publicado: ${res.process_type} ahora usa ${res.active_version}. Aplica al próximo run.`);
      setDraft(null);
    } catch (e: any) {
      setErr(e.message ?? "Error al publicar");
    } finally { setBusy(false); }
  };

  const selectedProcess = processes.find((p) => p.process_type === selected);

  return (
    <div className="space-y-5">
      {/* Selector */}
      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Autoría de reglas</CardTitle>
          <CardDescription>
            Selecciona un proceso activo para ver y editar sus reglas. Guardar crea una versión borrador; publicar la activa para los próximos runs.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5">
            <Label>Proceso</Label>
            <div className="flex gap-2">
              <Select value={selected} onValueChange={onSelectProcess} disabled={busy}>
                <SelectTrigger className="max-w-xs">
                  <SelectValue placeholder={processes.length ? "Elige un proceso…" : "Cargando procesos…"} />
                </SelectTrigger>
                <SelectContent>
                  {processes.map((p) => (
                    <SelectItem key={p.process_type} value={p.process_type}>
                      {p.label}
                      <span className="ml-2 text-xs text-muted-foreground">({p.process_type})</span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {selected && (
                <Button variant="ghost" size="icon" onClick={() => loadConfig(selected)} disabled={loadingConfig || busy}>
                  <RefreshCw className={`h-4 w-4 ${loadingConfig ? "animate-spin" : ""}`} />
                </Button>
              )}
            </div>
          </div>

          {selectedProcess && (
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Badge variant="secondary">{selectedProcess.process_type}</Badge>
              <span>{selectedProcess.label} — configuración activa cargada abajo</span>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Editor */}
      {selected && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base flex items-center gap-2">
              Configuración
              {loadingConfig && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
              {draft && (
                <Badge variant="outline" className="ml-auto border-warning/50 text-warning text-xs">
                  Borrador {draft.version} sin publicar
                </Badge>
              )}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <Textarea
              value={text}
              onChange={(e) => { setText(e.target.value); setDraft(null); setMsg(""); }}
              spellCheck={false}
              className="min-h-[480px] font-mono text-xs"
              disabled={loadingConfig || busy}
            />

            {err && (
              <Alert variant="destructive">
                <AlertTriangle className="h-4 w-4" />
                <AlertTitle>Error</AlertTitle>
                <AlertDescription>{err}</AlertDescription>
              </Alert>
            )}
            {msg && (
              <Alert>
                <CheckCircle2 className="h-4 w-4" />
                <AlertDescription>{msg}</AlertDescription>
              </Alert>
            )}

            <div className="flex items-center gap-3">
              <Button onClick={saveDraft} disabled={busy || loadingConfig || !text}>
                {busy && <Loader2 className="h-4 w-4 animate-spin" />}
                Guardar borrador
              </Button>
              <Button
                variant="outline"
                onClick={publish}
                disabled={busy || !draft}
                className={draft ? "border-primary text-primary hover:bg-primary/5" : ""}
              >
                {draft ? `Publicar ${draft.version}` : "Publicar"}
              </Button>
              {draft && (
                <p className="text-xs text-muted-foreground">
                  Guarda primero, luego publica para activar el cambio.
                </p>
              )}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Rule summary panel */}
      {text && selected && !loadingConfig && (() => {
        try {
          const cfg = JSON.parse(text);
          return (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base">Resumen de reglas</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {/* Required docs */}
                {cfg.required_documents?.length > 0 && (
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Documentos requeridos</p>
                    <div className="flex flex-wrap gap-1.5">
                      {cfg.required_documents.map((d: string) => (
                        <Badge key={d} variant="secondary">{d}</Badge>
                      ))}
                    </div>
                  </div>
                )}
                {/* Rules */}
                {cfg.rules?.length > 0 && (
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Reglas ({cfg.rules.length})</p>
                    <div className="space-y-1.5">
                      {cfg.rules.map((r: any) => (
                        <div key={r.id} className="flex items-start justify-between gap-3 rounded-md border bg-muted/20 px-3 py-2 text-sm">
                          <div>
                            <span className="font-medium">{r.name ?? r.id}</span>
                            {r.expr && (
                              <span className="ml-2 font-mono text-xs text-muted-foreground">
                                {r.expr.fact} {r.expr.op} {JSON.stringify(r.expr.value)}
                              </span>
                            )}
                          </div>
                          <div className="flex shrink-0 gap-1.5">
                            <Badge variant="outline" className="text-[10px]">{r.type}</Badge>
                            {r.decision_critical && (
                              <Badge variant="outline" className="text-[10px] border-destructive/40 text-destructive">crítica</Badge>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          );
        } catch { return null; }
      })()}
    </div>
  );
}
