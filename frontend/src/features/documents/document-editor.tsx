import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useBlocker } from "@tanstack/react-router";
import {
  Building2Icon,
  ChevronDownIcon,
  EyeIcon,
  FileCheckIcon,
  InfoIcon,
  LandmarkIcon,
  PaperclipIcon,
  PencilIcon,
  PrinterIcon,
  SlidersHorizontalIcon,
  TextIcon,
  TriangleAlertIcon,
  UserPenIcon,
  UserPlusIcon,
  UsersIcon,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode, type SyntheticEvent } from "react";
import { createPortal } from "react-dom";
import { Controller, FormProvider, useForm, useFormContext, useWatch } from "react-hook-form";

import { useI18n } from "@/components/i18n/use-i18n";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { ErrorSummary, type ErrorSummaryItem } from "@/components/ui/error-summary";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { RadioCard } from "@/components/ui/radio-cards";
import { useDebouncedValue } from "@/components/use-debounced-value";
import { useSaveShortcut } from "@/components/use-key-shortcuts";
import { useRunOnce } from "@/components/use-run-once";
import {
  customerOptionQuery,
  customerOptionsQuery,
  previewQuery,
  renderQuery,
  useDocumentAttachments,
  type PreviewRequest,
  type CustomerOption,
  type DocumentDetail,
  type DraftRequest,
  type TaxTreatment,
} from "@/features/documents/api";
import {
  accountLabel,
  accountsFor,
  offersAccountChoice,
  validAccountChoice,
} from "@/features/documents/bank-account-choice-model";
import { CustomerPicker } from "@/features/documents/customer-picker";
import {
  customerDefaults,
  documentFieldFor,
  documentSchema,
  documentSummaryItems,
  fieldId,
  customerVatHint,
  formToDraft,
  goodsHintKey,
  pricesInOtherCurrency,
  hasSupply,
  TREATMENTS,
  type DocumentFormValues,
} from "@/features/documents/document-form-model";
import { DraftAttachments, PendingAttachments } from "@/features/documents/document-attachments";
import { DocumentTextFields } from "@/features/documents/document-text-fields";
import { InfoInputs, LayoutChoice } from "@/features/documents/info-fields";
import { switchLanguage } from "@/features/documents/document-texts";
import { EInvoiceProblems } from "@/features/documents/e-invoice-card";
import {
  blockerFixes,
  knownBlockers,
  type BlockerFix,
} from "@/features/documents/issue-blockers-model";
import { LineItems } from "@/features/documents/line-items";
import { PaperPreview } from "@/components/paper-preview";
import { printPage } from "@/features/documents/print-page";
import { bankAccountsQuery, type Company } from "@/features/shared/company-api";
import { DOCUMENT_LANGUAGES } from "@/features/shared/document-languages";
import { useEditorSheets } from "@/features/shared/editor-sheets";
import { FirstOfYearHint } from "@/features/shared/first-of-year-hint";
import { FormAlert } from "@/features/shared/form-alert";
import { applyServerErrors } from "@/features/shared/server-errors";
import { textTemplatesQuery } from "@/features/shared/texts-api";
import { useErrorMessage } from "@/features/shared/use-error-message";
import { cn } from "@/lib/cn";
import { addDays, todayIso } from "@/lib/dates";
import { formatMoney, formatRelative } from "@/lib/format";
import { modifierLabel } from "@/lib/shortcuts";
import { xrechnungOnly } from "@/lib/xrechnung";
import { termsFor, type CountryProfile } from "@/features/shared/country-profile-model";
import { useUnsavedChanges } from "@/features/shared/use-unsaved-changes";
import { CurrencyOptions } from "@/features/shared/currency-options";

/** Delivery notes are drafted from their source, never as new documents (ADR 0049). */
export type EditableType = "invoice" | "quote" | "delivery_note";

const AUTOSAVE_DELAY_MS = 400;
const RELATIVE_TICK_MS = 10_000;

/** The current time, refreshed every ``interval`` ms (null: not refreshed). */
function useNow(interval: number | null): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (interval === null) return;
    const timer = window.setInterval(() => {
      setNow(Date.now());
    }, interval);
    return () => {
      window.clearInterval(timer);
    };
  }, [interval]);
  return now;
}

/** Quick choices for the payment term, in days after the document date. */
const TERMS = [0, 10, 30, 60] as const;

/** What the editor needs to edit a recurring plan's invoice instead of a document. */
export interface PlanSlot {
  /** The plan's own settings, shown above the customer. */
  readonly settings: ReactNode;
  /** Check the plan's settings on saving; false keeps the form from being sent. */
  readonly validate: () => boolean;
  readonly saveLabel: string;
  /** What is wrong with the settings, for the error summary (empty until checked). */
  readonly problems: readonly ErrorSummaryItem[];
  /** The settings changed since the last save (leaving then asks first, like the form). */
  readonly dirty: boolean;
}

interface DocumentEditorProps<Saved> {
  readonly type: EditableType;
  readonly company: Company;
  readonly defaultValues: DocumentFormValues;
  /** Existing drafts keep their customer defaults; new ones follow the chosen customer. */
  readonly isNew: boolean;
  /** Save valid changes automatically shortly after typing (existing drafts). */
  readonly autosave?: boolean;
  readonly onSave: (draft: DraftRequest) => Promise<Saved>;
  /**
   * Runs after a successful save, once the form is clean again (so navigating
   * away is not blocked); ``issue`` is true when the user chose to issue.
   */
  readonly onSaved: (saved: Saved, issue: boolean) => Promise<unknown>;
  /** Edit the invoice of a recurring plan: no dates, no issuing, no autosave. */
  readonly plan?: PlanSlot | undefined;
  /** The saved draft whose PDFs are attached (ADR 0040). */
  readonly documentId?: string | undefined;
  /** The PDFs chosen for a new draft, attached once it is saved (ADR 0040). */
  readonly pending?: PendingFiles | undefined;
  /** A place in the page header for the editor's tools, e.g. the print template (#48). */
  readonly headerTools?: HTMLElement | null | undefined;
  /** The invoice or quote a delivery note delivers: its preview counts what is left. */
  readonly sourceId?: string | undefined;
}

export interface PendingFiles {
  readonly files: readonly File[];
  readonly onChange: (files: readonly File[]) => void;
}

/**
 * Editor variant A (chosen 2026-10-11): customer, dates and lines are open, texts
 * and further details are folded away; the right side shows the document as paper.
 */
export function DocumentEditor<Saved = DocumentDetail>({
  type,
  company,
  defaultValues,
  isNew,
  autosave = false,
  onSave,
  onSaved,
  plan,
  documentId,
  pending,
  headerTools,
  sourceId,
}: DocumentEditorProps<Saved>) {
  const { t, locale } = useI18n();
  const errorMessage = useErrorMessage();
  const schema = useMemo(() => documentSchema(t, locale), [t, locale]);
  const form = useForm<DocumentFormValues>({
    resolver: zodResolver(schema),
    mode: "onTouched",
    shouldFocusError: false,
    defaultValues,
  });
  const { errors, isSubmitted, submitCount, isDirty } = form.formState;
  const [confirmIssue, setConfirmIssue] = useState(false);
  const [editing, setEditing] = useState<number | null>(() =>
    defaultValues.lines.length === 1 && defaultValues.lines[0]?.description === "" ? 0 : null,
  );
  const [pane, setPane] = useState<"form" | "preview">("form");
  const [choosingCustomer, setChoosingCustomer] = useState(false);
  const templates = useQuery(textTemplatesQuery).data ?? [];
  const values = useWatch({ control: form.control }) as DocumentFormValues;
  const tax = termsFor(company.profile, locale).tax_name;
  const attachments = useDocumentAttachments(documentId ?? null);
  const attachmentCount = pending?.files.length ?? attachments?.length ?? 0;
  // Files waiting for the first save are unsaved changes like the form's.
  const changed = isDirty || (pending?.files.length ?? 0) > 0;
  // A delivery note lists what goes out: no prices, totals, taxes or payment (ADR 0049).
  const priceless = type === "delivery_note";

  // Live totals and page: the last valid state of the form, from the server.
  // Debounced as a string: equal content must not count as a change.
  const parsed = schema.safeParse(values);
  const request = parsed.success
    ? JSON.stringify({
        type,
        ...formToDraft(parsed.data, locale),
        ...(sourceId === undefined ? {} : { source_id: sourceId }),
      } satisfies PreviewRequest)
    : null;
  const debounced = useDebouncedValue(request, 400);
  const body = debounced === null ? null : (JSON.parse(debounced) as PreviewRequest);
  const preview = useQuery(previewQuery(body));
  // A delivery note states no tax: none of the hints about it apply.
  const goodsHint = priceless ? null : goodsHintKey(preview.data?.goods_treatment, values.lines);
  // The currency the prices were typed in: the document's when opened, then the one the user
  // confirmed by closing the hint (ADR 0048).
  const [pricedIn, setPricedIn] = useState(() => form.getValues("currency"));
  const checkPrices = pricesInOtherCurrency(values.lines, values.currency, pricedIn);
  const vatHint =
    preview.data?.customer_vat_missing === true && values.customer_id !== ""
      ? customerVatHint(
          values.lines,
          company.profile.vat_system,
          preview.data.treatment,
          preview.data.goods_treatment,
        )
      : null;
  const eInvoiceProblems = preview.data?.e_invoice_problems ?? [];
  // German customers only: what the XRechnung lacks beyond the e-invoice in the PDF.
  const xrechnungProblems = xrechnungOnly(preview.data?.xrechnung_problems ?? [], eInvoiceProblems);
  const page = useQuery(renderQuery(body));
  const amounts = preview.data?.line_amounts ?? [];

  // A chosen account gives way to the default when the currency changes or it is gone.
  const bankAccounts = useQuery(bankAccountsQuery).data;
  useEffect(() => {
    // A delivery note is paid to no account.
    if (priceless) return;
    const valid = validAccountChoice(values.bank_account_id, bankAccounts, values.currency);
    if (valid !== values.bank_account_id) {
      form.setValue("bank_account_id", valid, { shouldDirty: true });
    }
  }, [bankAccounts, values.bank_account_id, values.currency, form, priceless]);

  // What is missing (a customer, a bank account, a tax ID) is filled in on top of the
  // editor, never by leaving it: "never a dead end" (chosen 2026-10-23).
  const client = useQueryClient();
  const sheets = useEditorSheets();
  const [sheetOpen, setSheetOpen] = useState(false);
  const offerSheets = sheets !== null && plan === undefined;
  const anyCustomer = useQuery({ ...customerOptionsQuery(""), enabled: isNew && offerSheets });
  const noCustomers =
    isNew && offerSheets && values.customer_id === "" && anyCustomer.data?.items.length === 0;
  const blockers =
    type === "invoice" && plan === undefined
      ? knownBlockers(preview.data?.issue_blockers ?? [])
      : [];
  const blockersRef = useRef<HTMLDivElement>(null);
  /** The editor's own ⌘↵ rests while a sheet is open; the page reloads after it. */
  const withSheet = async <R,>(open: () => Promise<R>): Promise<R> => {
    setSheetOpen(true);
    try {
      return await open();
    } finally {
      setSheetOpen(false);
      void client.invalidateQueries({ queryKey: ["documents", "preview"] });
      void client.invalidateQueries({ queryKey: ["documents", "render"] });
    }
  };

  // Leaving with unsaved changes asks first (also on reload or closing the tab).
  // formState is only refreshed on the next render, so a navigation right after
  // saving (e.g. to the new draft's page) must not see the old "dirty" state.
  const justSaved = useRef(false);
  const unsaved = () =>
    (form.formState.isDirty || plan?.dirty === true || (pending?.files.length ?? 0) > 0) &&
    !justSaved.current;
  useBlocker({
    shouldBlockFn: () => unsaved() && !window.confirm(t("documents.leaveConfirm")),
    enableBeforeUnload: unsaved,
  });
  // Closing the program for an update asks about them as well (ADR 0031).
  useUnsavedChanges(changed || plan?.dirty === true);

  // The autosave in flight, if any: a manual save waits for it, so the older
  // content can never arrive at the server after the newer one.
  const autosaving = useRef<Promise<unknown> | null>(null);

  // What is being saved, from the click until saving, attaching and issuing are done. Not the
  // form's isSubmitting: resetting the form after the save clears it while the files and the
  // issuing still follow, and a second click then would create another document.
  const once = useRunOnce();
  const [intent, setIntent] = useState<"save" | "issue">("save");
  const busy = once.busy ? intent : null;
  const submit = (next: "save" | "issue") => (event?: SyntheticEvent) => {
    event?.preventDefault();
    void once.run(() => {
      setIntent(next);
      return save(next);
    });
  };
  const save = (intent: "save" | "issue") => {
    // The plan's settings are checked together with the form, so all errors show at once.
    const planValid = plan === undefined || plan.validate();
    return form.handleSubmit(async (submitted) => {
      if (!planValid) return;
      try {
        await autosaving.current?.catch(() => undefined);
        const saved = await onSave(formToDraft(submitted, locale));
        form.reset(submitted);
        justSaved.current = true;
        try {
          await onSaved(saved, intent === "issue");
        } finally {
          justSaved.current = false;
        }
      } catch (caught) {
        if (!applyServerErrors(caught, form.setError, t, documentFieldFor)) {
          form.setError("root", { type: "server", message: errorMessage(caught) ?? "" });
        }
      }
    })();
  };
  // Like the buttons: a second save while the first runs would create another draft.
  useSaveShortcut(
    () => {
      submit("save")();
    },
    !sheetOpen && busy === null,
  );

  // Existing drafts save themselves once the form has been valid and unchanged
  // for a moment (principles.md 4.4). Edits made while saving stay unsaved.
  const [autosaved, setAutosaved] = useState<{
    readonly status: "idle" | "saving" | "saved" | "failed";
    readonly at: number | null;
  }>({ status: "idle", at: null });
  useEffect(() => {
    if (!autosave || !isDirty || busy !== null || request === null || debounced !== request) return;
    const timer = window.setTimeout(() => {
      if (autosaving.current !== null) return;
      const snapshot = structuredClone(form.getValues());
      const checked = schema.safeParse(snapshot);
      if (!checked.success) return;
      setAutosaved((current) => ({ ...current, status: "saving" }));
      autosaving.current = onSave(formToDraft(checked.data, locale))
        .then(
          () => {
            form.reset(snapshot, { keepValues: true });
            setAutosaved({ status: "saved", at: Date.now() });
          },
          () => {
            setAutosaved((current) => ({ ...current, status: "failed" }));
          },
        )
        .finally(() => {
          autosaving.current = null;
        });
    }, AUTOSAVE_DELAY_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [autosave, isDirty, busy, request, debounced, form, schema, onSave, locale]);
  const now = useNow(autosaved.at === null ? null : RELATIVE_TICK_MS);

  const chooseCustomer = (customer: CustomerOption) => {
    if (!isNew) return;
    const defaults = customerDefaults(customer, company, locale);
    const texts = switchLanguage(
      form.getValues(),
      templates,
      type,
      form.getValues("language"),
      defaults.language,
    );
    const options = { shouldDirty: true } as const;
    form.setValue("currency", defaults.currency, options);
    form.setValue("language", defaults.language, options);
    form.setValue("discount_value", defaults.discount_value, options);
    form.setValue("intro_text", texts.intro_text, options);
    form.setValue("payment_text", texts.payment_text, options);
    form.setValue("closing_text", texts.closing_text, options);
  };

  const createCustomer = async (name: string) => {
    if (sheets === null) return;
    const customer = await withSheet(() => sheets.createCustomer(name));
    if (customer === null) return;
    client.setQueryData(customerOptionQuery(customer.id).queryKey, customer);
    void client.invalidateQueries({ queryKey: ["customers", "options"] });
    chooseCustomer(customer);
    form.setValue("customer_id", customer.id, { shouldDirty: true, shouldValidate: true });
    setChoosingCustomer(false);
  };

  const fix = (kind: BlockerFix) => {
    if (sheets === null) return;
    void withSheet(() =>
      kind === "bank_account"
        ? sheets.addBankAccount(values.currency)
        : kind === "company"
          ? sheets.editCompanyTaxIds()
          : sheets.editCustomer(values.customer_id),
    );
  };

  const summary = [...(plan?.problems ?? []), ...documentSummaryItems(errors, values.lines, t)];
  const issueLabel =
    type === "quote"
      ? t("documents.send")
      : priceless
        ? t("documents.deliveryNoteIssue")
        : t("documents.issue");
  const title = t(`documentType.${type}`);

  return (
    <FormProvider {...form}>
      {/* The print template sits in the page header, level with the title (#48). */}
      {headerTools === null || headerTools === undefined
        ? null
        : createPortal(<LayoutChoice />, headerTools)}
      <form
        className="flex flex-col gap-6"
        onSubmit={(event) => {
          submit("save")(event);
        }}
        noValidate
      >
        {isSubmitted ? (
          <ErrorSummary
            title={t("validation.summary", { count: summary.length })}
            items={summary}
            submitCount={submitCount}
          />
        ) : null}
        <FormAlert message={errors.root?.message ?? null} />
        {noCustomers ? (
          <div className="flex flex-col gap-3 rounded-lg border bg-accent/40 p-4 text-sm sm:flex-row sm:items-center">
            <UsersIcon
              className="hidden size-5 shrink-0 text-muted-foreground sm:block"
              aria-hidden="true"
            />
            <p className="flex-1">
              <span className="font-medium">{t("documents.noCustomersTitle")}</span>{" "}
              {t("documents.noCustomersHint")}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                onClick={() => {
                  void createCustomer("");
                }}
              >
                <UserPlusIcon aria-hidden="true" />
                {t("documents.createCustomer")}
              </Button>
              <Button asChild size="sm" variant="ghost">
                <Link to="/customers/import">{t("documents.importCustomers")}</Link>
              </Button>
            </div>
          </div>
        ) : null}
        {blockers.length > 0 ? (
          <div
            ref={blockersRef}
            tabIndex={-1}
            role="region"
            aria-labelledby="blockers-title"
            className="flex flex-col gap-3 rounded-lg border border-warning/40 bg-warning/10 p-4 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <div className="flex items-start gap-2">
              <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <div className="flex flex-col gap-1">
                <p id="blockers-title" className="font-medium">
                  {t("documents.blockersTitle")}
                </p>
                <ul className="list-disc pl-5">
                  {blockers.map((code) => (
                    <li key={code}>{t(`blocker.${code}`, { currency: values.currency })}</li>
                  ))}
                </ul>
                <p className="text-muted-foreground">{t("documents.blockersHint")}</p>
              </div>
            </div>
            {offerSheets ? (
              <div className="flex flex-wrap gap-2 sm:pl-6">
                {blockerFixes(blockers).map((kind) => (
                  <Button
                    key={kind}
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      fix(kind);
                    }}
                  >
                    {kind === "bank_account" ? (
                      <LandmarkIcon aria-hidden="true" />
                    ) : kind === "company" ? (
                      <Building2Icon aria-hidden="true" />
                    ) : (
                      <UserPenIcon aria-hidden="true" />
                    )}
                    {t(`blocker.fix.${kind}`, { currency: values.currency })}
                  </Button>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}

        {/* Phones and narrow windows switch between editing and the paper. */}
        <div
          role="group"
          aria-label={t("documents.paneSwitch")}
          className="inline-flex w-fit gap-0.5 rounded-lg bg-muted p-1 xl:hidden"
        >
          {(["form", "preview"] as const).map((value) => (
            <Button
              key={value}
              type="button"
              size="sm"
              variant="ghost"
              aria-pressed={pane === value}
              className={cn(pane === value && "bg-card shadow-xs hover:bg-card")}
              onClick={() => {
                setPane(value);
              }}
            >
              {value === "form" ? (
                <PencilIcon aria-hidden="true" />
              ) : (
                <EyeIcon aria-hidden="true" />
              )}
              {value === "form" ? t("documents.editPane") : t("documents.previewPane")}
            </Button>
          ))}
        </div>

        <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
          <div
            className={cn(
              "@container flex min-w-0 flex-col gap-6",
              pane === "preview" && "hidden xl:flex",
            )}
          >
            {plan?.settings}
            <Card aria-labelledby="customer-title">
              <div className="flex items-center justify-between gap-2">
                <CardTitle id="customer-title" className="text-base">
                  {t("documents.customer")}
                </CardTitle>
                {/* A delivery note goes to the customer of its source. */}
                {values.customer_id === "" || choosingCustomer || priceless ? null : (
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      setChoosingCustomer(true);
                      requestAnimationFrame(() => {
                        document.getElementById(fieldId("customer_id"))?.focus();
                      });
                    }}
                  >
                    {t("documents.changeCustomer")}
                  </Button>
                )}
              </div>
              {values.customer_id === "" || choosingCustomer || errors.customer_id !== undefined ? (
                <Controller
                  control={form.control}
                  name="customer_id"
                  render={({ field }) => (
                    <Field
                      label={t("documents.customerSearch")}
                      error={errors.customer_id?.message}
                    >
                      <CustomerPicker
                        id={fieldId("customer_id")}
                        value={field.value}
                        onCreate={
                          offerSheets
                            ? (name) => {
                                void createCustomer(name);
                              }
                            : undefined
                        }
                        onChange={(customer) => {
                          chooseCustomer(customer);
                          field.onChange(customer.id);
                          setChoosingCustomer(false);
                        }}
                      />
                    </Field>
                  )}
                />
              ) : (
                <CustomerCard customerId={values.customer_id} />
              )}
              <div aria-live="polite" className="flex flex-col gap-3 empty:hidden">
                {vatHint === null ? null : (
                  <p
                    className={cn(
                      "flex items-start gap-2 rounded-md px-3 py-2 text-sm",
                      // EU countries charge domestic VAT without the number; CH/LI only
                      // miss the notice.
                      company.profile.vat_system === "eu"
                        ? "bg-status-overdue-bg text-status-overdue-fg"
                        : "bg-accent text-accent-foreground",
                    )}
                  >
                    <InfoIcon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                    <span>
                      {t("documents.customerVatMissing", {
                        withNumber: t(`treatment.${vatHint.withNumber}`),
                        treatment: t(`treatment.${vatHint.without}`),
                      })}{" "}
                      <Link
                        to="/customers/$customerId"
                        params={{ customerId: values.customer_id }}
                        className="font-medium underline underline-offset-4"
                      >
                        {t("documents.addCustomerVat")}
                      </Link>
                    </span>
                  </p>
                )}
                {!priceless &&
                preview.data?.treatment === "reverse_charge" &&
                hasSupply(values.lines, "service") ? (
                  <p className="flex items-start gap-2 rounded-md bg-accent px-3 py-2 text-sm text-accent-foreground">
                    <InfoIcon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                    {t("documents.reverseChargeHint", { tax })}
                  </p>
                ) : null}
                {goodsHint === null ? null : (
                  <p className="flex items-start gap-2 rounded-md bg-accent px-3 py-2 text-sm text-accent-foreground">
                    <InfoIcon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                    {t(goodsHint)}
                  </p>
                )}
              </div>
            </Card>

            <Card aria-labelledby="dates-title">
              <CardTitle id="dates-title" className="text-base">
                {t("documents.sectionDates")}
              </CardTitle>
              {plan === undefined ? (
                <div className="grid gap-4 @md:grid-cols-2">
                  <Field
                    label={priceless ? t("documents.deliveryDate") : t("documents.issueDate")}
                    description={t("documents.issueDateHint")}
                    error={errors.issue_date?.message}
                    optionalLabel={t("common.optional")}
                  >
                    <Input
                      id={fieldId("issue_date")}
                      type="date"
                      {...form.register("issue_date")}
                    />
                  </Field>
                  {priceless ? null : (
                    <div className="flex flex-col gap-2">
                      <Field
                        label={
                          type === "quote" ? t("documents.validUntil") : t("documents.dueDate")
                        }
                        description={
                          type === "quote"
                            ? t("documents.validUntilHint")
                            : t("documents.dueDateHint")
                        }
                        error={errors.due_date?.message}
                        optionalLabel={t("common.optional")}
                      >
                        <Input
                          id={fieldId("due_date")}
                          type="date"
                          {...form.register("due_date")}
                        />
                      </Field>
                      {type === "invoice" ? (
                        <div
                          role="group"
                          aria-label={t("documents.payWithin")}
                          className="flex flex-wrap gap-1.5"
                        >
                          {TERMS.map((days) => {
                            const start = values.issue_date === "" ? todayIso() : values.issue_date;
                            const due = addDays(start, days);
                            return (
                              <Button
                                key={days}
                                type="button"
                                size="sm"
                                variant="outline"
                                className="rounded-full"
                                aria-pressed={values.due_date === due}
                                onClick={() => {
                                  form.setValue("due_date", due, {
                                    shouldDirty: true,
                                    shouldValidate: true,
                                  });
                                }}
                              >
                                {days === 0
                                  ? t("documents.dueNow")
                                  : t("documents.dueInDays", { days })}
                              </Button>
                            );
                          })}
                        </div>
                      ) : null}
                    </div>
                  )}
                </div>
              ) : null}
              <InfoInputs plan={plan !== undefined} eInvoice={type === "invoice"} />
              {priceless ? null : <BankAccountChoice />}
            </Card>

            <Card aria-labelledby="lines-title">
              <div className="flex items-baseline justify-between gap-2">
                <CardTitle id="lines-title" className="text-base">
                  {t("documents.sectionLines")}
                </CardTitle>
                {preview.data === undefined || priceless ? null : (
                  <p className="text-sm text-muted-foreground tabular-nums">
                    {t("documents.netTotal", {
                      amount: formatMoney(
                        preview.data.totals.net,
                        preview.data.totals.currency,
                        locale,
                      ),
                    })}
                  </p>
                )}
              </div>
              <LineItems
                amounts={amounts}
                percents={preview.data?.rates}
                profile={company.profile}
                goodsTreatment={
                  preview.data?.goods_treatment === preview.data?.treatment
                    ? null
                    : preview.data?.goods_treatment
                }
                editing={editing}
                onEditingChange={setEditing}
                offersOptions={type === "quote"}
                priceless={priceless}
              />
            </Card>

            <Card className="gap-0 py-2 md:py-2">
              <Fold
                icon={<SlidersHorizontalIcon aria-hidden="true" />}
                title={t("documents.sectionMore")}
                hint={
                  plan !== undefined
                    ? t("recurring.moreHint")
                    : priceless
                      ? t("documents.sectionMoreHintDeliveryNote")
                      : t("documents.sectionMoreHint")
                }
                forceOpen={
                  errors.subject !== undefined ||
                  errors.discount_value !== undefined ||
                  errors.override_reason !== undefined
                }
              >
                <MoreFields
                  priceless={priceless}
                  tax={tax}
                  autoTreatment={preview.data?.treatment}
                  plan={plan !== undefined}
                  priceCheck={
                    checkPrices
                      ? {
                          from: pricedIn,
                          onChecked: () => {
                            setPricedIn(values.currency);
                          },
                        }
                      : null
                  }
                  rate={
                    // A plan converts at the rate of each invoice's month: it keeps none.
                    type === "invoice" && plan === undefined
                      ? {
                          profile: company.profile,
                          hasVat: Number(preview.data?.totals.tax ?? "0") !== 0,
                          converted: preview.data?.converted_vat ?? null,
                        }
                      : null
                  }
                />
              </Fold>
              <Fold
                icon={<TextIcon aria-hidden="true" />}
                title={t("documents.sectionTexts")}
                hint={t("documents.sectionTextsHint")}
                forceOpen={
                  errors.intro_text !== undefined ||
                  errors.payment_text !== undefined ||
                  errors.closing_text !== undefined
                }
              >
                <DocumentTextFields type={type} notice={preview.data?.notice} />
              </Fold>
              {documentId === undefined && pending === undefined ? null : (
                <Fold
                  icon={<PaperclipIcon aria-hidden="true" />}
                  title={t("documents.attachmentsTitle")}
                  hint={
                    attachmentCount === 0
                      ? t("documents.draftAttachmentsHint")
                      : t("documents.attachmentsCount", { count: attachmentCount })
                  }
                  forceOpen={false}
                >
                  {documentId === undefined ? (
                    pending === undefined ? null : (
                      <PendingAttachments
                        files={pending.files}
                        onChange={pending.onChange}
                        locked={busy !== null}
                      />
                    )
                  ) : (
                    <DraftAttachments documentId={documentId} />
                  )}
                </Fold>
              )}
            </Card>
          </div>

          {/* On wide screens the paper keeps its first page in view; further pages
              (e.g. the Swiss payment part) scroll inside the pane. */}
          <aside
            aria-label={t("documents.previewPane")}
            // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrolling region must be reachable by keyboard (WCAG 2.1.1, axe scrollable-region-focusable)
            tabIndex={0}
            className={cn(
              "min-w-0 rounded-md xl:sticky xl:top-[calc(var(--topbar-height)+1.5rem)] xl:max-h-[calc(100dvh-var(--topbar-height)-7rem)] xl:overflow-y-auto xl:overscroll-contain",
              pane === "form" && "hidden xl:block",
            )}
          >
            <PaperPreview
              html={page.data}
              title={t("documents.previewTitle", { title })}
              busy={page.isFetching}
              placeholder={
                body === null && page.data === undefined ? t("documents.previewEmpty") : undefined
              }
              onLineClick={(index) => {
                setEditing(index);
                setPane("form");
                requestAnimationFrame(() => {
                  document.getElementById(fieldId(`lines.${String(index)}.description`))?.focus();
                });
              }}
            />
          </aside>
        </div>

        {/* Like FormFooter: sticky on larger screens, at the end of the form on phones. */}
        <div className="z-10 -mx-4 flex flex-wrap items-center justify-end gap-3 border-t bg-background/95 px-4 py-3 backdrop-blur md:sticky md:bottom-0 md:-mx-8 md:px-8">
          <p
            className={cn(
              "mr-auto text-sm",
              autosaved.status === "failed" ? "text-destructive" : "text-muted-foreground",
            )}
          >
            {/* Only changes of the state are announced, not the ticking time. */}
            <span aria-live="polite">
              {busy !== null || autosaved.status === "saving"
                ? t("common.saving")
                : autosaved.status === "failed"
                  ? t("documents.autosaveFailed")
                  : changed
                    ? t("common.unsavedChanges")
                    : autosaved.at === null
                      ? ""
                      : t("common.saved")}
            </span>
            {!isDirty && autosaved.status === "saved" && autosaved.at !== null ? (
              <span aria-hidden="true">
                {" "}
                {/* The clock ticks slowly: never show a time in the future. */}
                {formatRelative(
                  new Date(autosaved.at),
                  new Date(Math.max(now, autosaved.at)),
                  locale,
                )}
              </span>
            ) : null}
          </p>
          {preview.data === undefined || priceless ? null : (
            // The total stays in view while editing long documents.
            <p className="text-right text-sm leading-tight">
              <span className="block text-xs text-muted-foreground">{t("documents.total")}</span>
              <span className="text-lg font-semibold tabular-nums">
                {formatMoney(preview.data.totals.total, preview.data.totals.currency, locale)}
              </span>
            </p>
          )}
          <Button
            type="button"
            variant="ghost"
            disabled={page.data === undefined}
            onClick={() => (page.data === undefined ? undefined : printPage(page.data))}
          >
            <PrinterIcon aria-hidden="true" />
            {t("documents.print")}
          </Button>
          <Button
            type="submit"
            variant={plan === undefined ? "outline" : "default"}
            disabled={busy !== null}
            busy={busy === "save"}
          >
            {plan?.saveLabel ?? t("common.save")}
            <span className="sr-only">{` (${modifierLabel(navigator.platform)} Enter)`}</span>
          </Button>
          {plan === undefined ? (
            <Button
              type="button"
              disabled={busy !== null}
              busy={busy === "issue"}
              onClick={() => {
                // Missing details first: issuing would only fail on them.
                if (blockers.length > 0) {
                  blockersRef.current?.scrollIntoView({ block: "center" });
                  blockersRef.current?.focus({ preventScroll: true });
                  return;
                }
                setConfirmIssue(true);
              }}
            >
              <FileCheckIcon aria-hidden="true" />
              {issueLabel}
            </Button>
          ) : null}
        </div>
      </form>

      <AlertDialog open={confirmIssue} onOpenChange={setConfirmIssue}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {type === "quote"
                ? t("documents.sendTitle")
                : priceless
                  ? t("documents.deliveryNoteIssueTitle")
                  : t("documents.issueTitle")}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {type === "quote"
                ? t("documents.sendDescription")
                : priceless
                  ? t("documents.deliveryNoteIssueDescription")
                  : t("documents.issueDescription")}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <FirstOfYearHint kind={type} on={values.issue_date} />
          {eInvoiceProblems.length > 0 ? (
            <div className="rounded-md border border-warning/40 bg-warning/10 p-3 text-sm">
              <EInvoiceProblems label={t("eInvoice.issueWarning")} problems={eInvoiceProblems} />
            </div>
          ) : null}
          {xrechnungProblems.length > 0 ? (
            <div className="rounded-md border border-warning/40 bg-warning/10 p-3 text-sm">
              <EInvoiceProblems
                label={t("eInvoice.issueXRechnungWarning")}
                problems={xrechnungProblems}
              />
            </div>
          ) : null}
          <AlertDialogFooter>
            <AlertDialogCancel>{t("common.cancel")}</AlertDialogCancel>
            <AlertDialogAction
              disabled={busy !== null}
              onClick={() => {
                submit("issue")();
              }}
            >
              {issueLabel}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </FormProvider>
  );
}

/** The chosen customer as it will be addressed. */
function CustomerCard({ customerId }: { readonly customerId: string }) {
  const { t } = useI18n();
  const customer = useQuery({ ...customerOptionQuery(customerId), enabled: customerId !== "" });
  const data = customer.data;
  if (customerId === "" || data === undefined) return null;
  const address = data.address;
  const initials = data.display_name
    .split(/\s+/)
    .map((word) => word.charAt(0))
    .slice(0, 2)
    .join("");
  return (
    <div className="flex items-start gap-3 rounded-lg bg-muted/60 p-3">
      <span
        aria-hidden="true"
        className="grid size-10 shrink-0 place-items-center rounded-full bg-accent text-sm font-semibold text-accent-foreground"
      >
        {initials}
      </span>
      <div className="flex min-w-0 flex-col text-sm">
        <span className="font-medium">{data.display_name}</span>
        <span className="text-muted-foreground">
          {[
            `${address.street} ${address.house_number}`.trim(),
            `${address.postal_code} ${address.city}`,
          ]
            .filter((part) => part !== "")
            .join(", ")}
          {` · ${address.country}`}
        </span>
        <span className="text-muted-foreground">
          {t("documents.customerNumber", { number: data.number })}
          {data.vat_number === null ? "" : ` · ${data.vat_number}`}
        </span>
      </div>
    </div>
  );
}

interface FoldProps {
  readonly icon: ReactNode;
  readonly title: string;
  readonly hint: string;
  /** Opens the section, e.g. when it contains an error. */
  readonly forceOpen: boolean;
  readonly children: ReactNode;
}

/** A section that is closed by default, so the editor stays calm. */
function Fold({ icon, title, hint, forceOpen, children }: FoldProps) {
  const [open, setOpen] = useState(false);
  const shown = open || forceOpen;
  return (
    <details
      open={shown}
      className="group border-b last:border-b-0"
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
    >
      <summary className="flex min-h-12 cursor-pointer list-none items-center gap-3 py-3 [&_svg]:size-4 [&::-webkit-details-marker]:hidden">
        <span className="text-muted-foreground">{icon}</span>
        <span className="flex min-w-0 flex-col @md:flex-row @md:items-baseline @md:gap-2">
          <span className="font-semibold">{title}</span>
          <span className="truncate text-sm text-muted-foreground">{hint}</span>
        </span>
        <ChevronDownIcon
          className="ml-auto text-muted-foreground transition-transform group-open:rotate-180"
          aria-hidden="true"
        />
      </summary>
      <div className="pb-5">{children}</div>
    </details>
  );
}

interface RateContext {
  readonly profile: CountryProfile;
  readonly hasVat: boolean;
  readonly converted: DocumentDetail["converted_vat"];
}

/**
 * The rate converting the VAT of an invoice in a foreign currency to the country's currency
 * (ADR 0048, variant 2A): only for such an invoice with VAT. Germany and Austria ask for it;
 * Swiss and Liechtenstein companies may state it, behind a fold.
 */
function VatRateFields({
  tax,
  currency,
  profile,
  hasVat,
  converted,
}: RateContext & { readonly tax: string; readonly currency: string }) {
  const { t, locale } = useI18n();
  const { register, formState } = useFormContext<DocumentFormValues>();
  const errors = formState.errors;
  const home = profile.default_currency;
  if (currency === home || !hasVat) return null;
  const rules = profile.vat_conversion;
  const [one, other] = rules.quote === "home_per_foreign" ? [currency, home] : [home, currency];
  const fields = (
    <div className="grid gap-4 @md:grid-cols-3">
      <Field
        label={t("documents.vatRate", { one, other })}
        error={errors.vat_rate?.message}
        optionalLabel={rules.required ? undefined : t("common.optional")}
      >
        <Input
          id={fieldId("vat_rate")}
          inputMode="decimal"
          className="text-right tabular-nums"
          {...register("vat_rate")}
        />
      </Field>
      <Field label={t("documents.vatRateSource")} error={errors.vat_rate_source?.message}>
        <NativeSelect id={fieldId("vat_rate_source")} {...register("vat_rate_source")}>
          {rules.sources.map((source) => (
            <option key={source} value={source}>
              {t(`documents.rateSource.${source}`)}
            </option>
          ))}
        </NativeSelect>
      </Field>
      <Field label={t("documents.vatRateDate")} error={errors.vat_rate_date?.message}>
        <Input id={fieldId("vat_rate_date")} type="date" {...register("vat_rate_date")} />
      </Field>
      {converted === null ? null : (
        <p className="text-sm text-muted-foreground @md:col-span-3" aria-live="polite">
          {t("documents.vatConverted", {
            tax,
            amount: formatMoney(converted.total, converted.currency, locale),
          })}
        </p>
      )}
    </div>
  );
  return rules.required ? (
    <fieldset className="flex flex-col gap-2 @md:col-span-2">
      <legend className="text-sm font-medium">{t("documents.vatRateTitle", { tax, home })}</legend>
      <p className="text-sm text-muted-foreground">{t("documents.vatRateHint", { tax, home })}</p>
      {fields}
    </fieldset>
  ) : (
    <details className="flex flex-col gap-2 @md:col-span-2" open={converted !== null}>
      <summary className="cursor-pointer text-sm font-medium">
        {t("documents.vatRateOptional", { tax, home })}
      </summary>
      <div className="mt-2">{fields}</div>
    </details>
  );
}

interface MoreFieldsProps {
  /** A delivery note: subject and language only (ADR 0049). */
  readonly priceless: boolean;
  readonly tax: string;
  /** A recurring plan: the plan fills the service period, the treatment is automatic. */
  readonly plan: boolean;
  /** The treatment the server determined, shown on the "automatic" option. */
  readonly autoTreatment: TaxTreatment | undefined;
  /** What the rate of VAT in a foreign currency needs (ADR 0048); null where none applies. */
  readonly rate: RateContext | null;
  /** The currency changed while positions have prices: they are to be checked. */
  readonly priceCheck: { readonly from: string; readonly onChecked: () => void } | null;
}

/**
 * The account the document is paid to, offered only when its currency has several
 * (the default preselected as ""). The paper preview follows the choice.
 */
function BankAccountChoice({ className }: { readonly className?: string }) {
  const { t } = useI18n();
  const { register, formState, control } = useFormContext<DocumentFormValues>();
  const currency = useWatch({ control, name: "currency" });
  const accounts = useQuery(bankAccountsQuery).data ?? [];
  if (!offersAccountChoice(accounts, currency)) return null;
  return (
    <Field
      className={className}
      label={t("documents.bankAccount")}
      description={t("documents.bankAccountHint")}
      error={formState.errors.bank_account_id?.message}
    >
      <NativeSelect id={fieldId("bank_account_id")} {...register("bank_account_id")}>
        {accountsFor(accounts, currency).map((account) => (
          <option key={account.id} value={account.is_default ? "" : account.id}>
            {accountLabel(account, t)}
          </option>
        ))}
      </NativeSelect>
    </Field>
  );
}

/** Subject, currency, language, prices, discount, tax treatment. */
function MoreFields({ priceless, tax, autoTreatment, plan, rate, priceCheck }: MoreFieldsProps) {
  const { t } = useI18n();
  const { register, formState, control } = useFormContext<DocumentFormValues>();
  const errors = formState.errors;
  const treatment = useWatch({ control, name: "treatment" });
  const discountKind = useWatch({ control, name: "discount_kind" });
  const currency = useWatch({ control, name: "currency" });
  return (
    <div className="grid gap-4 @md:grid-cols-2">
      <Field
        className="@md:col-span-2"
        label={t("documents.subject")}
        description={t("documents.subjectHint")}
        error={errors.subject?.message}
        optionalLabel={t("common.optional")}
      >
        <Input id={fieldId("subject")} {...register("subject")} />
      </Field>
      <div className="grid grid-cols-2 gap-4">
        {priceless ? null : (
          <Field label={t("documents.currency")} error={errors.currency?.message}>
            <NativeSelect id={fieldId("currency")} {...register("currency")}>
              <CurrencyOptions kept={formState.defaultValues?.currency ?? null} />
            </NativeSelect>
          </Field>
        )}
        <Field label={t("documents.language")} error={errors.language?.message}>
          <NativeSelect id={fieldId("language")} {...register("language")}>
            {DOCUMENT_LANGUAGES.map((language) => (
              <option key={language} value={language}>
                {t(`language.${language}`)}
              </option>
            ))}
          </NativeSelect>
        </Field>
      </div>
      {priceCheck === null ? null : (
        <div
          role="status"
          className="flex items-start gap-2 rounded-md bg-status-overdue-bg px-3 py-2 text-sm text-status-overdue-fg @md:col-span-2"
        >
          <InfoIcon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <span className="flex-1">
            {t("documents.checkPrices", { from: priceCheck.from, to: currency })}
          </span>
          <Button type="button" variant="ghost" size="sm" onClick={priceCheck.onChecked}>
            {t("documents.pricesChecked")}
          </Button>
        </div>
      )}
      {rate === null ? null : <VatRateFields tax={tax} currency={currency} {...rate} />}
      {priceless ? null : (
        <>
          <fieldset className="flex flex-col gap-1.5 @md:col-span-2">
            <legend className="mb-1.5 text-sm font-medium">{t("documents.priceMode")}</legend>
            <div className="grid grid-cols-2 gap-2 @md:max-w-md">
              <RadioCard
                id="price_mode-net"
                value="net"
                label={t("documents.priceModeNet", { tax })}
                {...register("price_mode")}
              />
              <RadioCard
                id="price_mode-gross"
                value="gross"
                label={t("documents.priceModeGross", { tax })}
                {...register("price_mode")}
              />
            </div>
          </fieldset>
          <Field label={t("documents.discountKind")}>
            <NativeSelect id={fieldId("discount_kind")} {...register("discount_kind")}>
              <option value="percent">{t("documents.discountPercent")}</option>
              <option value="amount">{t("documents.discountAmount", { currency })}</option>
            </NativeSelect>
          </Field>
          <Field
            label={
              discountKind === "percent"
                ? t("documents.discountValuePercent")
                : t("documents.discountValueAmount", { currency })
            }
            error={errors.discount_value?.message}
            optionalLabel={t("common.optional")}
          >
            <Input
              id={fieldId("discount_value")}
              inputMode="decimal"
              className="text-right tabular-nums"
              {...register("discount_value")}
            />
          </Field>
          {plan ? null : (
            <>
              <Field
                label={t("documents.treatment")}
                description={t("documents.treatmentHint")}
                error={errors.treatment?.message}
              >
                <NativeSelect id={fieldId("treatment")} {...register("treatment")}>
                  <option value="">
                    {autoTreatment === undefined || treatment !== ""
                      ? t("documents.treatmentAuto")
                      : t("documents.treatmentAutoWith", {
                          treatment: t(`treatment.${autoTreatment}`),
                        })}
                  </option>
                  {TREATMENTS.map((option) => (
                    <option key={option} value={option}>
                      {t(`treatment.${option}`)}
                    </option>
                  ))}
                </NativeSelect>
              </Field>
              {treatment === "" ? null : (
                <Field
                  label={t("documents.overrideReason")}
                  description={t("documents.overrideReasonHint")}
                  error={errors.override_reason?.message}
                >
                  <Input id={fieldId("override_reason")} {...register("override_reason")} />
                </Field>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
