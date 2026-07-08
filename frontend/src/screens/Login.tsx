import { useState } from "react";
import { ShieldCheck, AlertTriangle } from "lucide-react";
import { useAuth } from "../auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";

export default function Login() {
  const { login, setNewPassword, needsNewPassword } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [newPw, setNewPw]       = useState("");
  const [err, setErr]           = useState("");
  const [busy, setBusy]         = useState(false);

  const submit = async () => {
    setErr(""); setBusy(true);
    try {
      if (needsNewPassword) await setNewPassword(newPw);
      else await login(username, password);
    } catch (e: any) {
      setErr(e.message ?? String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/30 p-4">
      <div className="w-full max-w-sm space-y-6">
        {/* Logo */}
        <div className="flex flex-col items-center gap-2 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-primary text-primary-foreground">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-lg font-semibold tracking-tight">IDP Bancaria</h1>
            <p className="text-sm text-muted-foreground">Plataforma de elegibilidad documental</p>
          </div>
        </div>

        <Card>
          <CardHeader className="pb-2">
            <p className="text-sm font-medium">
              {needsNewPassword ? "Define tu nueva contraseña" : "Iniciar sesión"}
            </p>
          </CardHeader>
          <CardContent className="space-y-4">
            {!needsNewPassword ? (
              <>
                <div className="space-y-1.5">
                  <Label htmlFor="u">Usuario</Label>
                  <Input id="u" value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="p">Contraseña</Label>
                  <Input
                    id="p" type="password" value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && submit()}
                  />
                </div>
              </>
            ) : (
              <>
                <p className="text-sm text-muted-foreground">
                  Este es tu primer inicio de sesión. Define una contraseña nueva para continuar.
                </p>
                <div className="space-y-1.5">
                  <Label htmlFor="np">Nueva contraseña</Label>
                  <Input
                    id="np" type="password" value={newPw}
                    onChange={(e) => setNewPw(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && submit()}
                    autoFocus
                  />
                </div>
              </>
            )}

            {err && (
              <Alert variant="destructive">
                <AlertTriangle className="h-4 w-4" />
                <AlertDescription>{err}</AlertDescription>
              </Alert>
            )}

            <Button className="w-full" onClick={submit} disabled={busy}>
              {busy ? "…" : needsNewPassword ? "Guardar y entrar" : "Entrar"}
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
