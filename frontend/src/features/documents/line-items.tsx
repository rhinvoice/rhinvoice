import { useQuery } from "@tanstack/react-query";
import {
  ArrowDownIcon,
  ArrowUpIcon,
  CheckIcon,
  CircleAlertIcon,
  GripVerticalIcon,
  PencilIcon,
  PlusIcon,
  TextIcon,
  Trash2Icon,
} from "lucide-react";
import { useState, type KeyboardEvent } from "react";
import {
  Controller,
  useFieldArray,
  useFormContext,
  useWatch,
  type FieldError,
} from "react-hook-form";
import { toast } from "sonner";

import { useRunOnce } from "@/components/use-run-once";
import { useI18n } from "@/components/i18n/use-i18n";
import { Autocomplete } from "@/components/ui/autocomplete";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { useDebouncedValue } from "@/components/use-debounced-value";
import {
  articleOptionsQuery,
  useCreateArticle,
  type ArticleOption,
  type TaxTreatment,
} from "@/features/documents/api";
import {
  articleFromLine,
  canSaveAsArticle,
  emptyLine,
  fieldId,
  isBlankLine,
  lineFromArticle,
  lineLabel,
  linePercents,
  MAX_LINES,
  ownTreatment,
  SUPPLIES,
  type DocumentFormValues,
  type LineFormValues,
} from "@/features/documents/document-form-model";
import {
  inTotalChoice,
  inTotalTag,
  orphanedAlternatives,
  positionNumbers,
  parseInTotalChoice,
  replaceableLines,
  type InTotalTag,
} from "@/features/documents/in-total-model";
import type { CountryProfile } from "@/features/shared/country-profile-model";
import { moveTarget } from "@/features/shared/reorder-model";
import { useErrorMessage } from "@/features/shared/use-error-message";
import { defaultUnitId, unitLabelOf } from "@/features/shared/unit-model";
import { UnitSelect } from "@/features/shared/unit-select";
import { unitsQuery } from "@/features/shared/units-api";
import {
  PASS_THROUGH,
  percentsOn,
  shortRate,
  type Percents,
} from "@/features/shared/tax-rate-model";
import { TaxRateSelect } from "@/features/shared/tax-rate-select";
import { taxRatesQuery, type TaxRate } from "@/features/shared/tax-rates-api";
import { cn } from "@/lib/cn";
import { todayIso } from "@/lib/dates";
import { formatMoney, formatNumber } from "@/lib/format";
import { parseDecimal } from "@/lib/format/parse-decimal";

function ErrorText({ id, error }: { readonly id: string; readonly error: FieldError | undefined }) {
  if (error?.message === undefined) return null;
  return (
    <p id={id} className="flex items-start gap-1 text-xs text-destructive">
      <CircleAlertIcon className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
      {error.message}
    </p>
  );
}

interface LineItemsProps {
  /** Line amounts after the line discount, by index (null for text lines). */
  readonly amounts: readonly (string | null)[];
  /** Percentage of each rate on the document's date of supply; undefined until known. */
  readonly percents: Percents | undefined;
  /** The company's country: names its tax on pass-through items ("ohne MWST"). */
  readonly profile: CountryProfile;
  /** Treatment of goods lines when it differs from the document's (e.g. export). */
  readonly goodsTreatment: TaxTreatment | null | undefined;
  /** Index of the line being edited, null when all lines are closed. */
  readonly editing: number | null;
  readonly onEditingChange: (index: number | null) => void;
  /** Quotes offer optional and alternative items (ADR 0045). */
  readonly offersOptions?: boolean;
  /** Delivery notes: quantities only, no prices, discounts or taxes (ADR 0049). */
  readonly priceless?: boolean;
}

/**
 * The lines as a calm list: a click opens a line for editing, "Apply" closes it
 * again and "Cancel" restores what it was. Lines with errors stay open.
 */
export function LineItems({
  amounts,
  percents,
  profile,
  goodsTreatment,
  editing,
  onEditingChange,
  offersOptions = false,
  priceless = false,
}: LineItemsProps) {
  const { t } = useI18n();
  const { control, formState, getValues, setValue } = useFormContext<DocumentFormValues>();
  const { fields, append, insert, remove, move } = useFieldArray({ control, name: "lines" });
  const rates = useQuery(taxRatesQuery).data;
  // A new position starts in the first unit offered (ADR 0046).
  const unit = defaultUnitId(useQuery(unitsQuery).data);
  // Until the preview names them for the date of supply, today's percentages.
  const known = percents ?? percentsOn(rates ?? [], todayIso());
  const linesError = formState.errors.lines;
  const rootMessage = linesError?.root?.message ?? linesError?.message;
  // The open line as it was when it was opened, for "Cancel"; null for a new line.
  const [snapshot, setSnapshot] = useState<{
    readonly index: number;
    readonly line: LineFormValues | null;
  } | null>(null);
  // A line can also be opened from outside, e.g. by a click on the paper preview.
  // A blank one (the first line of a new document) counts as new: "Discard" removes
  // it instead of restoring an empty line that then fails its checks and stays open.
  if (editing !== null && snapshot?.index !== editing) {
    const line = getValues(`lines.${editing}`);
    setSnapshot({ index: editing, line: isBlankLine(line, unit) ? null : line });
  }
  const original = snapshot?.index === editing ? snapshot.line : null;

  // Dragging a closed line onto another moves it there (also possible with Alt+↑/↓).
  const [dragging, setDragging] = useState<number | null>(null);
  const [dropTarget, setDropTarget] = useState<number | null>(null);

  // An alternative whose line was removed or stopped counting becomes optional.
  const releaseAlternatives = () => {
    for (const at of orphanedAlternatives(getValues("lines"))) {
      setValue(`lines.${at}.in_total`, "optional", { shouldDirty: true });
      setValue(`lines.${at}.alternative_to`, null, { shouldDirty: true });
    }
  };
  const open = (index: number) => {
    setSnapshot({ index, line: getValues(`lines.${index}`) });
    onEditingChange(index);
  };
  const add = (kind: "item" | "text", index = fields.length) => {
    const focusName = `lines.${String(index)}.description` as const;
    if (index === fields.length) append(emptyLine(kind, unit), { focusName });
    else insert(index, emptyLine(kind, unit), { focusName });
    setSnapshot({ index, line: null });
    onEditingChange(index);
  };
  const close = (index: number) => {
    setSnapshot(null);
    onEditingChange(null);
    // Back to the line in the list, for keyboard users.
    requestAnimationFrame(() => {
      document.getElementById(`line-${String(index)}-summary`)?.focus();
    });
  };
  const cancel = (index: number) => {
    if (original === null) {
      remove(index);
      releaseAlternatives();
      setSnapshot(null);
      onEditingChange(null);
      return;
    }
    setValue(`lines.${index}`, original, { shouldDirty: true, shouldValidate: true });
    releaseAlternatives();
    close(index);
  };
  const reorder = (from: number, to: number) => {
    move(from, to);
    if (editing === from) {
      setSnapshot((current) => (current === null ? null : { ...current, index: to }));
      onEditingChange(to);
    }
  };

  return (
    <div className="flex flex-col gap-3" id={fieldId("lines")} tabIndex={-1}>
      {fields.length === 0 ? (
        <p className="rounded-md border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
          {t("documents.noLines")}
        </p>
      ) : (
        <ol className="flex flex-col">
          {fields.map((field, index) => {
            const errors = formState.errors.lines?.[index];
            return editing === index || errors !== undefined ? (
              <LineEditor
                key={field.id}
                index={index}
                count={fields.length}
                rates={rates}
                percents={known}
                profile={profile}
                goodsTreatment={goodsTreatment}
                offersOptions={offersOptions}
                priceless={priceless}
                onMarksChange={releaseAlternatives}
                isNew={editing === index && original === null}
                onApply={() => {
                  close(index);
                }}
                onCancel={() => {
                  cancel(index);
                }}
                onMove={(to) => {
                  reorder(index, to);
                }}
                onRemove={() => {
                  remove(index);
                  releaseAlternatives();
                  setSnapshot(null);
                  onEditingChange(null);
                }}
              />
            ) : (
              <LineSummary
                key={field.id}
                index={index}
                count={fields.length}
                amount={amounts[index] ?? null}
                priceless={priceless}
                rates={rates}
                percents={known}
                goodsTreatment={goodsTreatment}
                dragState={
                  dragging === index
                    ? "dragging"
                    : dropTarget === index && dragging !== null
                      ? // The line lands below the target when it comes from above.
                        dragging < index
                        ? "below"
                        : "above"
                      : "none"
                }
                onOpen={() => {
                  open(index);
                }}
                onMove={(to) => {
                  reorder(index, to);
                }}
                onDragStart={() => {
                  setDragging(index);
                }}
                onDragOver={() => {
                  if (dragging !== null && dragging !== index) setDropTarget(index);
                }}
                onDragLeave={() => {
                  if (dropTarget === index) setDropTarget(null);
                }}
                onDrop={() => {
                  // Only a real drop moves; a cancelled drag (Esc, outside) does nothing.
                  if (dragging !== null && dragging !== index) reorder(dragging, index);
                  setDragging(null);
                  setDropTarget(null);
                }}
                onDragEnd={() => {
                  setDragging(null);
                  setDropTarget(null);
                }}
              />
            );
          })}
        </ol>
      )}
      {typeof rootMessage === "string" ? (
        <p className="flex items-center gap-1.5 text-sm text-destructive">
          <CircleAlertIcon className="size-4" aria-hidden="true" />
          {rootMessage}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          variant="outline"
          disabled={fields.length >= MAX_LINES}
          onClick={() => {
            add("item");
          }}
        >
          <PlusIcon aria-hidden="true" />
          {t("documents.addLine")}
        </Button>
        <Button
          type="button"
          variant="ghost"
          disabled={fields.length >= MAX_LINES}
          onClick={() => {
            add("text");
          }}
        >
          <TextIcon aria-hidden="true" />
          {t("documents.addTextLine")}
        </Button>
      </div>
    </div>
  );
}

interface LineSummaryProps {
  readonly index: number;
  readonly count: number;
  readonly amount: string | null;
  readonly priceless: boolean;
  readonly rates: readonly TaxRate[] | undefined;
  readonly percents: Percents;
  readonly goodsTreatment: TaxTreatment | null | undefined;
  readonly dragState: "none" | "dragging" | "above" | "below";
  readonly onOpen: () => void;
  readonly onMove: (to: number) => void;
  readonly onDragStart: () => void;
  readonly onDragOver: () => void;
  readonly onDragLeave: () => void;
  readonly onDrop: () => void;
  readonly onDragEnd: () => void;
}

function LineSummary({
  index,
  count,
  amount,
  priceless,
  rates,
  percents,
  goodsTreatment,
  dragState,
  onOpen,
  onMove,
  onDragStart,
  onDragOver,
  onDragLeave,
  onDrop,
  onDragEnd,
}: LineSummaryProps) {
  const { t, locale } = useI18n();
  const { control } = useFormContext<DocumentFormValues>();
  const units = useQuery(unitsQuery).data;
  const line = useWatch({ control, name: `lines.${index}` });
  const lines = useWatch({ control, name: "lines" });
  const currency = useWatch({ control, name: "currency" });
  // The number the PDF prints; text lines and pass-through items have none.
  const position = positionNumbers(lines).get(line.key);
  const tag = inTotalTag(lines, index);
  const unitLabel = unitLabelOf(units, line.unit);
  const isItem = line.kind === "item";
  // The rate as the line shows it (variant 3B): "8.1 %", or with its name where unclear.
  const rate =
    line.tax === PASS_THROUGH
      ? t("documents.passThroughShort")
      : shortRate(
          rates ?? [],
          line.tax,
          linePercents(percents, ownTreatment(line.supply, goodsTreatment)),
          locale,
        );
  // What the user typed, in the number format of the language; unparsable input as typed.
  const display = (input: string, format: (value: string) => string) => {
    const value = parseDecimal(input, locale);
    return value === null ? input : format(value);
  };
  return (
    <li
      className={cn(
        "relative border-b transition-opacity last:border-b-0",
        dragState === "dragging" && "opacity-40",
        dragState === "above" &&
          "before:absolute before:inset-x-0 before:-top-px before:h-0.5 before:rounded-full before:bg-primary",
        dragState === "below" &&
          "after:absolute after:inset-x-0 after:-bottom-px after:h-0.5 after:rounded-full after:bg-primary",
      )}
    >
      <button
        type="button"
        id={`line-${String(index)}-summary`}
        // Dragging is the pointer shortcut; Alt+↑/↓ and the editor's arrows do the same.
        draggable
        onDragStart={(event) => {
          event.dataTransfer.effectAllowed = "move";
          event.dataTransfer.setData("text/plain", String(index));
          onDragStart();
        }}
        onDragOver={(event) => {
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
          onDragOver();
        }}
        onDragLeave={onDragLeave}
        onDrop={(event) => {
          event.preventDefault();
          onDrop();
        }}
        onDragEnd={onDragEnd}
        aria-label={lineLabel(t, "documents.editLine", position, {
          description: line.description,
        })}
        className="group -mx-2 grid w-[calc(100%+1rem)] grid-cols-[1.75rem_minmax(0,1fr)_auto] items-start gap-x-3 gap-y-0.5 rounded-md px-2 py-3 text-left transition-colors hover:bg-muted focus-visible:bg-muted"
        onClick={onOpen}
        onKeyDown={(event) => {
          const to = moveTarget(event, index, count);
          if (to === null) return;
          event.preventDefault();
          onMove(to);
          requestAnimationFrame(() => {
            document.getElementById(`line-${String(to)}-summary`)?.focus();
          });
        }}
      >
        <span className="relative text-sm text-muted-foreground tabular-nums">
          <span className="group-hover:invisible">{position ?? ""}</span>
          <GripVerticalIcon
            className="invisible absolute top-0.5 left-0 size-4 cursor-grab group-hover:visible"
            aria-hidden="true"
          />
        </span>
        <span className="flex min-w-0 flex-col">
          <span
            className={cn(
              "flex flex-wrap items-center gap-x-2 gap-y-1",
              isItem ? "font-medium" : "font-semibold",
            )}
          >
            <span className="min-w-0 break-words">{line.description}</span>
            <TotalTag tag={tag} />
          </span>
          {line.details === "" ? null : (
            <span className="text-sm break-words whitespace-pre-line text-muted-foreground">
              {line.details}
            </span>
          )}
          {isItem && priceless ? (
            <span className="text-sm text-muted-foreground tabular-nums">
              {display(line.quantity, (value) => formatNumber(value, locale, 4))} {unitLabel}
              {line.ordered === null
                ? ""
                : ` · ${t("documents.ordered", {
                    quantity: `${formatNumber(line.ordered, locale, 4)} ${unitLabel}`.trim(),
                  })}`}
            </span>
          ) : isItem ? (
            <span className="text-sm text-muted-foreground tabular-nums">
              {display(line.quantity, (value) => formatNumber(value, locale, 4))} {unitLabel} ×{" "}
              {display(line.unit_price === "" ? "0" : line.unit_price, (value) =>
                formatMoney(value, currency, locale, 4),
              )}
              {line.discount_percent === "" || line.discount_percent === "0"
                ? ""
                : ` · −${display(line.discount_percent, (value) => formatNumber(value, locale, 2))} %`}
              {rate === null ? "" : ` · ${rate}`}
              {line.supply === "goods" ? ` · ${t("supply.goods")}` : ""}
            </span>
          ) : null}
        </span>
        <span
          className={cn(
            "flex items-center gap-2 text-right font-semibold tabular-nums",
            // Not in the total: the amount is muted, as in the PDF (ADR 0045).
            tag !== null && "font-normal text-muted-foreground",
          )}
        >
          {isItem && !priceless && amount !== null ? formatMoney(amount, currency, locale) : ""}
          <PencilIcon
            className="size-4 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100"
            aria-hidden="true"
          />
        </span>
      </button>
    </li>
  );
}

/** "Optional" or "Alternative to 2" next to an item outside the total. */
export function TotalTag({
  tag,
  className,
}: {
  readonly tag: InTotalTag;
  readonly className?: string;
}) {
  const { t } = useI18n();
  if (tag === null) return null;
  return (
    <Badge variant={tag.kind === "optional" ? "neutral" : "info"} className={className}>
      {tag.kind === "optional"
        ? t("documents.inTotalOptional")
        : tag.number === null
          ? t("documents.alternativeTagPlain")
          : t("documents.alternativeTag", { number: tag.number })}
    </Badge>
  );
}

interface LineEditorProps {
  readonly rates: readonly TaxRate[] | undefined;
  readonly percents: Percents;
  readonly profile: CountryProfile;
  readonly goodsTreatment: TaxTreatment | null | undefined;
  readonly index: number;
  readonly count: number;
  readonly offersOptions: boolean;
  readonly priceless: boolean;
  /** Called after the line's place in the total changed. */
  readonly onMarksChange: () => void;
  readonly isNew: boolean;
  readonly onApply: () => void;
  readonly onCancel: () => void;
  readonly onMove: (to: number) => void;
  readonly onRemove: () => void;
}

function LineEditor({
  index,
  count,
  rates,
  percents,
  profile,
  goodsTreatment,
  offersOptions,
  priceless,
  onMarksChange,
  isNew,
  onApply,
  onCancel,
  onMove,
  onRemove,
}: LineEditorProps) {
  const { t, locale } = useI18n();
  const { control, register, formState, getValues, setValue, trigger } =
    useFormContext<DocumentFormValues>();
  const units = useQuery(unitsQuery);
  const kind = useWatch({ control, name: `lines.${index}.kind` });
  const currency = useWatch({ control, name: "currency" });
  const details = useWatch({ control, name: `lines.${index}.details` });
  const tax = useWatch({ control, name: `lines.${index}.tax` });
  const supply = useWatch({ control, name: `lines.${index}.supply` });
  const line = useWatch({ control, name: `lines.${index}` });
  const own = ownTreatment(supply, goodsTreatment);
  const [showDetails, setShowDetails] = useState(false);
  const [saveAsArticle, setSaveAsArticle] = useState(false);
  const createArticle = useCreateArticle();
  const errorMessage = useErrorMessage();
  const errors = formState.errors.lines?.[index];
  const lines = useWatch({ control, name: "lines" });
  // The number the PDF prints; text lines and pass-through items have none.
  const position = positionNumbers(lines).get(line.key);
  const path = (field: string) => `lines.${String(index)}.${field}`;
  const id = (field: string) => fieldId(path(field));
  const describedBy = (field: keyof NonNullable<typeof errors>) =>
    errors?.[field] === undefined ? undefined : `${id(field)}-error`;
  const isItem = kind === "item";

  // Once per line: Enter and the button while the line is being checked would otherwise
  // each save it as an article.
  const applying = useRunOnce();
  const apply = () => applying.run(check);
  const check = async () => {
    // Only a complete line closes; otherwise its errors show right here.
    if (!(await trigger(`lines.${index}`))) return;
    const applied = getValues(`lines.${index}`);
    if (isNew && saveAsArticle && canSaveAsArticle(applied)) {
      // The line closes right away; the callbacks of mutate() would not outlive it.
      createArticle.mutateAsync(articleFromLine(applied, currency, locale)).then(
        (article) => {
          // The line may have moved meanwhile; it keeps its key.
          const at = getValues("lines").findIndex((other) => other.key === applied.key);
          if (at >= 0) setValue(`lines.${at}.article_id`, article.id, { shouldDirty: true });
          toast.success(
            t("documents.articleSaved", { name: article.name, number: article.number }),
          );
        },
        (caught: unknown) => {
          toast.error(errorMessage(caught) ?? t("error.generic"));
        },
      );
    }
    onApply();
  };
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    const to = moveTarget(event, index, count);
    if (to !== null) {
      event.preventDefault();
      onMove(to);
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      onCancel();
    }
  };
  // ↵ in a field applies the line (⌘↵ still saves the whole document).
  const onEnter = (event: KeyboardEvent<HTMLInputElement>) => {
    onKeyDown(event);
    if (event.key !== "Enter" || event.metaKey || event.ctrlKey || event.defaultPrevented) return;
    event.preventDefault();
    void apply();
  };

  return (
    <li
      aria-label={lineLabel(t, "documents.lineLabel", position)}
      className="my-2 flex flex-col gap-3 rounded-lg border border-primary/50 bg-card p-4 shadow-sm ring-3 ring-ring/15"
    >
      <div className="flex flex-col gap-1.5">
        <label htmlFor={id("description")} className="text-sm font-medium">
          {isItem ? t("documents.lineDescription") : t("documents.lineText")}
        </label>
        <Controller
          control={control}
          name={`lines.${index}.description`}
          render={({ field }) => (
            <ArticleAutocomplete
              id={id("description")}
              inputRef={field.ref}
              value={field.value}
              enabled={isItem}
              aria-invalid={errors?.description === undefined ? undefined : true}
              aria-describedby={describedBy("description")}
              onChange={field.onChange}
              onBlur={field.onBlur}
              onKeyDown={onEnter}
              onPick={(article) => {
                setValue(
                  `lines.${index}`,
                  lineFromArticle(getValues(`lines.${index}`), article, currency, locale),
                  { shouldDirty: true, shouldValidate: true },
                );
                setShowDetails(article.description !== "");
              }}
            />
          )}
        />
        <ErrorText id={`${id("description")}-error`} error={errors?.description} />
        {showDetails || details !== "" ? (
          <>
            <label htmlFor={id("details")} className="sr-only">
              {lineLabel(t, "documents.lineDetails", position)}
            </label>
            <Textarea
              id={id("details")}
              onKeyDown={onKeyDown}
              rows={2}
              className="min-h-14"
              placeholder={t("documents.lineDetailsPlaceholder")}
              {...register(`lines.${index}.details`)}
            />
          </>
        ) : (
          <Button
            type="button"
            variant="link"
            size="sm"
            className="h-6 w-fit px-0 text-xs"
            onClick={() => {
              setShowDetails(true);
            }}
          >
            {t("documents.addDetails")}
            <span className="sr-only">{lineLabel(t, "documents.lineLabel", position)}</span>
          </Button>
        )}
      </div>

      {isItem ? (
        <div className="grid grid-cols-2 gap-3 @lg:grid-cols-4">
          <div className="flex flex-col gap-1.5">
            <label htmlFor={id("quantity")} className="text-sm font-medium">
              {t("documents.lineQuantity")}
            </label>
            <Input
              id={id("quantity")}
              inputMode="decimal"
              className="text-right tabular-nums"
              aria-invalid={errors?.quantity === undefined ? undefined : true}
              aria-describedby={describedBy("quantity")}
              onKeyDown={onEnter}
              {...register(`lines.${index}.quantity`)}
            />
            <ErrorText id={`${id("quantity")}-error`} error={errors?.quantity} />
            {line.ordered === null ? null : (
              <p className="text-xs text-muted-foreground">
                {t("documents.ordered", { quantity: formatNumber(line.ordered, locale, 4) })}
              </p>
            )}
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor={id("unit")} className="text-sm font-medium">
              {t("documents.lineUnit")}
            </label>
            <Controller
              control={control}
              name={`lines.${index}.unit`}
              render={({ field }) => (
                <UnitSelect
                  id={id("unit")}
                  ref={field.ref}
                  value={field.value}
                  units={units.data}
                  allowNone
                  onChange={field.onChange}
                  onBlur={field.onBlur}
                  onKeyDown={onKeyDown}
                />
              )}
            />
          </div>
          {priceless ? null : (
            <>
              <div className="flex flex-col gap-1.5">
                <label htmlFor={id("unit_price")} className="text-sm font-medium">
                  {t("documents.linePriceIn", { currency })}
                </label>
                <Input
                  id={id("unit_price")}
                  inputMode="decimal"
                  className="text-right tabular-nums"
                  aria-invalid={errors?.unit_price === undefined ? undefined : true}
                  aria-describedby={describedBy("unit_price")}
                  onKeyDown={onEnter}
                  {...register(`lines.${index}.unit_price`)}
                />
                <ErrorText id={`${id("unit_price")}-error`} error={errors?.unit_price} />
              </div>
              <div className="flex flex-col gap-1.5">
                <label htmlFor={id("discount_percent")} className="text-sm font-medium">
                  {t("documents.lineDiscount")}
                </label>
                <Input
                  id={id("discount_percent")}
                  inputMode="decimal"
                  className="text-right tabular-nums"
                  aria-invalid={errors?.discount_percent === undefined ? undefined : true}
                  aria-describedby={describedBy("discount_percent")}
                  onKeyDown={onEnter}
                  {...register(`lines.${index}.discount_percent`)}
                />
                <ErrorText
                  id={`${id("discount_percent")}-error`}
                  error={errors?.discount_percent}
                />
              </div>
              <div className="col-span-2 flex flex-col gap-1.5">
                <label htmlFor={id("tax")} className="text-sm font-medium">
                  {t("documents.lineTax")}
                </label>
                <Controller
                  control={control}
                  name={`lines.${index}.tax`}
                  render={({ field }) => (
                    <TaxRateSelect
                      id={id("tax")}
                      ref={field.ref}
                      value={field.value}
                      rates={rates}
                      percents={linePercents(percents, own)}
                      profile={profile}
                      aria-invalid={errors?.tax === undefined ? undefined : true}
                      aria-describedby={
                        errors?.tax === undefined
                          ? tax === PASS_THROUGH
                            ? `${id("tax")}-pass-through`
                            : undefined
                          : `${id("tax")}-error`
                      }
                      onKeyDown={onKeyDown}
                      onChange={field.onChange}
                      onBlur={field.onBlur}
                    />
                  )}
                />
                <ErrorText id={`${id("tax")}-error`} error={errors?.tax} />
                {tax === PASS_THROUGH ? (
                  <p id={`${id("tax")}-pass-through`} className="text-xs text-muted-foreground">
                    {t("documents.passThroughHint")}
                  </p>
                ) : null}
              </div>
            </>
          )}
          {offersOptions ? (
            <InTotalField index={index} onKeyDown={onKeyDown} onChange={onMarksChange} />
          ) : null}
          {/* Goods or services matter for the tax only: not for pass-through items. */}
          {tax === PASS_THROUGH || priceless ? null : (
            <div className="col-span-2 flex flex-col gap-1.5">
              <label htmlFor={id("supply")} className="text-sm font-medium">
                {t("documents.lineSupply")}
              </label>
              <NativeSelect
                id={id("supply")}
                aria-describedby={own === null ? undefined : `${id("supply")}-treatment`}
                onKeyDown={onKeyDown}
                {...register(`lines.${index}.supply`)}
              >
                {SUPPLIES.map((option) => (
                  <option key={option} value={option}>
                    {t(`supply.${option}`)}
                  </option>
                ))}
              </NativeSelect>
              {own === null ? null : (
                <p id={`${id("supply")}-treatment`} className="text-xs text-muted-foreground">
                  {t("documents.goodsTreatment", { treatment: t(`treatment.${own}`) })}
                </p>
              )}
            </div>
          )}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" size="sm" onClick={apply}>
          <CheckIcon aria-hidden="true" />
          {t("documents.applyLine")}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          // Keeps the focus in the field: leaving it would show its error first, which
          // moves this button away from under the pointer before the click lands.
          onMouseDown={(event) => {
            event.preventDefault();
          }}
          onClick={onCancel}
        >
          {isNew ? t("documents.discardLine") : t("common.cancel")}
        </Button>
        {isNew && isItem && !priceless && line.article_id === null ? (
          <label className="flex cursor-pointer items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-4 accent-primary"
              checked={saveAsArticle && canSaveAsArticle(line)}
              disabled={!canSaveAsArticle(line)}
              onChange={(event) => {
                setSaveAsArticle(event.target.checked);
              }}
            />
            {t("documents.saveAsArticle")}
          </label>
        ) : null}
        <span className="ml-auto flex gap-1">
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            disabled={index === 0}
            onClick={() => {
              onMove(index - 1);
            }}
            aria-label={lineLabel(t, "documents.moveUp", position)}
          >
            <ArrowUpIcon aria-hidden="true" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            disabled={index === count - 1}
            onClick={() => {
              onMove(index + 1);
            }}
            aria-label={lineLabel(t, "documents.moveDown", position)}
          >
            <ArrowDownIcon aria-hidden="true" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            className="text-destructive hover:bg-destructive/10 hover:text-destructive"
            onClick={onRemove}
            aria-label={lineLabel(t, "documents.removeLine", position)}
          >
            <Trash2Icon aria-hidden="true" />
          </Button>
        </span>
      </div>
    </li>
  );
}

interface InTotalFieldProps {
  readonly index: number;
  readonly onKeyDown: (event: KeyboardEvent<HTMLElement>) => void;
  readonly onChange: () => void;
}

/** Whether an item of a quote counts: yes, optional or instead of another item (ADR 0045). */
function InTotalField({ index, onKeyDown, onChange }: InTotalFieldProps) {
  const { t } = useI18n();
  const { control, formState, setValue } = useFormContext<DocumentFormValues>();
  const lines = useWatch({ control, name: "lines" });
  const line = useWatch({ control, name: `lines.${index}` });
  const error = formState.errors.lines?.[index]?.in_total;
  const id = fieldId(`lines.${String(index)}.in_total`);
  const choice = inTotalChoice(line);
  const describedBy =
    error === undefined ? (choice === "yes" ? undefined : `${id}-hint`) : `${id}-error`;
  return (
    <div className="col-span-2 flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {t("documents.lineInTotal")}
      </label>
      <NativeSelect
        id={id}
        value={choice}
        aria-invalid={error === undefined ? undefined : true}
        aria-describedby={describedBy}
        onKeyDown={onKeyDown}
        onChange={(event) => {
          const marks = parseInTotalChoice(event.target.value);
          setValue(`lines.${index}.in_total`, marks.in_total, { shouldDirty: true });
          setValue(`lines.${index}.alternative_to`, marks.alternative_to, { shouldDirty: true });
          onChange();
        }}
      >
        <option value="yes">{t("documents.inTotalYes")}</option>
        <option value="optional">{t("documents.inTotalOptional")}</option>
        {replaceableLines(lines, index).map((target) => (
          <option key={target.key} value={`alternative:${target.key}`}>
            {target.number === null
              ? t("documents.inTotalAlternativeToLine", { description: target.description })
              : t("documents.inTotalAlternativeTo", { number: target.number })}
          </option>
        ))}
      </NativeSelect>
      <ErrorText id={`${id}-error`} error={error} />
      {error === undefined && choice !== "yes" ? (
        <p id={`${id}-hint`} className="text-xs text-muted-foreground">
          {t("documents.inTotalHint")}
        </p>
      ) : null}
    </div>
  );
}

interface ArticleAutocompleteProps {
  readonly id: string;
  readonly inputRef: (element: HTMLInputElement | null) => void;
  readonly value: string;
  readonly enabled: boolean;
  readonly onChange: (value: string) => void;
  readonly onBlur: () => void;
  readonly onKeyDown: (event: KeyboardEvent<HTMLInputElement>) => void;
  readonly onPick: (article: ArticleOption) => void;
  readonly "aria-invalid": boolean | undefined;
  readonly "aria-describedby": string | undefined;
}

/** Description input of a line that suggests articles while typing (from 2 characters). */
function ArticleAutocomplete({
  id,
  inputRef,
  value,
  enabled,
  onChange,
  onBlur,
  onKeyDown,
  onPick,
  ...aria
}: ArticleAutocompleteProps) {
  const { t, locale } = useI18n();
  const [typing, setTyping] = useState(false);
  const term = useDebouncedValue(value.trim(), 200);
  const articles = useQuery({
    ...articleOptionsQuery(term),
    enabled: enabled && typing && term.length >= 2,
  });
  return (
    <Autocomplete
      id={id}
      ref={inputRef}
      value={value}
      minLength={2}
      listLabel={t("articles.title")}
      countLabel={(count) => t("common.results", { count })}
      onValueChange={(next) => {
        setTyping(true);
        onChange(next);
      }}
      onBlur={() => {
        setTyping(false);
        onBlur();
      }}
      onKeyDown={onKeyDown}
      options={enabled && typing ? (articles.data?.items ?? []) : []}
      optionKey={(article) => article.id}
      onSelect={(article) => {
        setTyping(false);
        onPick(article);
      }}
      renderOption={(article) => (
        <>
          <span className="font-medium">{article.name}</span>
          <span className="text-xs text-muted-foreground">
            {article.number}
            {Object.entries(article.prices).map(([currency, price]) => (
              <span key={currency}> · {formatMoney(price, currency, locale, 4)}</span>
            ))}
          </span>
        </>
      )}
      {...(aria["aria-invalid"] === undefined ? {} : { "aria-invalid": aria["aria-invalid"] })}
      {...(aria["aria-describedby"] === undefined
        ? {}
        : { "aria-describedby": aria["aria-describedby"] })}
      {...(enabled ? {} : { placeholder: t("documents.lineTextPlaceholder") })}
    />
  );
}
