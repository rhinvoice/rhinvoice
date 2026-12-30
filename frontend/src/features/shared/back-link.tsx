import { Link } from "@tanstack/react-router";
import { ArrowLeftIcon } from "lucide-react";

type BackTarget = "/invoices" | "/quotes" | "/customers" | "/articles" | "/recurring";

/** A view of a list to go back to, such as the delivery notes among the invoices. */
interface BackView {
  readonly view: "delivery_notes";
}

/** The way back to the page a sub-page belongs to, above its title. */
export function BackLink({
  to,
  search,
  label,
}: {
  readonly to: BackTarget;
  readonly search?: BackView;
  readonly label: string;
}) {
  return (
    <Link
      to={to}
      search={search ?? {}}
      className="inline-flex min-h-6 w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
    >
      <ArrowLeftIcon className="size-4" aria-hidden="true" />
      {label}
    </Link>
  );
}
