"use client";

import { useEffect } from "react";
import type { Member } from "@/auth";
import { MARKUP } from "@/lib/markup";

/** The panel's page: the markup, driven by lib/panel-client.ts against this site's API. */
export default function Panel({ user }: { user: Member }) {
  useEffect(() => {
    let stop: (() => void) | undefined;
    let gone = false;
    import("@/lib/panel-client").then((m) => {
      if (!gone) stop = m.start(user);
    });
    return () => {
      gone = true;
      stop?.();
    };
  }, [user]);
  return <div dangerouslySetInnerHTML={{ __html: MARKUP }} />;
}
