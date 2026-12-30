import { queryOptions } from "@tanstack/react-query";

import { api, unwrap, type components } from "@/api/client";

/** The number a document would get; the settings of sequences live in features/numbering. */
export type NextNumber = components["schemas"]["NextNumberResponse"];
export type DocumentSequence = "invoice" | "quote" | "cancellation" | "delivery_note";

/** The number a document of ``kind`` dated ``on`` (today when empty) would get. */
export function nextNumberQuery(kind: DocumentSequence, on: string) {
  return queryOptions({
    queryKey: ["number-sequences", "next", kind, on],
    queryFn: () =>
      unwrap(
        api.GET("/api/number-sequences/{kind}/next", {
          params: { path: { kind }, query: on === "" ? {} : { on } },
        }),
      ),
    // Asked each time a dialog opens: another document may have taken a number meanwhile.
    staleTime: 0,
    retry: false,
  });
}
