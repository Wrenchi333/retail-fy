import { APP_NAME, APP_TAGLINE } from "@/lib/brand";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_1.1fr]">
      <section className="hidden flex-col justify-between bg-fg p-12 text-bg lg:flex">
        <p className="font-display text-xl">
          <span className="mr-2 inline-grid size-8 place-items-center rounded-md bg-accent text-sm text-white">₹</span>
          {APP_NAME}
        </p>
        <div>
          <p className="font-display text-5xl leading-[1.05]">
            Know your
            <br />
            profit. Every day.
          </p>
          <p className="mt-5 max-w-md text-lg opacity-70">
            Scan bills, track sales and margins, and stay on top of GST — built for kirana and general stores.
          </p>
        </div>
        <p className="text-sm opacity-50">{APP_TAGLINE}</p>
      </section>
      <main className="flex items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-md">{children}</div>
      </main>
    </div>
  );
}
