import { Suspense } from "react";

import { InvoiceList } from "./InvoiceList";

export const metadata = { title: "Invoices" };

export default function InvoicesPage() {
  return (
    <Suspense>
      <InvoiceList />
    </Suspense>
  );
}
