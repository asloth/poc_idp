import { useState } from "react";
import { ShieldCheck, FileUp, SlidersHorizontal, Search, LogOut } from "lucide-react";
import { useAuth } from "./auth";
import { Button } from "@/components/ui/button";
import Login from "./screens/Login";
import Banker from "./screens/Banker";
import Authoring from "./screens/Authoring";
import Auditor from "./screens/Auditor";

type Tab = "banker" | "authoring" | "auditor";

export default function App() {
  const { session, loading, logout } = useAuth();
  const [tab, setTab] = useState<Tab>("banker");

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <div className="flex items-center gap-2 text-muted-foreground text-sm">
          <div className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />
          Cargando…
        </div>
      </div>
    );
  }
  if (!session) return <Login />;

  const can = (g: string) => session.groups.includes(g) || session.groups.includes("admin");
  const tabs: { id: Tab; label: string; icon: any; show: boolean }[] = [
    { id: "banker",    label: "Evaluación",  icon: FileUp,           show: can("banker") },
    { id: "authoring", label: "Reglas",      icon: SlidersHorizontal, show: can("business-manager") },
    { id: "auditor",   label: "Auditoría",   icon: Search,           show: can("auditor") },
  ];
  const visible = tabs.filter((t) => t.show);
  const active = visible.find((t) => t.id === tab)?.id ?? visible[0]?.id;

  return (
    <div className="min-h-screen bg-muted/20">
      <header className="sticky top-0 z-40 border-b bg-background/95 backdrop-blur">
        <div className="container flex h-14 items-center justify-between gap-4">
          {/* Brand */}
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-md bg-primary text-primary-foreground">
              <ShieldCheck className="h-4 w-4" />
            </div>
            <span className="font-semibold text-sm tracking-tight">IDP Bancaria</span>
          </div>

          {/* Nav */}
          <nav className="flex items-center gap-0.5">
            {visible.map((t) => (
              <Button
                key={t.id}
                variant={active === t.id ? "secondary" : "ghost"}
                size="sm"
                onClick={() => setTab(t.id)}
                className="gap-1.5"
              >
                <t.icon className="h-3.5 w-3.5" />
                {t.label}
              </Button>
            ))}
          </nav>

          {/* User */}
          <div className="flex items-center gap-2">
            <div className="hidden text-right sm:block">
              <p className="text-sm font-medium leading-tight">{session.username}</p>
              <p className="text-xs text-muted-foreground">{session.groups.join(", ")}</p>
            </div>
            <Button variant="ghost" size="icon" className="h-8 w-8" onClick={logout}>
              <LogOut className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </header>

      <main className="container max-w-3xl py-8">
        {visible.length === 0 && (
          <div className="rounded-lg border bg-card p-6 text-sm text-muted-foreground">
            Tu usuario no tiene roles asignados. Pide a un administrador que te agregue a un grupo en Cognito.
          </div>
        )}
        {active === "banker"    && <Banker />}
        {active === "authoring" && <Authoring />}
        {active === "auditor"   && <Auditor />}
      </main>
    </div>
  );
}
