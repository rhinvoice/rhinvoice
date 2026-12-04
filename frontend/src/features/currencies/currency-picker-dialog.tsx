import { useQuery } from "@tanstack/react-query";
import { SearchIcon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { useI18n } from "@/components/i18n/use-i18n";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useRunOnce } from "@/components/use-run-once";
import {
  currenciesQuery,
  currencyCodesQuery,
  useAddCurrencies,
  type Currency,
} from "@/features/currencies/api";
import { pickerEntries } from "@/features/currencies/currency-picker-model";
import { FormAlert } from "@/features/shared/form-alert";
import { useErrorMessage } from "@/features/shared/use-error-message";
import { cn } from "@/lib/cn";

/**
 * Currencies from the ISO 4217 list and the hidden ones, searchable by code or name (ADR 0048,
 * variant 1A); several are added at once and go to the end of the list.
 */
export function CurrencyPickerDialog({ onClose }: { readonly onClose: () => void }) {
  const { t, locale } = useI18n();
  const errorMessage = useErrorMessage();
  const codes = useQuery(currencyCodesQuery);
  const listed = useQuery(currenciesQuery);
  const add = useAddCurrencies();
  const once = useRunOnce();
  const [search, setSearch] = useState("");
  const [chosen, setChosen] = useState<readonly Currency[]>([]);
  const entries = pickerEntries(codes.data ?? [], listed.data ?? [], search, locale);
  const toggle = (code: Currency, checked: boolean) => {
    setChosen((current) =>
      checked ? [...current, code] : current.filter((entry) => entry !== code),
    );
  };
  const failed = codes.isError ? codes.error : listed.isError ? listed.error : null;

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent closeLabel={t("common.close")}>
        <DialogHeader>
          <DialogTitle>{t("currencies.pickerTitle")}</DialogTitle>
          <DialogDescription>{t("currencies.pickerHint")}</DialogDescription>
        </DialogHeader>
        <FormAlert message={failed === null ? null : errorMessage(failed)} />
        {codes.data === undefined || listed.data === undefined ? (
          failed === null ? (
            <Skeleton className="h-48 w-full" />
          ) : null
        ) : (
          <div className="flex min-h-0 flex-col gap-3">
            <div className="relative">
              <SearchIcon
                className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                type="search"
                className="pl-8"
                value={search}
                aria-label={t("currencies.search")}
                placeholder={t("currencies.search")}
                onChange={(event) => {
                  setSearch(event.target.value);
                }}
              />
            </div>
            <div className="flex max-h-[50vh] flex-col gap-1 overflow-y-auto pr-1">
              {entries.length === 0 ? (
                <p className="text-sm text-muted-foreground">{t("currencies.noMatch")}</p>
              ) : (
                entries.map((entry) => {
                  const checked = chosen.includes(entry.code);
                  return (
                    <label
                      key={entry.code}
                      className={cn(
                        "grid cursor-pointer grid-cols-[1rem_minmax(0,1fr)_auto] items-center gap-3 rounded-lg border px-3 py-2 text-sm transition-colors hover:bg-muted",
                        checked && "border-primary",
                      )}
                    >
                      <input
                        type="checkbox"
                        className="size-4 accent-primary"
                        checked={checked}
                        onChange={(event) => {
                          toggle(entry.code, event.target.checked);
                        }}
                      />
                      <span className="min-w-0 break-words">
                        {entry.name}
                        {entry.hidden ? (
                          <span className="ml-2 text-xs text-muted-foreground">
                            {t("currencies.hiddenNote")}
                          </span>
                        ) : null}
                      </span>
                      <Badge variant="neutral" className="font-mono">
                        {entry.code}
                      </Badge>
                    </label>
                  );
                })
              )}
            </div>
          </div>
        )}
        <DialogFooter className="sm:items-center">
          <p className="text-sm text-muted-foreground sm:mr-auto" aria-live="polite">
            {t("currencies.chosen", { count: chosen.length })}
          </p>
          <Button type="button" variant="outline" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button
            type="button"
            disabled={chosen.length === 0}
            busy={once.busy}
            onClick={() =>
              once.run(() =>
                add.mutateAsync(chosen).then(
                  () => {
                    toast.success(t("currencies.added", { count: chosen.length }));
                    once.finish();
                    onClose();
                  },
                  (caught: unknown) => {
                    toast.error(errorMessage(caught));
                  },
                ),
              )
            }
          >
            {t("currencies.add")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
