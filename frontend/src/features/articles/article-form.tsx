import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { PlusIcon } from "lucide-react";
import { Controller, useForm, useWatch } from "react-hook-form";

import { useI18n } from "@/components/i18n/use-i18n";
import { ErrorSummary } from "@/components/ui/error-summary";
import { Field } from "@/components/ui/field";
import { Fieldset } from "@/components/ui/fieldset";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { useSaveShortcut } from "@/components/use-key-shortcuts";
import { useSubmitOnce } from "@/components/use-run-once";
import {
  ARTICLE_FIELD_ORDER,
  articleFieldFor,
  type ArticleFormValues,
  addablePrices,
  articleSchema,
  priceCurrencies,
  shownPrices,
  SUPPLIES,
} from "@/features/articles/article-form-model";
import { currenciesQuery } from "@/features/shared/currencies-api";
import { FormAlert } from "@/features/shared/form-alert";
import { summaryItems } from "@/features/shared/form-errors";
import { FormFooter } from "@/features/shared/form-footer";
import { companyQuery } from "@/features/shared/company-api";
import { UnitSelect } from "@/features/shared/unit-select";
import { unitsQuery } from "@/features/shared/units-api";
import { applyServerErrors } from "@/features/shared/server-errors";
import { percentsOn } from "@/features/shared/tax-rate-model";
import { TaxRateSelect } from "@/features/shared/tax-rate-select";
import { taxRatesQuery } from "@/features/shared/tax-rates-api";
import { useErrorMessage } from "@/features/shared/use-error-message";
import { todayIso } from "@/lib/dates";

interface ArticleFormProps {
  readonly defaultValues: ArticleFormValues;
  readonly onSubmit: (values: ArticleFormValues) => Promise<unknown>;
}

export function ArticleForm({ defaultValues, onSubmit }: ArticleFormProps) {
  const { t, locale } = useI18n();
  const errorMessage = useErrorMessage();
  const units = useQuery(unitsQuery);
  const company = useQuery(companyQuery).data;
  const profile = company?.profile;
  const rates = useQuery(taxRatesQuery).data;
  const listed = useQuery(currenciesQuery).data ?? [];
  const form = useForm<ArticleFormValues>({
    resolver: zodResolver(articleSchema(t, locale)),
    mode: "onTouched",
    shouldFocusError: false,
    defaultValues,
  });
  const { errors, isSubmitted, submitCount, isDirty } = form.formState;
  const error = (name: Exclude<keyof ArticleFormValues, "prices">) => errors[name]?.message;
  const prices = useWatch({ control: form.control, name: "prices" });
  const currencies = priceCurrencies(listed, company?.default_currency);
  const addable = addablePrices(prices, currencies);

  const submit = form.handleSubmit(async (values) => {
    try {
      await onSubmit(values);
      form.reset(values);
    } catch (caught) {
      if (!applyServerErrors(caught, form.setError, t, articleFieldFor)) {
        form.setError("root", { type: "server", message: errorMessage(caught) ?? "" });
      }
    }
  });
  const once = useSubmitOnce(submit);
  useSaveShortcut(once.submit, !once.busy);

  return (
    <form className="flex max-w-2xl flex-col gap-8" onSubmit={once.submit} noValidate>
      {isSubmitted ? (
        <ErrorSummary
          title={t("validation.summary", {
            count: summaryItems(errors, ARTICLE_FIELD_ORDER).length,
          })}
          items={summaryItems(errors, ARTICLE_FIELD_ORDER)}
          submitCount={submitCount}
        />
      ) : null}
      <FormAlert message={errors.root?.message ?? null} />
      <Fieldset legend={t("customers.sectionBasics")}>
        <Field label={t("articles.name")} error={error("name")}>
          <Input id="name" {...form.register("name")} />
        </Field>
        <Field
          label={t("articles.description")}
          description={t("articles.descriptionHint")}
          error={error("description")}
          optionalLabel={t("common.optional")}
        >
          <Textarea id="description" rows={3} {...form.register("description")} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label={t("articles.numberLabel")}
            description={t("customers.numberHint")}
            error={error("number")}
            optionalLabel={t("common.optional")}
          >
            <Input id="number" {...form.register("number")} />
          </Field>
          <Field
            label={t("articles.group")}
            error={error("group")}
            optionalLabel={t("common.optional")}
          >
            <Input id="group" {...form.register("group")} />
          </Field>
          <Controller
            control={form.control}
            name="unit"
            render={({ field }) => (
              <Field label={t("articles.unit")} error={error("unit")}>
                <UnitSelect
                  id="unit"
                  ref={field.ref}
                  value={field.value}
                  units={units.data}
                  onChange={field.onChange}
                  onBlur={field.onBlur}
                />
              </Field>
            )}
          />
          <Controller
            control={form.control}
            name="tax"
            render={({ field }) => (
              <Field label={t("articles.taxCategory")} error={error("tax")}>
                <TaxRateSelect
                  id="tax"
                  ref={field.ref}
                  value={field.value}
                  rates={rates}
                  // An article has no date of supply: today's percentages.
                  percents={percentsOn(rates ?? [], todayIso())}
                  profile={profile}
                  onChange={field.onChange}
                  onBlur={field.onBlur}
                />
              </Field>
            )}
          />
          <Field
            label={t("articles.supply")}
            description={t("articles.supplyHint")}
            error={error("supply")}
            className="sm:col-span-2"
          >
            <NativeSelect id="supply" {...form.register("supply")}>
              {SUPPLIES.map((supply) => (
                <option key={supply} value={supply}>
                  {t(`supply.${supply}`)}
                </option>
              ))}
            </NativeSelect>
          </Field>
        </div>
      </Fieldset>
      <Fieldset legend={t("articles.prices")} description={t("articles.pricesHint")}>
        <div className="grid gap-4 sm:grid-cols-2">
          {shownPrices(prices, currencies).map((currency) => (
            <Field
              key={currency}
              label={t("articles.priceIn", { currency })}
              error={errors.prices?.[currency]?.message}
              optionalLabel={t("common.optional")}
            >
              <Input
                id={`price_${currency}`}
                inputMode="decimal"
                className="text-right tabular-nums"
                {...form.register(`prices.${currency}`)}
              />
            </Field>
          ))}
        </div>
        {/* A price in another currency only where one is needed (ADR 0048, variant 3B). */}
        {addable.length === 0 ? null : (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm text-muted-foreground">{t("articles.addPrice")}</span>
            {addable.map((currency) => (
              <Button
                key={currency}
                type="button"
                variant="outline"
                size="sm"
                aria-label={t("articles.addPriceIn", { currency })}
                onClick={() => {
                  form.setValue(`prices.${currency}`, "", { shouldDirty: false });
                  requestAnimationFrame(() => {
                    document.getElementById(`price_${currency}`)?.focus();
                  });
                }}
              >
                <PlusIcon aria-hidden="true" />
                {currency}
              </Button>
            ))}
          </div>
        )}
      </Fieldset>
      <FormFooter saving={once.busy} dirty={isDirty} />
    </form>
  );
}
