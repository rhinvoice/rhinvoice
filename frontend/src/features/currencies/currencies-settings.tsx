import { useQuery } from "@tanstack/react-query";
import { ArrowDownIcon, ArrowUpIcon, GripVerticalIcon, LibraryIcon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { useI18n } from "@/components/i18n/use-i18n";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  currenciesQuery,
  useOrderCurrencies,
  useRemoveCurrency,
  type Currency,
} from "@/features/currencies/api";
import { CurrencyPickerDialog } from "@/features/currencies/currency-picker-dialog";
import { currencyName } from "@/features/shared/currency-model";
import { FormAlert } from "@/features/shared/form-alert";
import { moved, moveTarget } from "@/features/shared/reorder-model";
import { useErrorMessage } from "@/features/shared/use-error-message";
import { cn } from "@/lib/cn";

/**
 * The currencies offered for documents, prices and accounts, in their order (ADR 0048,
 * variant 1A): dragging a currency or Alt+↑/↓ sorts them. Removing deletes an unused one and
 * hides one in use; hidden ones come back through the list of all currencies.
 */
export function CurrenciesSettings() {
  const { t, locale } = useI18n();
  const errorMessage = useErrorMessage();
  const currencies = useQuery(currenciesQuery);
  const order = useOrderCurrencies();
  const remove = useRemoveCurrency();
  const [picking, setPicking] = useState(false);
  const [dragging, setDragging] = useState<number | null>(null);
  const [dropTarget, setDropTarget] = useState<number | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const offered = (currencies.data ?? []).filter((entry) => !entry.hidden);
  // While the new order is saved, the list shows it already.
  const pending = order.isPending ? order.variables : undefined;
  const shown =
    pending === undefined
      ? offered
      : pending.flatMap((code) => offered.filter((entry) => entry.code === code));

  const reorder = (from: number, to: number) => {
    const entry = shown[from];
    if (entry === undefined || from === to) return;
    setAnnouncement(t("currencies.moved", { code: entry.code, position: to + 1 }));
    order.mutate(
      moved(
        shown.map((item) => item.code),
        from,
        to,
      ),
      {
        onError: (caught) => {
          toast.error(errorMessage(caught));
        },
      },
    );
  };
  const removeCurrency = (code: Currency) => {
    remove.mutate(code, {
      onSuccess: ({ removal }) => {
        toast.success(
          removal === "hidden"
            ? t("currencies.removedHidden", { code })
            : t("currencies.removed", { code }),
        );
      },
      onError: (caught) => {
        toast.error(errorMessage(caught));
      },
    });
  };

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="text-lg font-semibold">{t("currencies.title")}</h2>
          <p className="text-sm text-muted-foreground">{t("currencies.description")}</p>
        </div>
        <Button
          className="shrink-0"
          variant="outline"
          onClick={() => {
            setPicking(true);
          }}
        >
          <LibraryIcon aria-hidden="true" />
          {t("currencies.fromList")}
        </Button>
      </div>
      <FormAlert message={currencies.isError ? errorMessage(currencies.error) : null} />
      {currencies.data === undefined ? (
        currencies.isPending ? (
          <Skeleton className="h-48 w-full" />
        ) : null
      ) : (
        <>
          <p id="currencies-sort-hint" className="text-sm text-muted-foreground">
            {t("currencies.sortHint")}
          </p>
          <ol className="flex flex-col rounded-lg border" aria-label={t("currencies.title")}>
            {shown.map((entry, index) => (
              <li
                key={entry.code}
                className={cn(
                  "relative flex items-center gap-1 border-b px-1 last:border-b-0",
                  dragging === index && "opacity-40",
                  dropTarget === index &&
                    dragging !== null &&
                    (dragging < index
                      ? "after:absolute after:inset-x-0 after:-bottom-px after:h-0.5 after:rounded-full after:bg-primary"
                      : "before:absolute before:inset-x-0 before:-top-px before:h-0.5 before:rounded-full before:bg-primary"),
                )}
              >
                <button
                  type="button"
                  id={`currency-${entry.code}`}
                  // Dragging is the pointer shortcut; Alt+↑/↓ does the same (WCAG 2.5.7).
                  draggable
                  aria-label={t("currencies.sort", { code: entry.code })}
                  aria-describedby="currencies-sort-hint"
                  className="cursor-grab rounded-md p-2 text-muted-foreground transition-colors hover:bg-muted focus-visible:bg-muted"
                  onKeyDown={(event) => {
                    const to = moveTarget(event, index, shown.length);
                    if (to === null) return;
                    event.preventDefault();
                    reorder(index, to);
                    // Back to the currency at its new place, for keyboard users.
                    requestAnimationFrame(() => {
                      document.getElementById(`currency-${entry.code}`)?.focus();
                    });
                  }}
                  onDragStart={(event) => {
                    event.dataTransfer.effectAllowed = "move";
                    event.dataTransfer.setData("text/plain", entry.code);
                    setDragging(index);
                  }}
                  onDragOver={(event) => {
                    event.preventDefault();
                    event.dataTransfer.dropEffect = "move";
                    if (dragging !== null && dragging !== index) setDropTarget(index);
                  }}
                  onDragLeave={() => {
                    if (dropTarget === index) setDropTarget(null);
                  }}
                  onDrop={(event) => {
                    event.preventDefault();
                    // Only a real drop moves; a cancelled drag (Esc, outside) does nothing.
                    if (dragging !== null && dragging !== index) reorder(dragging, index);
                    setDragging(null);
                    setDropTarget(null);
                  }}
                  onDragEnd={() => {
                    setDragging(null);
                    setDropTarget(null);
                  }}
                >
                  <GripVerticalIcon className="size-4" aria-hidden="true" />
                </button>
                <span className="grid min-w-0 flex-1 grid-cols-[3.5rem_minmax(0,1fr)] items-center gap-3 py-2.5">
                  <span className="font-mono font-medium">{entry.code}</span>
                  <span className="flex min-w-0 flex-wrap items-center gap-2">
                    <span className="break-words">{currencyName(entry.code, locale)}</span>
                    {entry.company_currency ? (
                      <Badge variant="neutral">{t("currencies.companyCurrency")}</Badge>
                    ) : null}
                  </span>
                </span>
                {entry.company_currency ? null : (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    disabled={remove.isPending}
                    aria-label={t("currencies.remove", { code: entry.code })}
                    onClick={() => {
                      removeCurrency(entry.code);
                    }}
                  >
                    {t("currencies.removeShort")}
                  </Button>
                )}
                {/* Without dragging or keys (WCAG 2.5.7), e.g. on phones. */}
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  disabled={index === 0}
                  aria-label={t("currencies.moveUp", { code: entry.code })}
                  onClick={() => {
                    reorder(index, index - 1);
                  }}
                >
                  <ArrowUpIcon aria-hidden="true" />
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  disabled={index === shown.length - 1}
                  aria-label={t("currencies.moveDown", { code: entry.code })}
                  onClick={() => {
                    reorder(index, index + 1);
                  }}
                >
                  <ArrowDownIcon aria-hidden="true" />
                </Button>
              </li>
            ))}
          </ol>
          <p className="sr-only" aria-live="polite">
            {announcement}
          </p>
        </>
      )}
      {picking ? (
        <CurrencyPickerDialog
          onClose={() => {
            setPicking(false);
          }}
        />
      ) : null}
    </div>
  );
}
