import { redirect } from "next/navigation";
import { member } from "@/auth";
import Panel from "./Panel";

export const dynamic = "force-dynamic";

export default async function Page() {
  const email = await member();
  if (!email) redirect("/api/auth/signin");
  return <Panel email={email} />;
}
