import { redirect } from "next/navigation";
import { profile } from "@/auth";
import Panel from "./Panel";

export const dynamic = "force-dynamic";

export default async function Page() {
  const user = await profile();
  if (!user) redirect("/api/auth/signin");
  return <Panel user={user} />;
}
