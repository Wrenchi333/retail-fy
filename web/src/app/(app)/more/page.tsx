import { ChevronRight } from "lucide-react";
import Link from "next/link";

import { MORE } from "@/components/nav";
import { InstallApp } from "@/components/pwa";
import { PageHeader } from "@/components/ui";

export default function MorePage() {
  return (
    <>
      <PageHeader title="More" />
      <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border">
        {MORE.map(({ href, label, icon: Icon }) => (
          <li key={href}>
            <Link href={href} className="flex min-h-14 items-center gap-3 px-4 hover:bg-surface">
              <Icon className="size-5 text-muted" aria-hidden />
              <span className="flex-1 font-medium">{label}</span>
              <ChevronRight className="size-4 text-muted" aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
      <div className="mt-6">
        <InstallApp />
      </div>
    </>
  );
}
