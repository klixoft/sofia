"use client";

import { useEffect } from "react";
import { MARKUP } from "@/lib/markup";

/** The local panel's page, driven by the same script (lib/panel-client.ts) against this site's API. */
export default function Panel({ email }: { email: string }) {
  useEffect(() => {
    let stop: (() => void) | undefined;
    let gone = false;
    import("@/lib/panel-client").then((m) => {
      if (!gone) stop = m.start(email);
    });
    return () => {
      gone = true;
      stop?.();
    };
  }, [email]);
  return <div dangerouslySetInnerHTML={{ __html: MARKUP }} />;
}
