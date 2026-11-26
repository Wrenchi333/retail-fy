import { Suspense } from "react";

import { SalesReport } from "./SalesReport";

export const metadata = { title: "Sales & P&L" };

export default function SalesPage() {
  return (
    <Suspense>
      <SalesReport />
    </Suspense>
  );
}
