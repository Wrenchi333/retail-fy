import { PageHeader } from "./ui";

export function ComingSoon({ title, phase, what }: { title: string; phase: number; what: string }) {
  return (
    <>
      <PageHeader title={title} />
      <div className="rounded-xl border border-dashed border-border p-8 text-center">
        <p className="text-xs font-semibold uppercase tracking-wider text-accent">Phase {phase}</p>
        <p className="mx-auto mt-2 max-w-md text-muted">{what}</p>
      </div>
    </>
  );
}
